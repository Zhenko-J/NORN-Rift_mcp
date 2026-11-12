// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace Rift.Scripting.Beyond;

/// <summary>
/// ADR-043, domain beyond: the documents RIFT opened in the background for a run over several files
/// (<c>for_each_document</c>), and the rules of opening and closing them. Revit-free so that it is tested without Revit.
/// A document is owned when RIFT opened it here: only an owned document is ever closed by <c>fleet.close</c>, and never
/// one the user has open (already open when asked, or shown in a window since).
/// </summary>
/// <typeparam name="TDocument">The host's document type (a Revit <c>Document</c>; anything in tests).</typeparam>
public sealed class BackgroundDocuments<TDocument>
    where TDocument : class
{
    /// <summary>At most this many documents are owned at once (a run closes each one before the next).</summary>
    public const int MaxOwned = 32;

    private readonly object _gate = new();
    private readonly Dictionary<string, (TDocument Document, string Path)> _owned = new(StringComparer.Ordinal);
    private readonly Func<string> _newHandle;

    public BackgroundDocuments(Func<string>? newHandle = null)
    {
        _newHandle = newHandle ?? (() => Guid.NewGuid().ToString("N")[..16]);
    }

    public int Count
    {
        get
        {
            lock (_gate)
            {
                return _owned.Count;
            }
        }
    }

    /// <summary>Records a document RIFT just opened; returns its handle. Refused above <see cref="MaxOwned"/>.</summary>
    public string Own(TDocument document, string path)
    {
        ArgumentNullException.ThrowIfNull(document);
        lock (_gate)
        {
            if (_owned.Count >= MaxOwned)
            {
                throw new InvalidOperationException("RIFT already holds " + MaxOwned + " documents open in the background: close them first");
            }
            string handle = _newHandle();
            _owned[handle] = (document, path);
            return handle;
        }
    }

    /// <summary>The owned document of a handle, or null.</summary>
    public (TDocument Document, string Path)? Find(string? handle)
    {
        if (string.IsNullOrWhiteSpace(handle))
        {
            return null;
        }
        lock (_gate)
        {
            return _owned.TryGetValue(handle, out (TDocument Document, string Path) entry) ? entry : null;
        }
    }

    /// <summary>Whether this document is owned (under any handle).</summary>
    public bool Owns(TDocument document)
    {
        lock (_gate)
        {
            return _owned.Values.Any(v => ReferenceEquals(v.Document, document) || v.Document.Equals(document));
        }
    }

    /// <summary>Forgets a handle (the document was closed, or is gone).</summary>
    public bool Release(string handle)
    {
        lock (_gate)
        {
            return _owned.Remove(handle);
        }
    }
}

/// <summary>The rules of <see cref="BackgroundDocuments{TDocument}"/>: which paths open, when an owned document closes.</summary>
public static class BackgroundDocumentRules
{
    private static readonly string[] s_extensions = { ".rvt", ".rte", ".rfa" };

    /// <summary>Why a path cannot be opened in the background, or null: absolute, local or UNC, no device prefix, no
    /// <c>..</c>, a project, template or family file (never a family template: saving it would overwrite it).</summary>
    public static string? PathRefusal(string? path)
    {
        if (string.IsNullOrWhiteSpace(path))
        {
            return "path is required";
        }
        string p = path.Trim().Trim('"');
        if (p.StartsWith(@"\\?\", StringComparison.Ordinal) || p.StartsWith(@"\\.\", StringComparison.Ordinal)
            || p.Contains("://", StringComparison.Ordinal) || p.StartsWith("file:", StringComparison.OrdinalIgnoreCase))
        {
            return "the path must be a plain local or network file path";
        }
        if (!Path.IsPathFullyQualified(p) || p.Replace('/', '\\').Split('\\').Contains(".."))
        {
            return "the path must be absolute, without '..'";
        }
        string ext = Path.GetExtension(p);
        if (!s_extensions.Contains(ext, StringComparer.OrdinalIgnoreCase))
        {
            return "the file must be .rvt, .rte or .rfa (a family template .rft is never opened as a document)";
        }
        return null;
    }

    /// <summary>Whether two paths name the same file (full paths, case ignored as on Windows).</summary>
    public static bool SameFile(string? a, string? b)
    {
        if (string.IsNullOrWhiteSpace(a) || string.IsNullOrWhiteSpace(b))
        {
            return false;
        }
        try
        {
            return string.Equals(Path.GetFullPath(a.Trim()), Path.GetFullPath(b.Trim()), StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception ex) when (ex is ArgumentException or NotSupportedException or PathTooLongException)
        {
            return false;
        }
    }

    /// <summary>
    /// Why an owned document cannot be closed now, or null. <paramref name="active"/>: it is the document shown;
    /// <paramref name="shown"/>: a window shows it (the user opened one on it); <paramref name="modified"/>: it holds
    /// changes not saved, closed only with <paramref name="discard"/>.
    /// </summary>
    public static string? CloseRefusal(bool active, bool shown, bool modified, bool discard)
    {
        if (active || shown)
        {
            return "the document is shown in Revit now: RIFT leaves it to the user";
        }
        if (modified && !discard)
        {
            return "the document holds changes that were not saved: save it, or pass discard_changes true to close it without them";
        }
        return null;
    }
}
