// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;

using Rift.Core.Logging;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Guard;

/// <summary>
/// The read guard of <c>mode: query</c> in AutoCAD (ADR-039 §2). The run is a read, so it runs in the application context
/// (no undo entry, nothing on the command line). <see cref="Arm"/> locks the active drawing and opens a top-level
/// transaction on it, which the script reads through (<c>db.TransactionManager.TopTransaction</c>) and under which any
/// transaction it opens is nested; it watches the objects of every open drawing. <see cref="Disarm"/> stops watching
/// <b>first</b>, aborts what the script left open above the guard's transaction, aborts that transaction and releases the
/// lock, unconditionally: whatever the script changed in the active drawing is undone, and a change seen anywhere is
/// reported as a write (<c>WRITE_IN_QUERY</c>). Saving, closing, plotting and sending commands cannot be vetoed by an
/// AutoCAD event: the script policy of the AutoCAD profile refuses them by name before the script runs (ADR-039 §4).
/// </summary>
internal sealed class AcadReadGuard : IRunGuard, IAcadGuard
{
    private readonly Document _active;
    private readonly FileLog _log;
    private readonly List<ObjectWatch> _watches = new();
    private readonly List<string> _notes = new();
    private DocumentLock? _lock;
    private Transaction? _tx;

    public AcadReadGuard(Document active, FileLog log)
    {
        _active = active;
        _log = log;
    }

    /// <summary>ADR-044: the owning wrapper of the guard's transaction while armed (the typed tools read through it as <c>rift_tx</c>).</summary>
    public Transaction? Transaction => _tx;

    public void Arm()
    {
        _lock = _active.LockDocument();
        try
        {
            _tx = _active.Database.TransactionManager.StartTransaction();
            foreach (Document d in AcApp.DocumentManager)
            {
                _watches.Add(new ObjectWatch(d.Database));
                if (!ReferenceEquals(d, _active))
                {
                    // A drawing that is not active is watched only: the script receives the active one (ADR-039 §2).
                    _notes.Add("watch:" + Path.GetFileName(d.Name));
                }
            }
        }
        catch
        {
            Release();
            throw;
        }
    }

    public GuardReport Disarm(IReadOnlyList<object> leftovers)
    {
        int seen = 0;
        foreach (ObjectWatch w in _watches)
        {
            seen += w.Count;
            w.Dispose();
        }
        _watches.Clear();
        // AutoCAD notifies ObjectAppended/Modified/Erased only when a transaction commits: what the script changed under the
        // guard's transaction is found among the objects the open transactions hold (ADR-039 evidence, tranche 2).
        seen += TransactionWrites(_active.Database, _log).Count;
        int left = AbortAboveGuard(_active.Database, _tx is not null ? 1 : 0, leftovers, _log);
        var rolledBack = new List<string>();
        if (_tx is not null)
        {
            rolledBack.Add(Path.GetFileName(_active.Name));
        }
        Release();
        if (left > 0)
        {
            _notes.Add("left_open:" + left.ToString(System.Globalization.CultureInfo.InvariantCulture));
        }
        return new GuardReport(seen > 0, seen, Array.Empty<string>(), rolledBack, _notes.Count > 0 ? "group+watch" : "group", _notes);
    }

    /// <summary>
    /// The objects held by the open transactions of <paramref name="db"/> that are new, modified or erased, with handle, DXF
    /// class and layer. Read before any abort. Never throws.
    /// </summary>
    internal static List<(string Handle, string Class, string? Layer, ChangeKind Kind)> TransactionWrites(Database db, FileLog log)
    {
        var found = new List<(string, string, string?, ChangeKind)>();
        try
        {
            using DBObjectCollection all = db.TransactionManager.GetAllObjects();
            foreach (DBObject o in all)
            {
                ChangeKind? kind = o.IsErased ? ChangeKind.Erased : o.IsNewObject ? ChangeKind.Added : o.IsModified ? ChangeKind.Modified : null;
                if (kind is null)
                {
                    continue;
                }
                string handle = o.Handle.ToString(System.Globalization.CultureInfo.InvariantCulture);
                string cls = o.GetRXClass().DxfName;
                found.Add((handle, string.IsNullOrEmpty(cls) ? o.GetType().Name : cls, o is Entity e ? e.Layer : null, kind.Value));
            }
        }
        catch (Exception ex)
        {
            log.Write("guard: reading the transaction's objects failed: " + ex.Message);
        }
        return found;
    }

    /// <summary>
    /// Aborts every transaction the script left open above the <paramref name="keep"/> transactions RIFT holds, innermost
    /// first, through the script's own wrapper when it kept one (found among <paramref name="leftovers"/> by its unmanaged
    /// object), so that no wrapper is left to be finalized on the GC thread: AutoCAD's finalizer of a transaction that is no
    /// longer on top throws, and AutoCAD shows that as an unhandled-exception dialog (tranche 2 acceptance). Wrappers of the
    /// script that remain undisposed afterwards are taken off the finalizer queue. <c>TopTransaction</c> returns a new
    /// wrapper on every call: transactions are told apart by count and by unmanaged object, never by reference. Never throws.
    /// </summary>
    internal static int AbortAboveGuard(Database db, int keep, IReadOnlyList<object> leftovers, FileLog log)
    {
        var mine = new List<Transaction>();
        foreach (object o in leftovers)
        {
            if (o is Transaction t && !t.IsDisposed)
            {
                mine.Add(t);
            }
        }
        int count = 0;
        try
        {
            Autodesk.AutoCAD.DatabaseServices.TransactionManager tm = db.TransactionManager;
            while (tm.NumberOfActiveTransactions > keep && count < 64)
            {
                Transaction top = tm.TopTransaction;
                Transaction? own = mine.Find(t => !t.IsDisposed && t.UnmanagedObject == top.UnmanagedObject);
                (own ?? top).Abort();
                (own ?? top).Dispose();
                if (own is not null && !ReferenceEquals(own, top) && !top.IsDisposed && top.AutoDelete)
                {
                    NeverFinalize(top);
                }
                count++;
            }
        }
        catch (Exception ex)
        {
            log.Write("guard: aborting a script transaction failed: " + ex.Message);
        }
        foreach (Transaction t in mine)
        {
            if (!t.IsDisposed && t.AutoDelete)
            {
                // A wrapper of the script on a transaction that ended (or on RIFT's own): never let it be finalized.
                NeverFinalize(t);
            }
        }
        return count;
    }

    /// <summary>Takes an AutoCAD wrapper whose transaction already ended off the finalizer queue (see <see cref="AbortAboveGuard"/>).</summary>
#pragma warning disable CA1816 // Deliberate: AutoCAD's finalizer of an ended transaction throws on the GC thread.
    private static void NeverFinalize(Transaction t) => GC.SuppressFinalize(t);
#pragma warning restore CA1816

    private void Release()
    {
        // Abort and Dispose separately: a wrapper left undisposed is finalized later on the GC thread, where AutoCAD turns
        // its "not valid due to the current state" into an unhandled-exception dialog (found in tranche 2 acceptance).
        try
        {
            if (_tx is not null && !_tx.IsDisposed)
            {
                _tx.Abort();
            }
        }
        catch (Exception ex)
        {
            _log.Write("read guard: abort failed: " + ex.Message);
        }
        try
        {
            if (_tx is not null && !_tx.IsDisposed)
            {
                _tx.Dispose();
            }
        }
        catch (Exception ex)
        {
            _log.Write("read guard: dispose failed: " + ex.Message);
        }
        finally
        {
            _tx = null;
            try
            {
                _lock?.Dispose();
            }
            catch (Exception ex)
            {
                _log.Write("read guard: unlock failed: " + ex.Message);
            }
            _lock = null;
        }
    }
}
