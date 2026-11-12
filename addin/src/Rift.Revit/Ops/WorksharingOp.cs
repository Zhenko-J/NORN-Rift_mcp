// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

using Rift.Core.Json;
using Rift.Core.Protocol;
using Rift.Revit.Dispatch;
using Rift.Scripting.Documents;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain <c>settings_schedules_worksharing_documents</c>, <c>op: tool</c> names <c>workshare.enable|central|active</c>:
/// worksharing operations that Revit runs outside its undo, so outside the script guards and without a dry run.
/// <c>enable</c> turns worksharing on (it cannot be turned off: a detached copy is the only way back); <c>central</c>
/// reloads the latest changes, borrows elements or worksets, relinquishes, or synchronises with options; <c>active</c>
/// sets the active workset. All need a working mode and are refused while another agent add-in is loaded; in Heimdall the
/// server asks the user before <c>enable</c> and <c>central</c> (ADR-042 §7 refuses these members to assistant scripts).
/// </summary>
[DiscoveredToolHandler]
internal sealed class WorksharingOp : IToolHandler
{
    public const string Enable = "workshare.enable";
    public const string Central = "workshare.central";
    public const string Active = "workshare.active";

    private static readonly string[] s_names = { Enable, Central, Active };

    private readonly RevitToolServices _services;

    public WorksharingOp(RevitToolServices services) => _services = services;

    public string Prefix => "workshare.";

    public IEnumerable<string> Names => s_names;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        SettingsDocumentGuards.RequireMode(request);
        SettingsDocumentGuards.RefuseWithOtherAgents(_services.Config(), name);
        UIApplication uiapp = RevitDispatcher.Current;
        Document doc = SettingsDocumentGuards.Target(uiapp, request);
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        if (doc.IsFamilyDocument)
        {
            throw new OperationException(ErrorCodes.BadRequest, "a family document is not workshared", refused: true);
        }
        progress.Report((10, name));
        try
        {
            return name switch
            {
                Enable => EnableWorksharing(doc, inputs),
                Central => CentralOperation(doc, inputs, progress),
                Active => SetActive(doc, inputs),
                _ => throw new OperationException(ErrorCodes.BadRequest, "unknown worksharing operation " + name, refused: true),
            };
        }
        catch (OperationException)
        {
            throw;
        }
        catch (Exception ex) when (SettingsDocumentGuards.IsRevitRefusal(ex))
        {
            _services.Log.Write(name + " failed: " + ex.GetType().Name + " " + ex.Message);
            throw new OperationException(ErrorCodes.BadRequest, name + " failed: " + Sanitizer.Sanitize(ex.Message, 300), refused: true);
        }
    }

    private JsonNode EnableWorksharing(Document doc, JsonObject inputs)
    {
        if (doc.IsWorkshared)
        {
            throw new OperationException(ErrorCodes.BadRequest, "the document is already workshared", refused: true);
        }
        if (!doc.CanEnableWorksharing())
        {
            throw new OperationException(ErrorCodes.BadRequest, "Revit cannot enable worksharing on this document now", refused: true);
        }
        string levels = Sanitizer.Sanitize(DocumentFiles.Text(inputs, "levels_grids_workset") ?? "Shared Levels and Grids", 120);
        string other = Sanitizer.Sanitize(DocumentFiles.Text(inputs, "default_workset") ?? "Workset1", 120);
        if (string.Equals(levels, other, StringComparison.Ordinal))
        {
            throw new OperationException(ErrorCodes.BadRequest, "the two worksets need different names", refused: true);
        }
        doc.EnableWorksharing(levels, other);
        _services.Log.Write("worksharing enabled by the assistant");
        JsonObject described = SettingsDocumentGuards.Describe(doc, "worksharing enabled");
        described["worksets"] = new JsonArray(levels, other);
        described["next"] = "save the document as the central model (save_document_as with as_central true) before others open it";
        described["undo"] = "worksharing cannot be turned off; a copy opened detached with discard_worksets is not workshared";
        return described;
    }

    private JsonNode CentralOperation(Document doc, JsonObject inputs, IProgress<(int Percent, string Message)> progress)
    {
        CentralRequest req = CentralRequest.Parse(inputs);
        if (!doc.IsWorkshared)
        {
            throw new OperationException(ErrorCodes.BadRequest, "the document is not workshared (enable_worksharing)", refused: true);
        }
        if (doc.IsDetached)
        {
            throw new OperationException(ErrorCodes.BadRequest, "the document is detached from central: save it as a new central first", refused: true);
        }
        JsonObject described = SettingsDocumentGuards.Describe(doc, req.Operation);
        progress.Report((30, req.Operation));
        switch (req.Operation)
        {
            case CentralRequest.ReloadLatest:
                doc.ReloadLatest(new ReloadLatestOptions());
                described["has_all_changes_from_central"] = doc.HasAllChangesFromCentral();
                break;
            case CentralRequest.Borrow:
                described["borrowed_elements"] = BorrowElements(doc, req.Elements);
                described["borrowed_worksets"] = BorrowWorksets(doc, req.Worksets);
                break;
            case CentralRequest.Relinquishing:
            {
                RelinquishedItems items = WorksharingUtils.RelinquishOwnership(doc, Options(req.Relinquish), new TransactWithCentralOptions());
                described["relinquished_elements"] = items.GetRelinquishedElements().Count;
                described["relinquished_worksets"] = items.GetRelinquishedWorksets().Count;
                break;
            }
            default:
            {
                var sync = new SynchronizeWithCentralOptions
                {
                    Comment = Sanitizer.Sanitize(req.Comment ?? "synchronised by the assistant", 500),
                    Compact = req.Compact,
                    SaveLocalBefore = req.SaveLocal,
                    SaveLocalAfter = req.SaveLocal,
                };
                sync.SetRelinquishOptions(Options(req.Relinquish));
                doc.SynchronizeWithCentral(new TransactWithCentralOptions(), sync);
                described["compact"] = req.Compact;
                break;
            }
        }
        _services.Log.Write("worksharing " + req.Operation + " by the assistant");
        described["undo"] = "Revit's undo does not cover exchanges with the central model";
        return described;
    }

    private static RelinquishOptions Options(RelinquishFlags flags) => new(false)
    {
        CheckedOutElements = flags.BorrowedElements,
        UserWorksets = flags.UserWorksets,
        ViewWorksets = flags.ViewWorksets,
        FamilyWorksets = flags.FamilyWorksets,
        StandardWorksets = flags.StandardWorksets,
    };

    private static JsonObject BorrowElements(Document doc, IReadOnlyList<string> refs)
    {
        var ids = new List<ElementId>();
        foreach (string r in refs)
        {
            if (!long.TryParse(r, NumberStyles.Integer, CultureInfo.InvariantCulture, out long id) || doc.GetElement(new ElementId(id)) is null)
            {
                throw new OperationException(ErrorCodes.BadRequest, "element " + Sanitizer.Sanitize(r, 40) + " not found (elements are ids)", refused: true);
            }
            ids.Add(new ElementId(id));
        }
        if (ids.Count == 0)
        {
            return new JsonObject { ["asked"] = 0, ["borrowed"] = 0 };
        }
        ICollection<ElementId> got = WorksharingUtils.CheckoutElements(doc, ids);
        var others = ids.Where(i => WorksharingUtils.GetCheckoutStatus(doc, i) == CheckoutStatus.OwnedByOtherUser).Select(i => (JsonNode?)i.Value).Take(200).ToArray();
        return new JsonObject { ["asked"] = ids.Count, ["borrowed"] = got.Count, ["owned_by_others"] = new JsonArray(others) };
    }

    private static JsonObject BorrowWorksets(Document doc, IReadOnlyList<string> refs)
    {
        if (refs.Count == 0)
        {
            return new JsonObject { ["asked"] = 0, ["borrowed"] = 0 };
        }
        var ids = refs.Select(r => UserWorkset(doc, r).Id).ToList();
        ICollection<WorksetId> got = WorksharingUtils.CheckoutWorksets(doc, ids);
        return new JsonObject { ["asked"] = ids.Count, ["borrowed"] = got.Count };
    }

    private JsonNode SetActive(Document doc, JsonObject inputs)
    {
        if (!doc.IsWorkshared)
        {
            throw new OperationException(ErrorCodes.BadRequest, "the document is not workshared", refused: true);
        }
        string reference = DocumentFiles.Text(inputs, "workset") ?? throw new OperationException(ErrorCodes.BadRequest, "workset is required", refused: true);
        WorksetTable table = doc.GetWorksetTable();
        Workset before = table.GetWorkset(table.GetActiveWorksetId());
        Workset target = UserWorkset(doc, reference);
        if (!target.IsOpen)
        {
            throw new OperationException(ErrorCodes.BadRequest, "workset '" + Sanitizer.Sanitize(target.Name, 120) + "' is closed: it cannot be active", refused: true);
        }
        table.SetActiveWorksetId(target.Id);
        _services.Log.Write("active workset set by the assistant");
        JsonObject described = SettingsDocumentGuards.Describe(doc, "active workset set");
        described["before"] = before is null ? null : Sanitizer.Sanitize(before.Name, 120);
        described["active_workset"] = Sanitizer.Sanitize(target.Name, 120);
        described["editable"] = target.IsEditable;
        return described;
    }

    private static Workset UserWorkset(Document doc, string reference)
    {
        Workset[] user = new FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset).ToWorksets().ToArray();
        Workset[] found = user.Where(w => string.Equals(w.Name, reference, StringComparison.Ordinal)
            || string.Equals(w.Id.IntegerValue.ToString(CultureInfo.InvariantCulture), reference, StringComparison.Ordinal)).ToArray();
        if (found.Length == 0)
        {
            found = user.Where(w => string.Equals(w.Name, reference, StringComparison.OrdinalIgnoreCase)).ToArray();
        }
        return found.Length == 1
            ? found[0]
            : throw new OperationException(ErrorCodes.BadRequest, "user workset '" + Sanitizer.Sanitize(reference, 120) + "' " + (found.Length == 0 ? "not found (list_worksets)" : "is ambiguous"), refused: true);
    }
}
