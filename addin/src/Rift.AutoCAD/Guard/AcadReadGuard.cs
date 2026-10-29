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
internal sealed class AcadReadGuard : IRunGuard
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
        int left = AbortAboveGuard();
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

    /// <summary>Aborts every transaction the script left open above the guard's own, innermost first. Never throws.</summary>
    private int AbortAboveGuard()
    {
        int count = 0;
        try
        {
            Autodesk.AutoCAD.DatabaseServices.TransactionManager tm = _active.Database.TransactionManager;
            while (tm.TopTransaction is { } top && !ReferenceEquals(top, _tx) && count < 64)
            {
                top.Abort();
                top.Dispose();
                count++;
            }
        }
        catch (Exception ex)
        {
            _log.Write("read guard: aborting a script transaction failed: " + ex.Message);
        }
        return count;
    }

    private void Release()
    {
        try
        {
            if (_tx is not null)
            {
                _tx.Abort();
                _tx.Dispose();
            }
        }
        catch (Exception ex)
        {
            _log.Write("read guard: abort failed: " + ex.Message);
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
