// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Events;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

using Rift.Core.Config;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Revit.Dispatch;
using Rift.Scripting.Beyond;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain beyond (integrated in phase 2): <c>activity.read</c>, the add-in side of <c>get_activity</c>: what the
/// user did in Revit since a cursor. Reads <see cref="ActivityLog.Shared"/> only; never changes a document.
/// </summary>
[DiscoveredToolHandler]
internal sealed class ActivityOp : IToolHandler
{
    public const string Read = "activity.read";

    private static readonly string[] s_names = { Read };

    private readonly RevitToolServices _services;

    public ActivityOp(RevitToolServices services) => _services = services;

    public string Prefix => "activity.";

    public IEnumerable<string> Names => s_names;

    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        if (name != Read)
        {
            throw new OperationException(ErrorCodes.BadRequest, "tool " + name + " is not available (available: " + Read + ")", refused: true);
        }
        var inputs = request.Args?["inputs"] as JsonObject;
        long since = 0;
        int limit = 200;
        if (inputs?["since"] is JsonValue s && !s.TryGetValue(out since))
        {
            throw new OperationException(ErrorCodes.BadRequest, "since must be an integer (the cursor of the previous answer)", refused: true);
        }
        if (inputs?["limit"] is JsonValue l && !l.TryGetValue(out limit))
        {
            throw new OperationException(ErrorCodes.BadRequest, "limit must be an integer", refused: true);
        }
        bool enabled = _services.Config().WatchActivity;
        ActivityLog.Shared.Enabled = enabled;
        JsonObject answer = ActivityLog.Shared.Since(Math.Max(0, since), limit);
        answer["note"] = enabled
            ? "the user's own actions in Revit since the cursor (RIFT's own work is never listed): ids, categories and counts"
            : "recording is off (config.json watch_activity: false)";
        return answer;
    }
}

/// <summary>
/// The Revit events behind <c>get_activity</c>, subscribed once at start-up. An event raised while RIFT's own work runs on
/// the API thread (<see cref="RevitDispatcher.InsideExecute"/>) is RIFT's and is not recorded. Each handler is bounded (at
/// most <see cref="MaxLookups"/> elements looked up per event) and never throws into Revit.
/// </summary>
internal static class ActivityEvents
{
    public const int MaxLookups = 2000;

    private static readonly object s_gate = new();
    private static bool s_armed;
    private static Func<RiftConfig> s_config = () => RiftConfig.Default;
    private static FileLog? s_log;

    public static void Arm(UIControlledApplication app, Func<RiftConfig> config, FileLog log)
    {
        lock (s_gate)
        {
            if (s_armed)
            {
                return;
            }
            s_config = config;
            s_log = log;
            Autodesk.Revit.ApplicationServices.ControlledApplication c = app.ControlledApplication;
            c.DocumentChanged += OnChanged;
            c.DocumentOpened += (_, e) => Record("opened", e.Document);
            c.DocumentClosing += (_, e) => Record("closing", e.Document);
            c.DocumentSaved += (_, e) => Record("saved", e.Document);
            c.DocumentSavedAs += (_, e) => Record("saved", e.Document);
            c.DocumentSynchronizedWithCentral += (_, e) => Record("synchronized", e.Document);
            app.ViewActivated += OnViewActivated;
            app.SelectionChanged += OnSelectionChanged;
            s_armed = true;
        }
        ActivityLog.Shared.Enabled = config().WatchActivity;
        ActivityLog.Shared.MarkStarted(DateTimeOffset.UtcNow);
        log.Write("activity events recorded (watch_activity " + (config().WatchActivity ? "on" : "off") + ")");
    }

    private static bool Skip()
    {
        if (RevitDispatcher.InsideExecute)
        {
            return true;
        }
        bool on = s_config().WatchActivity;
        ActivityLog.Shared.Enabled = on;
        return !on;
    }

    private static void Record(string kind, Document? doc)
    {
        Guarded(() =>
        {
            if (!Skip())
            {
                ActivityLog.Shared.Record(DateTimeOffset.UtcNow, kind, Title(doc));
            }
        });
    }

    private static void OnChanged(object? sender, DocumentChangedEventArgs e)
    {
        Guarded(() =>
        {
            if (Skip())
            {
                return;
            }
            Document doc = e.GetDocument();
            string kind = e.Operation switch
            {
                UndoOperation.TransactionUndone => "undo",
                UndoOperation.TransactionRedone => "redo",
                _ => "change",
            };
            ICollection<ElementId> added = e.GetAddedElementIds();
            ICollection<ElementId> modified = e.GetModifiedElementIds();
            ICollection<ElementId> deleted = e.GetDeletedElementIds();
            List<ElementId> live = added.Concat(modified).ToList();
            ActivityLog.Shared.Record(DateTimeOffset.UtcNow, kind, Title(doc), e.GetTransactionNames(), added.Count, modified.Count,
                deleted.Count, Categories(doc, live), live.Concat(deleted).Select(id => id.Value));
        });
    }

    private static void OnViewActivated(object? sender, ViewActivatedEventArgs e)
    {
        Guarded(() =>
        {
            if (Skip() || e.CurrentActiveView is not View v)
            {
                return;
            }
            ActivityLog.Shared.Record(DateTimeOffset.UtcNow, "view_activated", Title(e.Document), ids: new[] { v.Id.Value },
                viewKind: v.ViewType.ToString());
        });
    }

    private static void OnSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        Guarded(() =>
        {
            if (Skip())
            {
                return;
            }
            Document doc = e.GetDocument();
            ICollection<ElementId> selected = e.GetSelectedElements();
            ActivityLog.Shared.Record(DateTimeOffset.UtcNow, "selection", Title(doc), byCategory: Categories(doc, selected),
                ids: selected.Select(id => id.Value), count: selected.Count);
        });
    }

    private static Dictionary<string, int> Categories(Document doc, IEnumerable<ElementId> ids)
    {
        var counts = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (ElementId id in ids.Take(MaxLookups))
        {
            string name = doc.GetElement(id)?.Category?.Name ?? "(no category)";
            counts[name] = counts.TryGetValue(name, out int n) ? n + 1 : 1;
        }
        return counts;
    }

    private static string? Title(Document? doc)
    {
        try
        {
            return doc?.Title;
        }
        catch (Autodesk.Revit.Exceptions.ApplicationException)
        {
            return null;
        }
    }

    private static void Guarded(Action record)
    {
        try
        {
            record();
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // A Revit event handler never throws into Revit: the activity log is a convenience.
            s_log?.Write("activity event not recorded: " + ex.GetType().Name + ": " + ex.Message);
        }
    }
}
