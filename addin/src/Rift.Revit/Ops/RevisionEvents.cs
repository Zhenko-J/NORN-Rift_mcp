// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Events;
using Autodesk.Revit.UI;

using Rift.Core.Activity;
using Rift.Core.Logging;
using Rift.Revit.Dispatch;

namespace Rift.Revit.Ops;

/// <summary>
/// RIFT-JOR-05: feeds <see cref="DocumentRevisions"/> from <c>DocumentChanged</c>, subscribed for the whole Revit session
/// (unlike the guards of ADR-007, which subscribe for one run). A change during RIFT's work waits for the end of the job,
/// and is dropped by a transaction group rolled back on its document (a query, a dry run).
/// </summary>
internal static class RevisionEvents
{
    private static readonly object s_gate = new();
    private static bool s_armed;
    private static FileLog? s_log;

    public static void Arm(UIControlledApplication app, FileLog log)
    {
        lock (s_gate)
        {
            if (s_armed)
            {
                return;
            }
            s_log = log;
            app.ControlledApplication.DocumentChanged += OnChanged;
            app.ControlledApplication.DocumentClosing += (_, e) => Guarded(() => DocumentRevisions.Shared.Forget(Key(e.Document)));
            s_armed = true;
        }
    }

    /// <summary>The key of a document in <see cref="DocumentRevisions"/>: its path, or its title when it was never saved.</summary>
    public static string Key(Document doc)
    {
        string path = doc.PathName;
        return string.IsNullOrEmpty(path) ? "title:" + doc.Title : "path:" + path;
    }

    private static void OnChanged(object? sender, DocumentChangedEventArgs e)
    {
        Guarded(() =>
        {
            string key = Key(e.GetDocument());
            if (e.Operation == UndoOperation.TransactionGroupRolledBack)
            {
                if (RevitDispatcher.InsideExecute)
                {
                    DocumentRevisions.Shared.RolledBack(key);
                }
                return;
            }
            DocumentRevisions.Shared.Changed(key, RevitDispatcher.InsideExecute);
        });
    }

    private static void Guarded(Action record)
    {
        try
        {
            record();
        }
        catch (Exception ex)
        {
            // A Revit event handler never throws into Revit.
            s_log?.Write("revision event not counted: " + ex.GetType().Name + ": " + ex.Message);
        }
    }
}
