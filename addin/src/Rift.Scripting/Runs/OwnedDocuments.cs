// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;

namespace Rift.Scripting.Runs;

/// <summary>How a document came to be owned by a run (ADR-041).</summary>
public enum OwnedHow
{
    Created,
    Opened,
}

/// <summary>What the write guard does with a save-as aimed at a document (ADR-041).</summary>
public enum SaveAsDecision
{
    /// <summary>An owned document, a declared path, not a dry run: let Revit write it.</summary>
    Allowed,

    /// <summary>An owned document and a declared path, during a dry run: nothing is written, the file is reported.</summary>
    DryRun,

    /// <summary>An owned document, but the path was not declared by the request.</summary>
    NotPermitted,

    /// <summary>A document the user had open before the run: blocked as before.</summary>
    NotOwned,
}

/// <summary>A document owned by a run, as reported in the run result and the history.</summary>
public sealed record OwnedDocument(string Title, OwnedHow How, string? SavedTo, bool Closed);

/// <summary>A file a run wrote, or would have written during a dry run (ADR-041 §2).</summary>
public sealed record FileWrite(string Path, bool Existed, bool Written);

/// <summary>
/// ADR-041: the documents born while a modify run executes — created (<c>NewFamilyDocument</c>…) or opened
/// (<c>EditFamily</c>, <c>OpenDocumentFile</c>) — are owned by the run. Pure bookkeeping, keyed by an opaque object (the
/// Revit <c>Document</c>, compared with <see cref="object.Equals(object)"/>; a string in tests); the write guard feeds it from
/// document events and from the list of open documents before and after the script, and closes what it reports still open.
/// </summary>
public sealed class OwnedDocuments
{
    private readonly WritePermits _permits;
    private readonly bool _dryRun;
    private readonly Func<string, bool> _fileExists;
    private readonly List<Entry> _entries = new();
    private readonly List<FileWrite> _files = new();

    public OwnedDocuments(WritePermits permits, bool dryRun, Func<string, bool> fileExists)
    {
        _permits = permits ?? throw new ArgumentNullException(nameof(permits));
        _dryRun = dryRun;
        _fileExists = fileExists ?? throw new ArgumentNullException(nameof(fileExists));
    }

    /// <summary>Notes a document born during the run. Noting it again changes nothing.</summary>
    public void Note(object key, string title, OwnedHow how)
    {
        ArgumentNullException.ThrowIfNull(key);
        if (Find(key) is null)
        {
            _entries.Add(new Entry(key, title, how));
        }
    }

    /// <summary>
    /// Safety net when an event was not raised: every document open after the script that was not open before it is owned
    /// (reported as opened, the cause being unknown). Documents closed during the run are not in <paramref name="after"/>.
    /// </summary>
    public void NoteFromDiff(IEnumerable<(object Key, string Title)> before, IEnumerable<(object Key, string Title)> after)
    {
        ArgumentNullException.ThrowIfNull(before);
        ArgumentNullException.ThrowIfNull(after);
        List<object> earlier = before.Select(b => b.Key).ToList();
        foreach ((object key, string title) in after)
        {
            if (!earlier.Any(e => Same(e, key)))
            {
                Note(key, title, OwnedHow.Opened);
            }
        }
    }

    /// <summary>
    /// Whether two keys name the same document. A Revit document that was closed throws from <c>Equals</c> ("the
    /// referenced object is not valid"): it is then the same as nothing, never an error.
    /// </summary>
    public static bool Same(object? a, object? b)
    {
        if (a is null || b is null)
        {
            return false;
        }
        if (ReferenceEquals(a, b))
        {
            return true;
        }
        try
        {
            return a.Equals(b);
        }
        catch (Exception)
        {
            return false;
        }
    }

    /// <summary>The close the guard announced did not happen: the document is open again in the report.</summary>
    public void Reopened(object key)
    {
        Entry? e = Find(key);
        if (e is not null)
        {
            e.Closed = false;
        }
    }

    public bool IsOwned(object key) => key is not null && Find(key) is not null;

    public bool MayClose(object key) => IsOwned(key);

    public SaveAsDecision DecideSaveAs(object key, string path)
    {
        if (!IsOwned(key))
        {
            return SaveAsDecision.NotOwned;
        }
        if (string.IsNullOrWhiteSpace(path) || !_permits.Allows(path))
        {
            return SaveAsDecision.NotPermitted;
        }
        if (_dryRun)
        {
            Record(path, written: false);
            return SaveAsDecision.DryRun;
        }
        return SaveAsDecision.Allowed;
    }

    /// <summary>The save-as the guard let through has been written.</summary>
    public void Saved(object key, string path)
    {
        Entry? e = Find(key);
        if (e is not null)
        {
            e.SavedTo = path;
        }
        Record(path, written: true);
    }

    public void Closed(object key)
    {
        Entry? e = Find(key);
        if (e is not null)
        {
            e.Closed = true;
        }
    }

    /// <summary>Owned documents not closed yet: the guard closes them without saving when it is disarmed.</summary>
    public IReadOnlyList<object> StillOpen => _entries.Where(e => !e.Closed).Select(e => e.Key).ToArray();

    public IReadOnlyList<OwnedDocument> Report => _entries.Select(e => new OwnedDocument(e.Title, e.How, e.SavedTo, e.Closed)).ToArray();

    public IReadOnlyList<FileWrite> Files => _files;

    public string TitleOf(object key) => Find(key)?.Title ?? "?";

    private void Record(string path, bool written)
    {
        int i = _files.FindIndex(f => string.Equals(f.Path, path, StringComparison.OrdinalIgnoreCase));
        bool existed = i >= 0 ? _files[i].Existed : SafeExists(path);
        var write = new FileWrite(path, existed, written || (i >= 0 && _files[i].Written));
        if (i >= 0)
        {
            _files[i] = write;
        }
        else
        {
            _files.Add(write);
        }
    }

    private bool SafeExists(string path)
    {
        try
        {
            return _fileExists(path);
        }
        catch (Exception ex) when (ex is UnauthorizedAccessException or System.IO.IOException or ArgumentException or NotSupportedException)
        {
            return true;   // unknown is reported as "exists": an overwrite is asked rather than assumed away
        }
    }

    private Entry? Find(object key) => _entries.FirstOrDefault(e => Same(e.Key, key));

    private sealed class Entry
    {
        public Entry(object key, string title, OwnedHow how)
        {
            Key = key;
            Title = title;
            How = how;
        }

        public object Key { get; }

        public string Title { get; }

        public OwnedHow How { get; }

        public string? SavedTo { get; set; }

        public bool Closed { get; set; }
    }
}
