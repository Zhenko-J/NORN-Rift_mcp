// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

using Rift.Core.Control;
using Rift.Core.Json;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Scripting.Runs;
using Rift.Scripting.See;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain see: <c>dialog.read</c> and <c>dialog.answer</c>, the modal dialog that blocks Revit. Both run on the
/// pipe thread (<see cref="NeedsApiThread"/> is false): while a modal dialog is open the API thread is in the dialog's
/// loop, so an <c>ExternalEvent</c> would never run and every other call answers <c>REVIT_BUSY</c>. They never use the
/// Revit API; the decisions are <see cref="DialogInspector"/>'s, the windows <see cref="WindowsDialogDesktop"/>'s (this
/// process only). Answering presses a button of Revit's UI: it needs a working mode, and Heimdall asks the user first (the
/// server's agreement path, like closing a document).
/// </summary>
[DiscoveredToolHandler]
internal sealed class DialogOp : IToolHandler
{
    public const string Read = "dialog.read";
    public const string Answer = "dialog.answer";

    private static readonly string[] s_names = { Read, Answer };

    private readonly FileLog _log;

    public DialogOp(RevitToolServices services)
    {
        ArgumentNullException.ThrowIfNull(services);
        _log = services.Log;
    }

    public string Prefix => "dialog.";

    public IEnumerable<string> Names => s_names;

    public bool MayWrite(string name, RequestEnvelope request) => string.Equals(name, Answer, StringComparison.Ordinal);

    public bool NeedsApiThread(string name) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        ArgumentNullException.ThrowIfNull(request);
        var inspector = new DialogInspector(new WindowsDialogDesktop(_log), DialogRecorder.Shared);
        switch (name)
        {
            case Read:
                return inspector.Read();
            case Answer:
                if (WorkMode.Of(request) is null)
                {
                    throw new OperationException(ErrorCodes.ModeRequired, WorkMode.RequiredMessage, refused: true);
                }
                JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
                JsonObject answered = inspector.Answer(Str(inputs, "button"), Str(inputs, "dialog_key"), Str(inputs, "confirm_button"),
                    Str(request.ExpectedDocument as JsonObject, "title"), Str(request.ExpectedDocument as JsonObject, "path"));
                _log.Write("dialog answered: " + answered["button"] + " in \"" + answered["title"] + "\" (" + answered["kind"] + ") closed="
                    + answered["closed"]);
                return answered;
            default:
                throw new OperationException(ErrorCodes.BadRequest, "unknown dialog tool " + Sanitizer.Sanitize(name, 64), refused: true);
        }
    }

    private static string? Str(JsonObject? o, string key) =>
        o?[key] is JsonValue v && v.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s) ? s : null;
}

/// <summary>
/// Records what Revit announces through <c>UIApplication.DialogBoxShowing</c> into <see cref="DialogRecorder.Shared"/>, so
/// that <c>dialog.read</c> can name a dialog's id. Subscribed once: at start-up by the host (<see cref="Arm"/>), else
/// on the API thread by the first see call that runs there (<c>capture.view</c>). It only records: it never overrides a
/// result, so the dialog shows as usual (the write guard of a modify run still cancels the dialogs a script raises,
/// ADR-009).
/// </summary>
internal static class DialogEvents
{
    private static readonly object s_gate = new();
    private static bool s_armed;

    /// <summary>At start-up (integration of M8): dialog ids are known from the first dialog of the session.</summary>
    public static void Arm(UIControlledApplication app, FileLog log) =>
        Subscribe(() => app.DialogBoxShowing += OnShowing, log, "at start-up");

    public static void Ensure(UIApplication uiapp, FileLog log) =>
        Subscribe(() => uiapp.DialogBoxShowing += OnShowing, log, "on first capture");

    private static void Subscribe(Action subscribe, FileLog log, string when)
    {
        lock (s_gate)
        {
            if (s_armed)
            {
                return;
            }
            subscribe();
            s_armed = true;
        }
        DialogRecorder.Shared.MarkArmed();
        log.Write("dialog events recorded (DialogBoxShowing) " + when);
    }

    private static void OnShowing(object? sender, DialogBoxShowingEventArgs e)
    {
        try
        {
            (string kind, string? message) = e switch
            {
                TaskDialogShowingEventArgs t => ("task_dialog", t.Message),
                MessageBoxShowingEventArgs m => ("message_box", m.Message),
                _ => ("dialog_box", (string?)null),
            };
            DialogRecorder.Shared.Record(Sanitizer.Sanitize(e.DialogId ?? string.Empty, 200), kind,
                message is null ? null : Sanitizer.Sanitize(message, 2000), DateTimeOffset.UtcNow);
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            // Recording is a convenience: it must never change how the dialog shows.
        }
    }
}
