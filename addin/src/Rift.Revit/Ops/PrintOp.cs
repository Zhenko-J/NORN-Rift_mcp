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
/// ADR-043, domain <c>settings_schedules_worksharing_documents</c>, <c>op: tool</c> name <c>printing.submit</c>: prints views
/// and sheets with Revit's <c>PrintManager</c> to a named printer (paper, or a PDF printer writing to a file the user
/// named). Printing produces paper or a file outside the model and cannot be called back: it needs a working mode, is
/// refused while another agent add-in is loaded, and Heimdall asks the user first. The printer, range and print setting
/// are chosen in one transaction <c>Agent: print_sheets</c> (Revit keeps them as the document's in-session settings).
/// </summary>
[DiscoveredToolHandler]
internal sealed class PrintOp : IToolHandler
{
    public const string Submit = "printing.submit";

    private static readonly string[] s_names = { Submit };
    private static readonly string[] s_fileExtensions = { ".pdf", ".prn", ".plt", ".xps", ".oxps" };

    private readonly RevitToolServices _services;

    public PrintOp(RevitToolServices services) => _services = services;

    public string Prefix => "printing.";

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
            throw new OperationException(ErrorCodes.BadRequest, "print the views of a project; a family document is not printed here", refused: true);
        }
        IReadOnlyList<View> views = Views(doc, inputs);
        string? printer = DocumentFiles.Text(inputs, "printer");
        string? settingName = DocumentFiles.Text(inputs, "print_setting");
        PrintSetting? setting = settingName is null ? null
            : new FilteredElementCollector(doc).OfClass(typeof(PrintSetting)).Cast<PrintSetting>().FirstOrDefault(s => s.Name == settingName)
                ?? throw new OperationException(ErrorCodes.BadRequest, "no print setting named '" + Sanitizer.Sanitize(settingName, 120) + "'", refused: true);
        int copies = DocumentFiles.Number(inputs, "copies", 1, 1, 20);
        bool combined = DocumentFiles.Flag(inputs, "combined", true);
        string? toFile = DocumentFiles.Text(inputs, "to_file") is { } f
            ? DocumentFiles.Check(f, s_fileExtensions, "to_file", mustExist: false, DocumentFiles.Flag(inputs, "overwrite", false), _services.ForbiddenRoots)
            : null;
        progress.Report((10, name));
        try
        {
            PrintManager pm = doc.PrintManager;
            bool submitted;
            using (var t = new Transaction(doc, "Agent: print_sheets"))
            {
                t.Start();
                try
                {
                    if (printer is not null)
                    {
                        pm.SelectNewPrintDriver(printer);
                    }
                    pm.PrintRange = PrintRange.Select;
                    var set = new ViewSet();
                    foreach (View v in views)
                    {
                        set.Insert(v);
                    }
                    pm.ViewSheetSetting.CurrentViewSheetSet.Views = set;
                    if (setting is not null)
                    {
                        pm.PrintSetup.CurrentPrintSetting = setting;
                    }
                    pm.CombinedFile = combined;
                    pm.CopyNumber = copies;
                    pm.PrintToFile = toFile is not null;
                    if (toFile is not null)
                    {
                        pm.PrintToFileName = toFile;
                    }
                    pm.Apply();
                    progress.Report((40, "submitting " + views.Count + " view(s) to " + pm.PrinterName));
                    submitted = pm.SubmitPrint();
                    t.Commit();
                }
                finally
                {
                    if (t.HasStarted() && !t.HasEnded())
                    {
                        t.RollBack();
                    }
                }
            }
            _services.Log.Write("print submitted by the assistant (" + views.Count + " views, to file=" + (toFile is not null) + ")");
            JsonObject described = SettingsDocumentGuards.Describe(doc, submitted ? "submitted to the printer" : "the printer refused the job");
            described["printer"] = Sanitizer.Sanitize(pm.PrinterName, 200);
            described["views"] = new JsonArray(views.Select(v => (JsonNode?)new JsonObject { ["id"] = v.Id.Value, ["name"] = Sanitizer.Sanitize(v.Name, 260) }).ToArray());
            described["copies"] = copies;
            described["to_file"] = toFile;
            described["submitted"] = submitted;
            described["undo"] = "paper or a file cannot be called back; the print settings chosen are one undo entry 'Agent: print_sheets'";
            return described;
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

    /// <summary>The views and sheets to print: <c>views</c> (ids, names or sheet numbers) or the views of <c>sheet_set</c>.</summary>
    private static IReadOnlyList<View> Views(Document doc, JsonObject inputs)
    {
        IReadOnlyList<string> refs = DocumentFiles.Texts(inputs, "views");
        string? setName = DocumentFiles.Text(inputs, "sheet_set");
        if ((refs.Count > 0) == (setName is not null))
        {
            throw new OperationException(ErrorCodes.BadRequest, "pass views or sheet_set (one of them)", refused: true);
        }
        if (setName is not null)
        {
            ViewSheetSet set = new FilteredElementCollector(doc).OfClass(typeof(ViewSheetSet)).Cast<ViewSheetSet>().FirstOrDefault(s => s.Name == setName)
                ?? throw new OperationException(ErrorCodes.BadRequest, "no view/sheet set named '" + Sanitizer.Sanitize(setName, 120) + "' (create_sheet_set)", refused: true);
            List<View> inSet = set.Views.Cast<View>().ToList();
            return inSet.Count > 0 ? inSet : throw new OperationException(ErrorCodes.BadRequest, "the set is empty", refused: true);
        }
        View[] all = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>().Where(v => !v.IsTemplate && v.CanBePrinted).ToArray();
        var found = new List<View>();
        foreach (string r in refs)
        {
            View? v = long.TryParse(r, NumberStyles.Integer, CultureInfo.InvariantCulture, out long id) ? all.FirstOrDefault(x => x.Id.Value == id) : null;
            v ??= all.OfType<ViewSheet>().FirstOrDefault(s => s.SheetNumber == r) ?? all.FirstOrDefault(x => x.Name == r);
            found.Add(v ?? throw new OperationException(ErrorCodes.BadRequest, "no printable view or sheet '" + Sanitizer.Sanitize(r, 120) + "'", refused: true));
        }
        if (found.Count > 500)
        {
            throw new OperationException(ErrorCodes.BadRequest, "print at most 500 views at a time", refused: true);
        }
        return found;
    }
}
