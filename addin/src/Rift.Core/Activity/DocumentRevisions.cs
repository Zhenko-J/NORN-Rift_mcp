// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;

namespace Rift.Core.Activity;

/// <summary>
/// RIFT-JOR-05: a revision per open document that changes with every change kept in it, so that a client reading the model
/// in several calls can tell whether it changed in between (<c>get_context.document.revision</c>).
/// <para>Outside RIFT's work every <c>DocumentChanged</c> counts (a transaction of the user, an undo, a redo). Inside RIFT's
/// work (a job on the API thread) the changes are held as pending: a transaction group rolled back on that document
/// (<c>run_query</c>, a dry run) drops them, and the end of the job counts what is left once. A read never changes it.</para>
/// <para>The number means nothing by itself and restarts with Revit: compare two values of the same document, never more.</para>
/// </summary>
public sealed class DocumentRevisions
{
    private readonly object _gate = new();
    private readonly Dictionary<string, long> _revisions = new(StringComparer.Ordinal);
    private readonly HashSet<string> _pending = new(StringComparer.Ordinal);

    public static DocumentRevisions Shared { get; } = new();

    /// <summary>A change of <paramref name="key"/> was committed, undone or redone; <paramref name="insideJob"/>: raised during RIFT's work.</summary>
    public void Changed(string key, bool insideJob)
    {
        lock (_gate)
        {
            if (insideJob)
            {
                _pending.Add(key);
            }
            else
            {
                Bump(key);
            }
        }
    }

    /// <summary>A transaction group was rolled back on <paramref name="key"/> during RIFT's work: what it held is gone.</summary>
    public void RolledBack(string key)
    {
        lock (_gate)
        {
            _pending.Remove(key);
        }
    }

    /// <summary>The end of a job: every document still holding a pending change gets one more revision.</summary>
    public void EndOfJob()
    {
        lock (_gate)
        {
            foreach (string key in _pending)
            {
                Bump(key);
            }
            _pending.Clear();
        }
    }

    /// <summary>The revision of <paramref name="key"/>: 0 until its first change.</summary>
    public long Of(string key)
    {
        lock (_gate)
        {
            return _revisions.TryGetValue(key, out long r) ? r : 0;
        }
    }

    /// <summary>A closed document: its counter is dropped.</summary>
    public void Forget(string key)
    {
        lock (_gate)
        {
            _revisions.Remove(key);
            _pending.Remove(key);
        }
    }

    private void Bump(string key) => _revisions[key] = (_revisions.TryGetValue(key, out long r) ? r : 0) + 1;
}
