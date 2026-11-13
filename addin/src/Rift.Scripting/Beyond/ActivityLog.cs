// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;

namespace Rift.Scripting.Beyond;

/// <summary>One thing the user did in Revit, as <c>get_activity</c> reports it: ids, categories and counts, no content.</summary>
/// <param name="Seq">Its place in the log (the cursor <c>get_activity</c> takes back).</param>
/// <param name="Utc">When Revit raised the event.</param>
/// <param name="Kind"><c>change</c>, <c>undo</c>, <c>redo</c>, <c>opened</c>, <c>closing</c>, <c>saved</c>, <c>synchronized</c>,
/// <c>view_activated</c> or <c>selection</c>.</param>
/// <param name="Document">The document's title (as <c>get_context</c> shows it), or null.</param>
/// <param name="UndoNames">Names of the undo entries of a change (Revit's command names, at most three, 60 characters).</param>
/// <param name="Added">Elements added.</param>
/// <param name="Modified">Elements modified.</param>
/// <param name="Deleted">Elements deleted.</param>
/// <param name="ByCategory">Added and modified elements per category (selection: selected elements per category).</param>
/// <param name="Ids">Element ids (added and modified first, then deleted; selection: selected; view: the view), at most <see cref="ActivityLog.IdsPerEntry"/>.</param>
/// <param name="Count">Selection: how many elements are selected.</param>
/// <param name="ViewKind">For <c>view_activated</c>: the view type (FloorPlan, Section...), never its name.</param>
public sealed record ActivityEntry(
    long Seq,
    DateTimeOffset Utc,
    string Kind,
    string? Document,
    IReadOnlyList<string> UndoNames,
    int Added,
    int Modified,
    int Deleted,
    IReadOnlyDictionary<string, int> ByCategory,
    IReadOnlyList<long> Ids,
    int Count = 0,
    string? ViewKind = null)
{
    public JsonObject ToJson()
    {
        var o = new JsonObject
        {
            ["seq"] = Seq,
            ["utc"] = Utc.ToString("o", CultureInfo.InvariantCulture),
            ["kind"] = Kind,
            ["document"] = Document,
        };
        if (UndoNames.Count > 0)
        {
            o["undo_names"] = new JsonArray(UndoNames.Select(n => (JsonNode?)JsonValue.Create(n)).ToArray());
        }
        if (Added + Modified + Deleted > 0)
        {
            o["added"] = Added;
            o["modified"] = Modified;
            o["deleted"] = Deleted;
        }
        if (Count > 0)
        {
            o["count"] = Count;
        }
        if (ViewKind is not null)
        {
            o["view_kind"] = ViewKind;
        }
        if (ByCategory.Count > 0)
        {
            var cats = new JsonObject();
            foreach (KeyValuePair<string, int> kv in ByCategory.OrderByDescending(k => k.Value).ThenBy(k => k.Key, StringComparer.Ordinal))
            {
                cats[kv.Key] = kv.Value;
            }
            o["by_category"] = cats;
        }
        if (Ids.Count > 0)
        {
            o["ids"] = new JsonArray(Ids.Select(i => (JsonNode?)JsonValue.Create(i)).ToArray());
        }
        return o;
    }
}

/// <summary>
/// ADR-043, domain beyond (integrated in phase 2): what the user did in Revit since the assistant last asked
/// (<c>get_activity</c>). The host records an event only while no RIFT job runs on Revit's API thread, so the assistant's
/// own changes (kept, dry runs, documents opened in the background) never appear here. Bounded memory: at most
/// <see cref="Capacity"/> entries, each with at most <see cref="IdsPerEntry"/> ids and <see cref="CategoriesPerEntry"/>
/// categories; the oldest entries are dropped and a reader is told it lost some. Nothing is written to disk; the setting
/// <c>watch_activity: false</c> of config.json switches the recording off (and empties the log). Revit-free, thread-safe.
/// </summary>
public sealed class ActivityLog
{
    public const int Capacity = 500;
    public const int IdsPerEntry = 50;
    public const int CategoriesPerEntry = 20;
    public const int MaxUndoNames = 3;
    public const int MaxUndoNameLength = 60;

    /// <summary>The log of this Revit session (the host's events write it, <c>activity.read</c> reads it).</summary>
    public static ActivityLog Shared { get; } = new();

    private readonly object _gate = new();
    private readonly LinkedList<ActivityEntry> _entries = new();
    private long _next = 1;
    private long _firstKept = 1;
    private bool _enabled = true;
    private DateTimeOffset? _since;

    /// <summary>False: nothing is recorded and the log is empty (config.json <c>watch_activity: false</c>).</summary>
    public bool Enabled
    {
        get
        {
            lock (_gate)
            {
                return _enabled;
            }
        }
        set
        {
            lock (_gate)
            {
                if (_enabled == value)
                {
                    return;
                }
                _enabled = value;
                _entries.Clear();
                _firstKept = _next;
                _since = null;
            }
        }
    }

    /// <summary>The cursor of the newest entry (0 when none was ever recorded).</summary>
    public long Newest
    {
        get
        {
            lock (_gate)
            {
                return _next - 1;
            }
        }
    }

    /// <summary>Marks when recording began (the events were subscribed).</summary>
    public void MarkStarted(DateTimeOffset utc)
    {
        lock (_gate)
        {
            _since ??= utc;
        }
    }

    /// <summary>
    /// Records one event; returns its sequence number, or 0 when recording is off. Inputs are bounded here, whatever the
    /// host passes: ids and categories are cut, undo names shortened. A selection that follows a selection in the same
    /// document replaces it (selections change at every click: only the last one of a run of clicks is kept).
    /// </summary>
    public long Record(
        DateTimeOffset utc,
        string kind,
        string? document,
        IEnumerable<string>? undoNames = null,
        int added = 0,
        int modified = 0,
        int deleted = 0,
        IReadOnlyDictionary<string, int>? byCategory = null,
        IEnumerable<long>? ids = null,
        int count = 0,
        string? viewKind = null)
    {
        if (string.IsNullOrWhiteSpace(kind))
        {
            throw new ArgumentException("kind is required", nameof(kind));
        }
        string[] names = (undoNames ?? Array.Empty<string>())
            .Where(n => !string.IsNullOrWhiteSpace(n))
            .Take(MaxUndoNames)
            .Select(n => n.Length > MaxUndoNameLength ? n[..MaxUndoNameLength] : n)
            .ToArray();
        var cats = new Dictionary<string, int>(StringComparer.Ordinal);
        if (byCategory is not null)
        {
            foreach (KeyValuePair<string, int> kv in byCategory.OrderByDescending(k => k.Value).ThenBy(k => k.Key, StringComparer.Ordinal).Take(CategoriesPerEntry))
            {
                cats[kv.Key] = kv.Value;
            }
        }
        long[] kept = (ids ?? Array.Empty<long>()).Take(IdsPerEntry).ToArray();
        lock (_gate)
        {
            if (!_enabled)
            {
                return 0;
            }
            if (kind == "selection" && _entries.Last is { } last && last.Value.Kind == "selection"
                && string.Equals(last.Value.Document, document, StringComparison.Ordinal))
            {
                _entries.RemoveLast();
            }
            var entry = new ActivityEntry(_next++, utc, kind, document, names, Math.Max(0, added), Math.Max(0, modified),
                Math.Max(0, deleted), cats, kept, Math.Max(0, count), viewKind);
            _entries.AddLast(entry);
            while (_entries.Count > Capacity)
            {
                _entries.RemoveFirst();
                _firstKept = _entries.First!.Value.Seq;
            }
            return entry.Seq;
        }
    }

    /// <summary>The entries after <paramref name="cursor"/> (oldest first, at most <paramref name="limit"/>), the cursor to
    /// pass next time, and whether entries after the cursor were dropped before being read.</summary>
    public JsonObject Since(long cursor, int limit)
    {
        limit = Math.Clamp(limit, 1, Capacity);
        lock (_gate)
        {
            ActivityEntry[] after = _entries.Where(e => e.Seq > cursor).Take(limit).ToArray();
            long next = after.Length > 0 ? after[^1].Seq : Math.Max(cursor, _next - 1);
            bool more = _entries.Any(e => e.Seq > next);
            bool lost = cursor + 1 < _firstKept && _entries.Count > 0;
            return new JsonObject
            {
                ["enabled"] = _enabled,
                ["recording_since"] = _since?.ToString("o", CultureInfo.InvariantCulture),
                ["entries"] = new JsonArray(after.Select(e => (JsonNode?)e.ToJson()).ToArray()),
                ["cursor"] = next,
                ["more"] = more,
                ["lost"] = lost,
            };
        }
    }
}
