// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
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
    /// <summary>An owned document saved to a staging path the run handed out (ADR-050): let Revit write it there.</summary>
    Allowed,

    /// <summary>An owned document and a declared path, during a dry run: nothing is written, the file is reported.</summary>
    DryRun,

    /// <summary>An owned document, but the path was not declared by the request.</summary>
    NotPermitted,

    /// <summary>A document the user had open before the run: blocked as before.</summary>
    NotOwned,

    /// <summary>
    /// ADR-050: an owned document saved straight to a declared path outside a dry run. Blocked: the file would be written
    /// before the run is kept; <c>rift_family.save_as</c> stages it and the guard moves it once the run is kept.
    /// </summary>
    StagingRequired,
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
/// ADR-050: it also hands out the staging paths an owned document is saved to, and moves a staged file to its declared
/// target only when the run is kept (<see cref="Settle"/>).
/// </summary>
public sealed class OwnedDocuments : IRunFiles
{
    private static readonly string[] s_extensions = { ".rfa", ".rvt", ".rte" };

    private readonly WritePermits _permits;
    private readonly bool _dryRun;
    private readonly IStagingDisk _disk;
    private readonly string _stagingRoot;
    private readonly List<Entry> _entries = new();
    private readonly List<FileWrite> _files = new();
    private readonly List<Staged> _staged = new();
    private readonly List<string> _scratch = new();
    private bool _stagingUsed;
    private bool _settled;

    public OwnedDocuments(WritePermits permits, bool dryRun, Func<string, bool> fileExists)
        : this(permits, dryRun, new StagingDisk(fileExists ?? throw new ArgumentNullException(nameof(fileExists))), DefaultStagingRoot())
    {
    }

    /// <param name="stagingRoot">ADR-050: a folder of this run only, created on first use and deleted by <see cref="Settle"/>.</param>
    public OwnedDocuments(WritePermits permits, bool dryRun, IStagingDisk disk, string stagingRoot)
    {
        _permits = permits ?? throw new ArgumentNullException(nameof(permits));
        _dryRun = dryRun;
        _disk = disk ?? throw new ArgumentNullException(nameof(disk));
        _stagingRoot = string.IsNullOrWhiteSpace(stagingRoot) ? throw new ArgumentException("staging root required", nameof(stagingRoot)) : Path.GetFullPath(stagingRoot);
    }

    /// <summary><c>%TEMP%\RIFT\stage\&lt;random&gt;</c>: never a declared path, never shared between runs.</summary>
    public static string DefaultStagingRoot() =>
        Path.Combine(Path.GetTempPath(), "RIFT", "stage", Guid.NewGuid().ToString("N")[..12]);

    public string StagingRoot => _stagingRoot;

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
        if (string.IsNullOrWhiteSpace(path))
        {
            return SaveAsDecision.NotPermitted;
        }
        if (FindStaged(path) is not null || IsScratch(path))
        {
            return SaveAsDecision.Allowed;
        }
        if (!_permits.Allows(path))
        {
            return SaveAsDecision.NotPermitted;
        }
        if (_dryRun)
        {
            NoteFile(path);
            return SaveAsDecision.DryRun;
        }
        return SaveAsDecision.StagingRequired;
    }

    /// <summary>
    /// The save-as the guard let through (pre-event): for a staged path the file is not written yet — only
    /// <see cref="Settle"/> puts it at its target, once the run is kept (ADR-050). A temporary file is not reported.
    /// </summary>
    public void Saved(object key, string path)
    {
        Staged? s = FindStaged(path);
        if (s is null)
        {
            return;
        }
        s.Owner = key;
        s.SavedAs = true;
    }

    // ── ADR-050: staging ─────────────────────────────────────────────────────────────────────

    public string Stage(string target, bool overwrite)
    {
        if (_settled)
        {
            throw new InvalidOperationException("the run is over: nothing more can be staged");
        }
        if (string.IsNullOrWhiteSpace(target) || !_permits.Allows(target))
        {
            throw new InvalidOperationException("this run may not write " + target + ": pass it in save_to (family tools) or writes (run_modify)");
        }
        if (_dryRun)
        {
            throw new InvalidOperationException("a dry run writes no file");
        }
        string full = Path.GetFullPath(target);
        Staged? again = _staged.FirstOrDefault(s => Equal(s.Target, full));
        if (again is not null)
        {
            again.Overwrite |= overwrite;
            return again.Path;
        }
        bool existed = SafeExists(full);
        if (existed && !overwrite)
        {
            throw new InvalidOperationException(full + " exists: pass overwrite=True to replace it");
        }
        string staging = NewStagingPath(Path.GetFileName(full));
        _staged.Add(new Staged(full, staging, existed, overwrite));
        NoteFile(full, existed);
        return staging;
    }

    public string Scratch(string fileName)
    {
        if (_settled)
        {
            throw new InvalidOperationException("the run is over: nothing more can be staged");
        }
        if (string.IsNullOrWhiteSpace(fileName) || fileName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0
            || fileName.Contains("..", StringComparison.Ordinal) || !s_extensions.Contains(Path.GetExtension(fileName), StringComparer.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException("a temporary file is a plain .rfa, .rvt or .rte file name: " + fileName);
        }
        string staging = NewStagingPath(fileName);
        _scratch.Add(staging);
        return staging;
    }

    public bool Record(string path)
    {
        if (string.IsNullOrWhiteSpace(path) || !_permits.Allows(path))
        {
            throw new InvalidOperationException("this run may not write " + path + ": pass it in save_to (family tools) or writes (run_modify)");
        }
        return NoteFile(Path.GetFullPath(path)).Existed;
    }

    /// <summary>
    /// ADR-050: called by the guard once the target is decided and the owned documents are closed. When the run was kept,
    /// each staged file Revit really wrote is moved to its target (an existing file replaced only if the save asked so and
    /// it existed when staged); otherwise nothing is moved and the target stays as it was. The staging folder is deleted in
    /// every case. Returns the guard notes (a file that could not be put in place, a folder that could not be deleted).
    /// Settling twice does nothing.
    /// </summary>
    public IReadOnlyList<string> Settle(bool kept)
    {
        var notes = new List<string>();
        if (_settled)
        {
            return notes;
        }
        _settled = true;
        if (kept)
        {
            foreach (Staged s in _staged.Where(s => s.SavedAs))
            {
                Place(s, notes);
            }
        }
        if (_stagingUsed)
        {
            try
            {
                _disk.DeleteDirectory(_stagingRoot);
            }
            catch (Exception ex) when (ex is not OutOfMemoryException)
            {
                // Whatever the disk throws (IO, access, security, path), the run's answer still comes back, with a note.
                notes.Add("staging_cleanup_failed");
            }
        }
        return notes;
    }

    private void Place(Staged s, List<string> notes)
    {
        if (!SafeExists(s.Path))
        {
            // The pre-event let the save through but Revit wrote nothing (the save failed after it).
            notes.Add("file_not_saved");
            return;
        }
        // Unknown counts as "exists" (SafeExists): a target is never replaced on a guess.
        bool now = SafeExists(s.Target);
        if (now && !(s.Existed && s.Overwrite))
        {
            notes.Add("file_appeared");
            return;
        }
        try
        {
            _disk.Move(s.Path, s.Target, overwrite: now);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // Any failure (IO, access, security, path) leaves the file unwritten; the other files and the cleanup go on.
            notes.Add("file_move_failed");
            return;
        }
        Entry? e = s.Owner is null ? null : Find(s.Owner);
        if (e is not null)
        {
            e.SavedTo = s.Target;
        }
        NoteFile(s.Target, written: true);
    }

    private string NewStagingPath(string fileName)
    {
        string folder = Path.Combine(_stagingRoot, (_staged.Count + _scratch.Count + 1).ToString(System.Globalization.CultureInfo.InvariantCulture));
        _disk.CreateDirectory(folder);
        _stagingUsed = true;
        return Path.Combine(folder, fileName);
    }

    private Staged? FindStaged(string path)
    {
        string? full = Full(path);
        return full is null ? null : _staged.FirstOrDefault(s => Equal(s.Path, full));
    }

    private bool IsScratch(string path)
    {
        string? full = Full(path);
        return full is not null && _scratch.Any(s => Equal(s, full));
    }

    private static string? Full(string path)
    {
        try
        {
            return Path.GetFullPath(path);
        }
        catch (Exception ex) when (ex is ArgumentException or PathTooLongException or NotSupportedException)
        {
            return null;
        }
    }

    private static bool Equal(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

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

    /// <summary>The file in the receipt: whether it existed is fixed the first time it is seen; written only ever turns true.</summary>
    private FileWrite NoteFile(string path, bool? existed = null, bool written = false)
    {
        int i = _files.FindIndex(f => string.Equals(f.Path, path, StringComparison.OrdinalIgnoreCase));
        bool was = i >= 0 ? _files[i].Existed : existed ?? SafeExists(path);
        var write = new FileWrite(path, was, written || (i >= 0 && _files[i].Written));
        if (i >= 0)
        {
            _files[i] = write;
        }
        else
        {
            _files.Add(write);
        }
        return write;
    }

    private bool SafeExists(string path)
    {
        try
        {
            return _disk.Exists(path);
        }
        catch (Exception ex) when (ex is UnauthorizedAccessException or IOException or ArgumentException or NotSupportedException)
        {
            return true;   // unknown is reported as "exists": an overwrite is asked rather than assumed away
        }
    }

    private sealed class Staged
    {
        public Staged(string target, string path, bool existed, bool overwrite)
        {
            Target = target;
            Path = path;
            Existed = existed;
            Overwrite = overwrite;
        }

        public string Target { get; }

        public string Path { get; }

        public bool Existed { get; }

        public bool Overwrite { get; set; }

        public object? Owner { get; set; }

        public bool SavedAs { get; set; }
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
