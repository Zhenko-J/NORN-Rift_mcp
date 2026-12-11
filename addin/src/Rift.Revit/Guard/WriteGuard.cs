// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;

using Autodesk.Revit.ApplicationServices;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Events;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

using Rift.Core;
using Rift.Core.Logging;
using Rift.Scripting.Runs;

namespace Rift.Revit.Guard;

/// <summary>
/// The write guard of <c>mode: modify</c> (M2, ADR-006/007/009/010). <see cref="Arm"/> opens a <see cref="TransactionGroup"/>
/// <b>named <c>Agent: &lt;title&gt;</c></b> on the target document and read-style groups on every other open, non-linked
/// document, and subscribes for the duration of the run: <c>DocumentChanged</c> (element ids by kind on the target, by
/// category; a change elsewhere is noted as another document written), the cancellable pre-events (save, save-as, close,
/// synchronise, export — cancelled and named), <c>FailuresProcessing</c> (ADR-010: warnings deleted, errors rolled back
/// without a dialog and the whole run marked for rollback) and <c>DialogBoxShowing</c> (ADR-009: a dialog raised by the
/// script is overridden with Cancel and journaled; the Keep/Discard dialog <c>rift.ask</c> is ours and passes).
/// <see cref="Disarm"/> unsubscribes <b>first</b>, rolls back what the script left open, then assimilates the target group
/// (one undo entry) when asked to keep and nothing was left open, or rolls it back; the other groups are always rolled back.
/// ADR-041: a document born during the run (created or opened by the script) is <b>owned</b> by it: its changes are not a
/// write elsewhere, it may be closed, and the guard closes it without saving when disarmed, before deciding for the target;
/// one that cannot be closed forbids keeping the target.
/// </summary>
internal sealed class WriteGuard : IWriteGuard, IDisposable
{
    public const string AskDialogId = "rift.ask";
    private const string ReadGroupName = Brand.Product + " modify guard (other document)";

    private readonly UIApplication _uiapp;
    private readonly Document _target;
    private readonly FileLog _log;
    private readonly List<(Document Doc, TransactionGroup Group)> _others = new();
    private readonly List<string> _blocked = new();
    private readonly List<string> _notes = new();
    private readonly List<string> _dialogs = new();
    private readonly List<FailureNote> _failures = new();
    private readonly Dictionary<string, int> _otherWritten = new(StringComparer.Ordinal);
    private readonly OwnedDocuments _owned;
    private List<(object Key, string Title)> _before = new();
    private readonly Dictionary<long, (string Category, string? Name)> _added = new();
    private readonly Dictionary<long, (string Category, string? Name)> _modified = new();
    private readonly HashSet<long> _deleted = new();
    private Application? _app;
    private TransactionGroup? _group;
    private bool _watch;
    private int _transactions;

    public WriteGuard(UIApplication uiapp, Document target, FileLog log, WritePermits? permits = null, bool dryRun = false)
    {
        _uiapp = uiapp;
        _target = target;
        _log = log;
        _owned = new OwnedDocuments(permits ?? WritePermits.None, dryRun, System.IO.File.Exists);
    }

    public bool FailureRolledBack { get; private set; }

    /// <summary>Releases a group that <see cref="Disarm"/> never saw (an Arm that threw half-way); Disarm already disposes it.</summary>
    public void Dispose()
    {
        _group?.Dispose();
        _group = null;
    }

    public IReadOnlyList<string> Dialogs => _dialogs;

    public IReadOnlyList<OtherDocumentWrite> OtherDocuments => _otherWritten.Select(kv => new OtherDocumentWrite(kv.Key, kv.Value)).ToArray();

    /// <summary>ADR-041: every document born during the run is owned (<see cref="Owned"/>), none is merely "opened".</summary>
    public IReadOnlyList<string> DocumentsOpened => Array.Empty<string>();

    public IReadOnlyList<OwnedDocument> Owned => _owned.Report;

    public IReadOnlyList<FileWrite> Files => _owned.Files;

    /// <inheritdoc/>
    public IRunFiles RunFiles => _owned;

    public ChangeReceipt Changes => ChangeReceipt.From(
        _added.Select(kv => (kv.Key, kv.Value.Category, kv.Value.Name)),
        _modified.Select(kv => (kv.Key, kv.Value.Category, kv.Value.Name)),
        _deleted,
        _transactions);

    public void Arm(string title)
    {
        _app = _uiapp.Application;
        _app.DocumentChanged += OnDocumentChanged;
        _app.DocumentSaving += OnSaving;
        _app.DocumentSavingAs += OnSavingAs;
        _app.DocumentClosing += OnClosing;
        _app.DocumentSynchronizingWithCentral += OnSynchronizing;
        _app.FileExporting += OnFileExporting;
        _app.ViewExporting += OnViewExporting;
        _app.FailuresProcessing += OnFailuresProcessing;
        _app.DocumentOpened += OnDocumentOpened;
        _app.DocumentCreated += OnDocumentCreated;
        _uiapp.DialogBoxShowing += OnDialogBoxShowing;

        _before = OpenDocuments();
        if (_target.IsReadOnly || _target.IsModifiable)
        {
            throw new InvalidOperationException(_target.IsReadOnly ? "the target document is read-only" : "a transaction is already open on the target document");
        }
        _group = new TransactionGroup(_target, "Agent: " + title);
        if (_group.Start() != TransactionStatus.Started)
        {
            _group.Dispose();
            _group = null;
            throw new InvalidOperationException("the target document refused a transaction group");
        }
        foreach (Document doc in _app.Documents)
        {
            if (doc.IsLinked || doc.Equals(_target))
            {
                continue;
            }
            try
            {
                if (doc.IsReadOnly || doc.IsModifiable)
                {
                    _watch = true;
                    _notes.Add("watch:other_document");
                    continue;
                }
                var group = new TransactionGroup(doc, ReadGroupName);
                if (group.Start() == TransactionStatus.Started)
                {
                    _others.Add((doc, group));
                }
                else
                {
                    group.Dispose();
                    _watch = true;
                    _notes.Add("watch:group_refused");
                }
            }
            catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
            {
                _watch = true;
                _notes.Add("watch:group_refused");
                _log.Write("write guard: group refused on another document: " + ex.GetType().Name);
            }
        }
    }

    public GuardReport Disarm(IReadOnlyList<object> leftovers, bool keep)
    {
        Unsubscribe();
        bool leftOpen = RollBackLeftovers(leftovers);
        string[] ownedLeftOpen;
        try
        {
            ownedLeftOpen = CloseOwned();
        }
        catch (Exception ex)
        {
            // Never leave the target group undecided because an owned document misbehaved: the run is then not kept.
            _log.Write("write guard: closing owned documents failed: " + ex.GetType().Name + ": " + ex.Message);
            ownedLeftOpen = new[] { "?" };
        }
        if (ownedLeftOpen.Length > 0)
        {
            leftOpen = true;
            _notes.Add("owned_document_left_open");
        }
        var rolledBack = new List<string>();
        bool kept = false;
        try
        {
            if (_target.IsValidObject && _target.IsModifiable)
            {
                leftOpen = true;
                _notes.Add("open_transaction_left");
            }
            if (_group is not null && _group.IsValidObject && _group.HasStarted() && !_group.HasEnded())
            {
                if (keep && !leftOpen)
                {
                    // One undo entry named after the run (ADR-009): the script's transactions are merged into the group.
                    kept = _group.Assimilate() == TransactionStatus.Committed;
                    if (!kept)
                    {
                        _notes.Add("assimilate_failed");
                        if (_group.HasStarted() && !_group.HasEnded())
                        {
                            _group.RollBack();
                        }
                        rolledBack.Add("target");
                    }
                }
                else
                {
                    _group.RollBack();
                    rolledBack.Add("target");
                }
            }
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            kept = false;
            _notes.Add("target_group_failed");
            _log.Write("write guard: target group " + (keep ? "assimilate" : "rollback") + " failed: " + ex.GetType().Name + ": " + ex.Message);
        }
        finally
        {
            _group?.Dispose();
            _group = null;
        }
        try
        {
            // ADR-050: staged files reach their targets only now, and only for a kept run; the staging folder goes either way.
            _notes.AddRange(_owned.Settle(kept));
        }
        catch (Exception ex)
        {
            _notes.Add("staging_failed");
            _log.Write("write guard: staged files could not be settled: " + ex.GetType().Name + ": " + ex.Message);
        }
        for (int i = _others.Count - 1; i >= 0; i--)
        {
            (Document doc, TransactionGroup group) = _others[i];
            try
            {
                if (group.IsValidObject && group.HasStarted() && !group.HasEnded())
                {
                    group.RollBack();
                    rolledBack.Add(doc.IsValidObject ? "other_document" : "closed_document");
                }
            }
            catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
            {
                _notes.Add("group_rollback_failed");
                _log.Write("write guard: other group rollback failed: " + ex.GetType().Name + ": " + ex.Message);
            }
            finally
            {
                group.Dispose();
            }
        }
        _others.Clear();
        bool changed = _added.Count + _modified.Count + _deleted.Count > 0 || _transactions > 0;
        return new GuardReport(changed, _transactions, _blocked.ToArray(), rolledBack, _watch ? "watch" : "group", _notes.ToArray())
        {
            Kept = kept,
            OtherDocumentsWritten = OtherDocuments,
            DocumentsOpened = ownedLeftOpen,
            Owned = _owned.Report,
            OwnedLeftOpen = ownedLeftOpen.Length > 0,
            Files = _owned.Files,
        };
    }

    /// <summary>The open, non-linked documents other than the target (keys are the Revit documents).</summary>
    private List<(object Key, string Title)> OpenDocuments()
    {
        var list = new List<(object, string)>();
        try
        {
            foreach (Document doc in _uiapp.Application.Documents)
            {
                if (!doc.IsLinked && !doc.Equals(_target))
                {
                    list.Add((doc, doc.Title));
                }
            }
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            _log.Write("write guard: documents could not be listed: " + ex.GetType().Name);
        }
        return list;
    }

    /// <summary>
    /// ADR-041: closes, without saving, every owned document still open (found by events, and by comparing the open
    /// documents before the run and now). Returns the titles of those that could not be closed.
    /// </summary>
    private string[] CloseOwned()
    {
        List<(object Key, string Title)> now = OpenDocuments();
        _owned.NoteFromDiff(_before, now);
        var left = new List<string>();
        foreach ((object key, string title) in now)
        {
            if (!_owned.IsOwned(key))
            {
                continue;
            }
            try
            {
                var doc = (Document)key;
                if (doc.IsModifiable)
                {
                    _notes.Add("owned_document_transaction_left");
                }
                // Marked before closing: a closed Revit document can no longer be compared (Equals throws).
                _owned.Closed(key);
                if (!doc.Close(false))
                {
                    _owned.Reopened(key);
                    left.Add(title);
                }
            }
            catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
            {
                _owned.Reopened(key);
                left.Add(title);
                _log.Write("write guard: an owned document could not be closed: " + ex.GetType().Name + ": " + ex.Message);
            }
        }
        foreach (object key in _owned.StillOpen)
        {
            // Closed by the script itself: no longer among the open documents.
            if (!now.Any(n => OwnedDocuments.Same(n.Key, key)))
            {
                _owned.Closed(key);
            }
        }
        return left.ToArray();
    }

    private bool RollBackLeftovers(IReadOnlyList<object> leftovers)
    {
        bool any = false;
        foreach (object o in leftovers)
        {
            if (o is SubTransaction st && Try(() => st.IsValidObject && st.HasStarted() && !st.HasEnded()))
            {
                any = true;
                _notes.Add("sub_transaction_left_open");
                Try(() => st.RollBack() == TransactionStatus.RolledBack);
            }
        }
        foreach (object o in leftovers)
        {
            if (o is Transaction t && Try(() => t.IsValidObject && t.HasStarted() && !t.HasEnded()))
            {
                any = true;
                _notes.Add("transaction_left_open");
                Try(() => t.RollBack() == TransactionStatus.RolledBack);
            }
        }
        foreach (object o in leftovers)
        {
            if (o is TransactionGroup g && !ReferenceEquals(g, _group) && Try(() => g.IsValidObject && g.HasStarted() && !g.HasEnded()))
            {
                any = true;
                _notes.Add("group_left_open");
                Try(() => g.RollBack() == TransactionStatus.RolledBack);
            }
        }
        return any;
    }

    private bool Try(Func<bool> f)
    {
        try
        {
            return f();
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            _log.Write("write guard: " + ex.GetType().Name + ": " + ex.Message);
            return false;
        }
    }

    private void Unsubscribe()
    {
        try
        {
            _uiapp.DialogBoxShowing -= OnDialogBoxShowing;
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            _log.Write("write guard: dialog unsubscribe failed: " + ex.Message);
        }
        if (_app is null)
        {
            return;
        }
        _app.DocumentChanged -= OnDocumentChanged;
        _app.DocumentSaving -= OnSaving;
        _app.DocumentSavingAs -= OnSavingAs;
        _app.DocumentClosing -= OnClosing;
        _app.DocumentSynchronizingWithCentral -= OnSynchronizing;
        _app.FileExporting -= OnFileExporting;
        _app.ViewExporting -= OnViewExporting;
        _app.FailuresProcessing -= OnFailuresProcessing;
        _app.DocumentOpened -= OnDocumentOpened;
        _app.DocumentCreated -= OnDocumentCreated;
        _app = null;
    }

    private void OnDocumentChanged(object? sender, DocumentChangedEventArgs e)
    {
        if (e.Operation is UndoOperation.TransactionRolledBack or UndoOperation.TransactionGroupRolledBack)
        {
            return;
        }
        Document? doc;
        try
        {
            doc = e.GetDocument();
        }
        catch (Autodesk.Revit.Exceptions.ApplicationException)
        {
            doc = null;
        }
        if (doc is not null && !doc.Equals(_target) && (_owned.IsOwned(doc) || !_before.Any(b => OwnedDocuments.Same(b.Key, doc))))
        {
            // ADR-041: a document born during the run (an event may not have announced it) is owned, not "another document".
            NoteOpened(doc, OwnedHow.Opened);
            return;
        }
        if (doc is null || !doc.Equals(_target))
        {
            string title = doc is null ? "?" : doc.Title;
            _otherWritten[title] = _otherWritten.TryGetValue(title, out int n) ? n + 1 : 1;
            return;
        }
        _transactions++;
        try
        {
            foreach (ElementId id in e.GetAddedElementIds())
            {
                long v = Value(id);
                _added[v] = Describe(doc, id);
            }
            foreach (ElementId id in e.GetModifiedElementIds())
            {
                long v = Value(id);
                if (!_added.ContainsKey(v))
                {
                    _modified[v] = Describe(doc, id);
                }
            }
            foreach (ElementId id in e.GetDeletedElementIds())
            {
                long v = Value(id);
                // An element the script created and deleted in the same run never existed for the user.
                if (_added.Remove(v))
                {
                    continue;
                }
                _modified.Remove(v);
                _deleted.Add(v);
            }
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            _notes.Add("receipt_incomplete");
            _log.Write("write guard: receipt collection failed: " + ex.GetType().Name + ": " + ex.Message);
        }
    }

    private static (string Category, string? Name) Describe(Document doc, ElementId id)
    {
        try
        {
            Element? el = doc.GetElement(id);
            if (el is null)
            {
                return ("(unknown)", null);
            }
            string category = el.Category?.Name ?? el.GetType().Name;
            string? name;
            try
            {
                name = el.Name;
            }
            catch (Autodesk.Revit.Exceptions.ApplicationException)
            {
                name = null;
            }
            return (category, string.IsNullOrEmpty(name) ? null : name);
        }
        catch (Autodesk.Revit.Exceptions.ApplicationException)
        {
            return ("(unknown)", null);
        }
    }

    private static long Value(ElementId id)
    {
#if REVIT2024_OR_GREATER
        return id.Value;
#else
        return id.IntegerValue;
#endif
    }

    /// <summary>Fail-safe: whatever the bookkeeping does, the operation is cancelled when Revit lets it be.</summary>
    private void Block(RevitAPIPreEventArgs e, string what)
    {
        Rift.Ui.UiGuard.Cancelling("write guard " + what, () =>
        {
            if (!_blocked.Contains(what))
            {
                _blocked.Add(what);
            }
        }, () =>
        {
            if (e.Cancellable)
            {
                e.Cancel();
            }
        });
    }

    private void OnSaving(object? sender, DocumentSavingEventArgs e) => Block(e, "save");

    private void OnSavingAs(object? sender, DocumentSavingAsEventArgs e) =>
        Rift.Ui.UiGuard.FailSafe("write guard save_as", () => SavingAs(e), () => Block(e, "save_as"));

    private void SavingAs(DocumentSavingAsEventArgs e)
    {
        Document? doc = SafeDocument(e);
        SaveAsDecision decision = doc is null ? SaveAsDecision.NotOwned : _owned.DecideSaveAs(doc, e.PathName);
        if (decision == SaveAsDecision.Allowed)
        {
            // A staging path (ADR-050): the file reaches its declared target only if the run is kept.
            _owned.Saved(doc!, e.PathName);
            return;
        }
        if (decision == SaveAsDecision.StagingRequired && !_notes.Contains("save_as_not_staged"))
        {
            _notes.Add("save_as_not_staged");
        }
        Block(e, "save_as");
    }

    private void OnClosing(object? sender, DocumentClosingEventArgs e) =>
        Rift.Ui.UiGuard.FailSafe("write guard close", () => Closing(e), () => Block(e, "close"));

    private void Closing(DocumentClosingEventArgs e)
    {
        Document? doc = SafeDocument(e);
        if (doc is not null && _owned.MayClose(doc))
        {
            _owned.Closed(doc);
            return;
        }
        Block(e, "close");
    }

    private static Document? SafeDocument(RevitAPIPreDocEventArgs e)
    {
        try
        {
            return e.Document;
        }
        catch (Autodesk.Revit.Exceptions.ApplicationException)
        {
            return null;
        }
    }

    private void OnSynchronizing(object? sender, DocumentSynchronizingWithCentralEventArgs e) => Block(e, "sync");

    /// <inheritdoc/>
    public bool AllowExports { get; set; }

    private void OnFileExporting(object? sender, FileExportingEventArgs e) => Export(e);

    private void OnViewExporting(object? sender, ViewExportingEventArgs e) => Export(e);

    /// <summary>ADR-045: an export is let through and noted, except in a run that does not allow it (a dry run).</summary>
    private void Export(RevitAPIPreEventArgs e)
    {
        if (!AllowExports)
        {
            Block(e, "export");
        }
        else
        {
            Rift.Ui.UiGuard.Run("write guard export note", () =>
            {
                if (!_notes.Contains("export_allowed"))
                {
                    _notes.Add("export_allowed");
                }
            });
        }
    }

    private void OnDocumentOpened(object? sender, DocumentOpenedEventArgs e) =>
        Rift.Ui.UiGuard.Run("write guard opened", () => NoteOpened(e.Document, OwnedHow.Opened));

    private void OnDocumentCreated(object? sender, DocumentCreatedEventArgs e) =>
        Rift.Ui.UiGuard.Run("write guard created", () => NoteOpened(e.Document, OwnedHow.Created));

    private void NoteOpened(Document? doc, OwnedHow how)
    {
        // ADR-041 (narrows F-R14): a document opened or created by the script is owned by the run and closed when disarmed.
        if (doc is null || doc.IsLinked)
        {
            return;
        }
        _owned.Note(doc, doc.Title, how);
    }

    private void OnFailuresProcessing(object? sender, FailuresProcessingEventArgs e) =>
        Rift.Ui.UiGuard.FailSafe("write guard failures", () => FailuresProcessing(e), () =>
        {
            // Fail-safe: if the commit cannot be inspected, it is rolled back and the run condemned.
            bool committing = true;
            try
            {
                committing = e.GetFailuresAccessor().IsTransactionBeingCommitted();
            }
            catch (Exception ex) when (ex is not OutOfMemoryException)
            {
            }
            if (committing)
            {
                e.SetProcessingResult(FailureProcessingResult.ProceedWithRollBack);
                FailureRolledBack = true;
                _notes.Add("failure_rolled_back");
            }
        });

    private void FailuresProcessing(FailuresProcessingEventArgs e)
    {
        // ADR-010: warnings are dropped; errors roll the transaction back silently and condemn the whole run.
        FailuresAccessor fa = e.GetFailuresAccessor();
        if (!fa.IsTransactionBeingCommitted())
        {
            return;
        }
        NoteFailures(fa);
        fa.DeleteAllWarnings();
        if (fa.GetFailureMessages().Count > 0)
        {
            FailureHandlingOptions options = fa.GetFailureHandlingOptions();
            options.SetClearAfterRollback(true);
            fa.SetFailureHandlingOptions(options);
            e.SetProcessingResult(FailureProcessingResult.ProceedWithRollBack);
            FailureRolledBack = true;
            _notes.Add("failure_rolled_back");
        }
    }

    public IReadOnlyList<FailureNote> Failures => _failures;

    /// <summary>What Revit reported, before the warnings are deleted and the errors rolled back: text, severity, definition, elements.</summary>
    private void NoteFailures(FailuresAccessor fa)
    {
        try
        {
            foreach (FailureMessageAccessor m in fa.GetFailureMessages())
            {
                if (_failures.Count >= FailureNote.MaxPerRun)
                {
                    return;
                }
                string severity = m.GetSeverity() switch
                {
                    FailureSeverity.Warning => "warning",
                    FailureSeverity.Error => "error",
                    FailureSeverity.DocumentCorruption => "document_corruption",
                    _ => "none",
                };
                long[] ids = m.GetFailingElementIds().Take(FailureNote.MaxElementIds).Select(id => id.Value).ToArray();
                string? definition = m.GetFailureDefinitionId()?.Guid.ToString();
                _failures.Add(new FailureNote(severity, Rift.Core.Json.Sanitizer.Sanitize(m.GetDescriptionText() ?? string.Empty, 500), definition, ids));
            }
        }
        catch (Autodesk.Revit.Exceptions.ApplicationException ex)
        {
            // Reading the messages must never stop the guard from rolling back.
            _log.Write("failures: cannot read a failure message: " + ex.Message);
        }
    }

    private void OnDialogBoxShowing(object? sender, DialogBoxShowingEventArgs e)
    {
        // ADR-009: a dialog the script raises would block the API thread under the agent's run; it is cancelled and journaled.
        // Our own Keep/Discard dialog (shown after the script, before Disarm) carries the id rift.ask and passes.
        try
        {
            if (e is TaskDialogShowingEventArgs t && string.Equals(t.DialogId, AskDialogId, StringComparison.Ordinal))
            {
                return;
            }
            string id = e is TaskDialogShowingEventArgs td ? td.DialogId : e is MessageBoxShowingEventArgs ? "messagebox" : e.GetType().Name;
            _dialogs.Add(Rift.Core.Json.Sanitizer.Sanitize(id, 120) + ":cancel");
            if (!e.OverrideResult(2))
            {
                _notes.Add("dialog_override_refused");
            }
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            _notes.Add("dialog_override_failed");
            _log.Write("write guard: dialog override failed: " + ex.GetType().Name + ": " + ex.Message);
        }
    }
}
