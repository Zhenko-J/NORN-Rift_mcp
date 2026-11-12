// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Core.Jobs;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Scripting.Runs;
using Rift.Scripting.See;

namespace Rift.Tests;

/// <summary>ADR-043, domain see: reading and answering the modal dialog that blocks Revit, over a fake desktop.</summary>
public sealed class DialogInspectorTests
{
    private const long Main = 100;
    private const long Dialog = 200;

    private sealed class FakeDesktop : IDialogDesktop
    {
        public List<TopWindow> Tops { get; } = new();

        public Dictionary<long, DialogContent> Contents { get; } = new();

        public List<string> Pressed { get; } = new();

        public bool ClosesOnPress { get; set; } = true;

        public long Active { get; set; }

        public IReadOnlyList<TopWindow> Windows() => Tops;

        public long LastActivePopup(long root) => Active;

        public DialogContent Read(TopWindow dialog) => Contents[dialog.Handle];

        public void Press(TopWindow dialog, DialogControl button)
        {
            Pressed.Add(button.Text);
            if (ClosesOnPress)
            {
                Tops.RemoveAll(t => t.Handle == dialog.Handle);
            }
        }

        public bool Exists(long handle) => Tops.Any(t => t.Handle == handle);
    }

    private static DialogControl Button(string text, bool enabled = true) => new(DialogPart.Button, text, enabled);

    private static DialogControl Text(string text) => new(DialogPart.Text, text, true);

    private static DialogControl Input(string text = "") => new(DialogPart.Input, text, true);

    private static FakeDesktop Desktop(string title, params DialogControl[] controls)
    {
        var d = new FakeDesktop { Active = Dialog };
        d.Tops.Add(new TopWindow(Main, 0, "Autodesk Revit 2026 - [Tower - Floor Plan: Level 1]", "Afx:main", true, false, false));
        d.Tops.Add(new TopWindow(Dialog, Main, title, "#32770", true, true, false));
        d.Contents[Dialog] = new DialogContent(controls, "uia");
        return d;
    }

    private static DialogInspector Inspector(FakeDesktop d, DialogRecorder? recorder = null) =>
        new(d, recorder ?? new DialogRecorder(), () => new DateTimeOffset(2026, 11, 12, 10, 0, 0, TimeSpan.Zero), _ => { });

    [Fact]
    public void No_modal_dialog_when_the_main_window_is_enabled()
    {
        var d = new FakeDesktop();
        d.Tops.Add(new TopWindow(Main, 0, "Autodesk Revit 2026", "Afx:main", true, true, false));
        d.Tops.Add(new TopWindow(Dialog, Main, "Properties", "HwndWrapper", true, true, false));
        JsonObject read = Inspector(d).Read();
        Assert.False(read["open"]!.GetValue<bool>());
    }

    [Fact]
    public void The_activity_card_and_hidden_windows_are_not_the_dialog()
    {
        var d = new FakeDesktop { Active = Main };
        d.Tops.Add(new TopWindow(Main, 0, "Revit", "Afx:main", true, false, false));
        d.Tops.Add(new TopWindow(300, Main, "card", "HwndWrapper", true, true, NoActivate: true));
        d.Tops.Add(new TopWindow(301, Main, "hidden", "#32770", false, true, false));
        Assert.Null(DialogInspector.FindModal(d.Tops, d.LastActivePopup));
    }

    [Fact]
    public void A_nested_modal_dialog_is_the_one_answered()
    {
        var d = new FakeDesktop { Active = 0 };
        d.Tops.Add(new TopWindow(Main, 0, "Revit", "Afx:main", true, false, false));
        d.Tops.Add(new TopWindow(Dialog, Main, "Options", "#32770", true, false, false));
        d.Tops.Add(new TopWindow(400, Dialog, "Confirm", "#32770", true, true, false));
        var found = DialogInspector.FindModal(d.Tops, d.LastActivePopup);
        Assert.NotNull(found);
        Assert.Equal(400, found!.Value.Dialog.Handle);
        Assert.Equal(Main, found.Value.Main.Handle);
    }

    [Fact]
    public void A_modal_window_without_owner_is_found_only_when_it_is_the_only_one()
    {
        var d = new FakeDesktop();
        d.Tops.Add(new TopWindow(Main, 0, "Revit", "Afx:main", true, false, false));
        d.Tops.Add(new TopWindow(500, 0, "Unowned", "HwndWrapper", true, true, false));
        Assert.Equal(500, DialogInspector.FindModal(d.Tops, d.LastActivePopup)!.Value.Dialog.Handle);
        d.Tops.Add(new TopWindow(501, 0, "Another", "HwndWrapper", true, true, false));
        Assert.Null(DialogInspector.FindModal(d.Tops, d.LastActivePopup));
    }

    [Fact]
    public void A_message_reports_title_text_buttons_and_a_key()
    {
        FakeDesktop d = Desktop("Warning", Text("Elements overlap."), Button("&OK"), Button("Cancel"));
        JsonObject read = Inspector(d).Read();
        Assert.True(read["open"]!.GetValue<bool>());
        Assert.Equal("Warning", read["title"]!.GetValue<string>());
        Assert.Equal(DialogInspector.KindMessage, read["kind"]!.GetValue<string>());
        Assert.Equal("Elements overlap.", read["message"]!.GetValue<string>());
        Assert.Equal(new[] { "OK", "Cancel" }, read["buttons"]!.AsArray().Select(b => b!["text"]!.GetValue<string>()));
        Assert.All(read["buttons"]!.AsArray(), b => Assert.True(b!["answerable"]!.GetValue<bool>()));
        Assert.Equal(12, read["dialog_key"]!.GetValue<string>().Length);
        Assert.Contains("Tower", read["revit_window"]!.GetValue<string>());
    }

    [Fact]
    public void A_message_is_answered_by_the_button_named()
    {
        FakeDesktop d = Desktop("Warning", Text("Elements overlap."), Button("&OK"), Button("Cancel"));
        DialogInspector inspector = Inspector(d);
        string key = inspector.Read()["dialog_key"]!.GetValue<string>();
        JsonObject answer = inspector.Answer("ok", key, null, "Tower", null);
        Assert.Equal(new[] { "&OK" }, d.Pressed);
        Assert.True(answer["closed"]!.GetValue<bool>());
        Assert.Equal("OK", answer["button"]!.GetValue<string>());
    }

    [Fact]
    public void A_dialog_that_changed_since_it_was_read_is_not_answered()
    {
        FakeDesktop d = Desktop("Warning", Text("A"), Button("OK"));
        DialogInspector inspector = Inspector(d);
        string key = inspector.Read()["dialog_key"]!.GetValue<string>();
        d.Contents[Dialog] = new DialogContent(new[] { Text("B"), Button("OK"), Button("Delete Element(s)") }, "uia");
        var ex = Assert.Throws<OperationException>(() => inspector.Answer("OK", key, null, "Tower", null));
        Assert.Equal(DialogInspector.DialogChanged, ex.Code);
        Assert.Empty(d.Pressed);
    }

    [Fact]
    public void No_dialog_wrong_document_unknown_or_disabled_button_press_nothing()
    {
        var none = new FakeDesktop();
        none.Tops.Add(new TopWindow(Main, 0, "Revit", "Afx:main", true, true, false));
        Assert.Equal(DialogInspector.NoDialog, Assert.Throws<OperationException>(() => Inspector(none).Answer("OK", "k", null, "Tower", null)).Code);

        FakeDesktop d = Desktop("Warning", Text("A"), Button("OK"), Button("Retry", enabled: false));
        DialogInspector inspector = Inspector(d);
        string key = inspector.Read()["dialog_key"]!.GetValue<string>();
        Assert.Equal(ErrorCodes.DocumentMismatch, Assert.Throws<OperationException>(() => inspector.Answer("OK", key, null, "Other", null)).Code);
        Assert.Equal(ErrorCodes.ExpectedDocumentRequired, Assert.Throws<OperationException>(() => inspector.Answer("OK", key, null, null, null)).Code);
        Assert.Equal(ErrorCodes.BadRequest, Assert.Throws<OperationException>(() => inspector.Answer("Yes", key, null, "Tower", null)).Code);
        Assert.Equal(DialogInspector.DialogRefused, Assert.Throws<OperationException>(() => inspector.Answer("Retry", key, null, "Tower", null)).Code);
        Assert.Empty(d.Pressed);
        // A path names the document by its file name.
        inspector.Answer("OK", key, null, null, @"D:\models\Tower.rvt");
        Assert.Equal(new[] { "OK" }, d.Pressed);
    }

    [Fact]
    public void A_form_is_only_dismissed_and_never_typed_into()
    {
        FakeDesktop d = Desktop("Rename", Text("New name:"), Input("Level 1"), Button("OK"), Button("Annuler"));
        DialogInspector inspector = Inspector(d);
        JsonObject read = inspector.Read();
        Assert.Equal(DialogInspector.KindForm, read["kind"]!.GetValue<string>());
        JsonArray buttons = read["buttons"]!.AsArray();
        Assert.False(buttons[0]!["answerable"]!.GetValue<bool>());
        Assert.True(buttons[1]!["answerable"]!.GetValue<bool>());
        string key = read["dialog_key"]!.GetValue<string>();
        Assert.Equal(DialogInspector.DialogRefused, Assert.Throws<OperationException>(() => inspector.Answer("OK", key, null, "Tower", null)).Code);
        inspector.Answer("annuler", key, null, "Tower", null);
        Assert.Equal(new[] { "Annuler" }, d.Pressed);
    }

    [Fact]
    public void A_file_picker_is_only_cancelled()
    {
        FakeDesktop d = Desktop("Save As", Text("File name:"), Input("Tower.rvt"), Button("Save"), Button("Cancel"));
        DialogInspector inspector = Inspector(d);
        JsonObject read = inspector.Read();
        Assert.Equal(DialogInspector.KindFileDialog, read["kind"]!.GetValue<string>());
        string key = read["dialog_key"]!.GetValue<string>();
        var refused = Assert.Throws<OperationException>(() => inspector.Answer("Save", key, "Save", "Tower", null));
        Assert.Equal(DialogInspector.DialogRefused, refused.Code);
        Assert.Contains("path", refused.Message, StringComparison.Ordinal);
        inspector.Answer("Cancel", key, null, "Tower", null);
        Assert.Equal(new[] { "Cancel" }, d.Pressed);
    }

    [Fact]
    public void A_save_prompt_needs_the_button_the_user_chose_repeated()
    {
        FakeDesktop d = Desktop("Autodesk Revit 2026", Text("Do you want to save changes to Tower.rvt?"), Button("Yes"), Button("No"), Button("Cancel"));
        DialogInspector inspector = Inspector(d);
        JsonObject read = inspector.Read();
        Assert.Equal(DialogInspector.KindSavePrompt, read["kind"]!.GetValue<string>());
        string key = read["dialog_key"]!.GetValue<string>();
        Assert.Equal(DialogInspector.DialogRefused, Assert.Throws<OperationException>(() => inspector.Answer("No", key, null, "Tower", null)).Code);
        Assert.Equal(DialogInspector.DialogRefused, Assert.Throws<OperationException>(() => inspector.Answer("No", key, "Yes", "Tower", null)).Code);
        Assert.Empty(d.Pressed);
        inspector.Answer("No", key, "no", "Tower", null);
        Assert.Equal(new[] { "No" }, d.Pressed);
    }

    [Fact]
    public void An_unreadable_dialog_is_reported_but_never_answered()
    {
        FakeDesktop d = Desktop("Something", Text("..."));
        d.Contents[Dialog] = new DialogContent(Array.Empty<DialogControl>(), "none");
        DialogInspector inspector = Inspector(d);
        JsonObject read = inspector.Read();
        Assert.Equal(DialogInspector.KindUnreadable, read["kind"]!.GetValue<string>());
        Assert.Equal("none", read["reader"]!.GetValue<string>());
        Assert.Throws<OperationException>(() => inspector.Answer("OK", read["dialog_key"]!.GetValue<string>(), null, "Tower", null));
    }

    [Fact]
    public void A_dialog_still_open_after_the_press_is_reported_as_such()
    {
        FakeDesktop d = Desktop("Warning", Text("A"), Button("OK"));
        d.ClosesOnPress = false;
        DialogInspector inspector = Inspector(d);
        JsonObject answer = inspector.Answer("OK", inspector.Read()["dialog_key"]!.GetValue<string>(), null, "Tower", null);
        Assert.False(answer["closed"]!.GetValue<bool>());
    }

    [Fact]
    public void The_dialog_id_comes_from_the_recorded_event_whose_message_matches()
    {
        var recorder = new DialogRecorder();
        var at = new DateTimeOffset(2026, 11, 12, 9, 59, 0, TimeSpan.Zero);
        recorder.Record("Dialog_Revit_Other", "task_dialog", "Something else", at.AddMinutes(-90));
        recorder.Record("TaskDialog_Elements_Overlap", "task_dialog", "Elements  overlap.", at);
        FakeDesktop d = Desktop("Warning", Text("Elements overlap."), Button("OK"));
        JsonObject read = Inspector(d, recorder).Read();
        Assert.Equal("TaskDialog_Elements_Overlap", read["dialog_id"]!.GetValue<string>());
        Assert.Single(read["recent_dialogs"]!.AsArray());
    }

    [Fact]
    public void The_recorder_keeps_the_last_twenty()
    {
        var recorder = new DialogRecorder();
        for (int i = 0; i < 30; i++)
        {
            recorder.Record("d" + i, "task_dialog", null, DateTimeOffset.UnixEpoch.AddSeconds(i));
        }
        IReadOnlyList<RecordedDialog> all = recorder.Since(DateTimeOffset.MinValue);
        Assert.Equal(DialogRecorder.Capacity, all.Count);
        Assert.Equal("d29", all[0].Id);
    }

    [Theory]
    [InlineData("&Save", "Save")]
    [InlineData("Don\u2019t   Save", "Don't Save")]
    [InlineData("R&&D", "R&D")]
    [InlineData("  OK \n", "OK")]
    public void Button_texts_are_normalised(string raw, string expected) => Assert.Equal(expected, DialogInspector.Normalize(raw));

    [Fact]
    public void The_caption_names_the_document_by_title_or_file_name()
    {
        Assert.True(DialogInspector.CaptionNames("Autodesk Revit 2026 - [Tower.rvt - Floor Plan: L1]", "Tower", null));
        Assert.True(DialogInspector.CaptionNames("Autodesk Revit 2026 - [Tower - Floor Plan: L1]", "Tower.rvt", null));
        Assert.True(DialogInspector.CaptionNames("Autodesk Revit 2026 - [Tower - 3D]", null, @"C:\a\Tower.rvt"));
        Assert.False(DialogInspector.CaptionNames("Autodesk Revit 2026", "Tower", null));
        Assert.False(DialogInspector.CaptionNames(string.Empty, "Tower", null));
    }

    /// <summary>A handler whose names run on the pipe thread: the router answers even when the API thread never starts a job.</summary>
    private sealed class PipeThreadTool : IToolHandler
    {
        public string Prefix => "dialog.";

        public IEnumerable<string> Names => new[] { "dialog.read" };

        public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) =>
            new JsonObject { ["thread"] = "pipe" };

        public bool NeedsApiThread(string name) => false;
    }

    private sealed class ApiTool : IToolHandler
    {
        public string Prefix => "export.";

        public IEnumerable<string> Names => new[] { "export.pdf" };

        public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) =>
            new JsonObject { ["thread"] = "api" };
    }

    /// <summary>A Revit API thread that never starts a job (a modal dialog is open).</summary>
    private sealed class BlockedRunner : IJobRunner
    {
        public int Enqueued { get; private set; }

        public void Enqueue(Job job) => Enqueued++;

        public string? BusyReason() => "Revit is showing a modal dialog";
    }

    [Fact]
    public void Dialog_tools_answer_on_the_pipe_thread_while_other_tools_wait_for_the_api_thread()
    {
        var runner = new BlockedRunner();
        var router = new RequestRouter(new IOperationHandler[] { new ToolOp(new IToolHandler[] { new PipeThreadTool(), new ApiTool() }) },
            new JobTable(TimeSpan.FromMinutes(1)), runner, () => new TargetInfo(42, 1, null), FileLog.Null, TimeSpan.FromMilliseconds(50));
        ResponseEnvelope dialog = router.Handle(Encoding.UTF8.GetBytes("{\"v\":\"2.0\",\"id\":\"a\",\"op\":\"tool\",\"args\":{\"name\":\"dialog.read\"}}"), CancellationToken.None);
        Assert.Equal("ok", dialog.Status);
        Assert.Equal("pipe", dialog.Result!["thread"]!.GetValue<string>());
        Assert.Equal(0, runner.Enqueued);
        ResponseEnvelope export = router.Handle(Encoding.UTF8.GetBytes("{\"v\":\"2.0\",\"id\":\"b\",\"op\":\"tool\",\"args\":{\"name\":\"export.pdf\"}}"), CancellationToken.None);
        Assert.Equal(ErrorCodes.RevitBusy, export.Error!.Code);
        Assert.Equal(1, runner.Enqueued);
    }
}
