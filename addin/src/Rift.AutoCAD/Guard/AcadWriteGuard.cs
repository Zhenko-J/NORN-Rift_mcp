// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;

using Rift.Core.Logging;
using Rift.Scripting.AutoCad;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Guard;

/// <summary>What the run host gives a script of the transaction a guard holds (ADR-044: the owning wrapper, never a copy).</summary>
internal interface IAcadGuard
{
    /// <summary>The guard's top-level transaction while it is armed, null otherwise.</summary>
    Transaction? Transaction { get; }
}

/// <summary>
/// The write guard of <c>mode: modify</c> in AutoCAD (ADR-039 §3, ADR-044). <see cref="Arm"/> locks the target drawing and
/// opens one top-level transaction on it: the script (and every typed write tool) writes through it, and any transaction
/// the script opens is nested in it. The other open drawings are only watched, as in the read guard. The receipt is read
/// from the objects the open transactions hold (new, modified, erased) after the script and before any decision, because
/// AutoCAD raises its object events only when a transaction commits. <see cref="Disarm"/> stops watching first, aborts what
/// the script left open above the guard, then commits the guard's transaction when the run is kept and nothing was left
/// open (a kept job runs in the command context, so the commit is one undo entry, labelled <c>EXECUTEFUNCTION</c> by
/// AutoCAD; one line on the command line names the change) or aborts it — a dry run, a refusal, a failure, a timeout or a
/// cancellation. The transaction is ended and disposed through its owning wrapper only, so that no wrapper of an ended
/// transaction reaches AutoCAD's finalizer (ADR-039 evidence). Never throws from <see cref="Disarm"/>.
/// </summary>
internal sealed class AcadWriteGuard : IWriteGuard, IAcadGuard, IDisposable
{
    private readonly Document _target;
    private readonly FileLog _log;
    private readonly List<(string Title, ObjectWatch Watch)> _others = new();
    private readonly List<string> _notes = new();
    private ObjectWatch? _outside;
    private DocumentLock? _lock;
    private Transaction? _tx;
    private int _depth;
    private string _title = "modify";
    private ChangeReceipt? _changes;

    public AcadWriteGuard(Document target, FileLog log)
    {
        _target = target;
        _log = log;
    }

    public Transaction? Transaction => _tx;

    /// <summary>Stops watching; <see cref="Disarm"/> has already ended the transaction (RunQueryOp always disarms).</summary>
    public void Dispose() => StopWatching();

    public void Arm(string title)
    {
        _title = string.IsNullOrWhiteSpace(title) ? "modify" : title;
        _lock = _target.LockDocument();
        try
        {
            Database db = _target.Database;
            _tx = db.TransactionManager.StartTransaction();
            _depth = db.TransactionManager.NumberOfActiveTransactions;
            // A change the target's object events report was committed outside the guard's transaction (an object opened
            // without it): the guard cannot take it back, so the run is never kept.
            _outside = new ObjectWatch(db);
            foreach (Document d in AcApp.DocumentManager)
            {
                if (!ReferenceEquals(d, _target))
                {
                    _others.Add((Path.GetFileName(d.Name), new ObjectWatch(d.Database)));
                }
            }
        }
        catch
        {
            StopWatching();
            Release(commit: false);
            throw;
        }
    }

    public ChangeReceipt Changes
    {
        get
        {
            if (_changes is null)
            {
                IReadOnlyList<AcadObjectState> states = ObjectStates(_target.Database, _log);
                ChangeReceipt receipt = AcadReceipt.From(states, 0);
                _changes = receipt with { Transactions = receipt.Total > 0 ? 1 : 0 };
            }
            return _changes;
        }
    }

    public bool FailureRolledBack => false;

    public IReadOnlyList<string> Dialogs => Array.Empty<string>();

    public IReadOnlyList<OtherDocumentWrite> OtherDocuments
    {
        get
        {
            var list = new List<OtherDocumentWrite>();
            foreach ((string title, ObjectWatch watch) in _others)
            {
                if (watch.Count > 0)
                {
                    list.Add(new OtherDocumentWrite(title, watch.Count));
                }
            }
            return list;
        }
    }

    public GuardReport Disarm(IReadOnlyList<object> leftovers, bool keep)
    {
        ChangeReceipt changes = SafeChanges();
        IReadOnlyList<OtherDocumentWrite> others = OtherDocuments;
        int outside = _outside?.Count ?? 0;
        StopWatching();
        Database db = _target.Database;
        int left = AcadReadGuard.AbortAboveGuard(db, _depth, leftovers, _log);
        if (left > 0)
        {
            _notes.Add("open_transaction_left");
            keep = false;
        }
        if (outside > 0)
        {
            // Never "kept" with an incomplete receipt: what was written outside stays, the rest is aborted.
            _notes.Add("outside_transaction:" + outside.ToString(CultureInfo.InvariantCulture));
            keep = false;
        }
        if (others.Count > 0)
        {
            keep = false;
        }
        bool kept = Release(keep);
        if (kept && changes.Total > 0)
        {
            Say("RIFT kept \"" + _title + "\": " + changes.Added.ToString(CultureInfo.InvariantCulture) + " added, "
                + changes.Modified.ToString(CultureInfo.InvariantCulture) + " modified, "
                + changes.Deleted.ToString(CultureInfo.InvariantCulture) + " erased (U undoes it).");
        }
        var rolledBack = kept ? Array.Empty<string>() : new[] { Path.GetFileName(_target.Name) };
        return new GuardReport(changes.Total > 0, changes.Transactions, Array.Empty<string>(), rolledBack,
            others.Count > 0 || _others.Count > 0 ? "transaction+watch" : "transaction", _notes)
        {
            Kept = kept,
            OtherDocumentsWritten = others,
        };
    }

    /// <summary>The objects held by the open transactions of <paramref name="db"/> with their state. Never throws.</summary>
    internal static IReadOnlyList<AcadObjectState> ObjectStates(Database db, FileLog log)
    {
        var found = new List<AcadObjectState>();
        try
        {
            using DBObjectCollection all = db.TransactionManager.GetAllObjects();
            foreach (DBObject o in all)
            {
                bool isNew = o.IsNewObject;
                bool erased = o.IsErased;
                bool modified = o.IsModified;
                if (!isNew && !erased && !modified)
                {
                    continue;
                }
                string cls = o.GetRXClass().DxfName;
                string? layer = null;
                if (o is Entity e)
                {
                    try
                    {
                        layer = e.Layer;
                    }
                    catch (Autodesk.AutoCAD.Runtime.Exception)
                    {
                        layer = null;
                    }
                }
                found.Add(new AcadObjectState(o.Handle.ToString(CultureInfo.InvariantCulture),string.IsNullOrEmpty(cls) ? o.GetType().Name : cls, layer, isNew, erased, modified));
            }
        }
        catch (Exception ex)
        {
            log.Write("write guard: reading the transaction's objects failed: " + ex.Message);
        }
        return found;
    }

    private ChangeReceipt SafeChanges()
    {
        try
        {
            return Changes;
        }
        catch (Exception ex)
        {
            _log.Write("write guard: receipt failed: " + ex.Message);
            return ChangeReceipt.Empty;
        }
    }

    private void StopWatching()
    {
        _outside?.Dispose();
        _outside = null;
        foreach ((string _, ObjectWatch watch) in _others)
        {
            watch.Dispose();
        }
        _others.Clear();
    }

    /// <summary>Commits (when <paramref name="commit"/>) or aborts the guard's transaction, disposes it, unlocks. Returns whether it committed.</summary>
    private bool Release(bool commit)
    {
        bool committed = false;
        try
        {
            if (_tx is not null && !_tx.IsDisposed)
            {
                if (commit)
                {
                    try
                    {
                        _tx.Commit();
                        committed = true;
                    }
                    catch (Exception ex)
                    {
                        _notes.Add("commit_failed");
                        _log.Write("write guard: commit failed: " + ex.Message);
                        _tx.Abort();
                    }
                }
                else
                {
                    _tx.Abort();
                }
            }
        }
        catch (Exception ex)
        {
            _log.Write("write guard: abort failed: " + ex.Message);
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
            _log.Write("write guard: dispose failed: " + ex.Message);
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
                _log.Write("write guard: unlock failed: " + ex.Message);
            }
            _lock = null;
        }
        return committed;
    }

    private void Say(string line)
    {
        try
        {
            _target.Editor.WriteMessage("\n" + line + "\n");
        }
        catch (Exception ex)
        {
            _log.Write("write guard: command line message failed: " + ex.Message);
        }
    }
}
