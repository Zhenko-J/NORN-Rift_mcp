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
/// and sheets with Revit's <c>PrintManager</c> to a named printer (paper, or a printer that prints to a file the user
/// named; a virtual PDF printer is refused, see below). Printing produces paper or a file outside the model and cannot be called back: it needs a working mode, is
/// refused while another agent add-in is loaded, and Heimdall asks the user first. The printer, range and print setting
/// are chosen in one transaction <c>Agent: print_sheets</c>; Revit's printer is session-wide, so the session's printer
/// and print settings are put back as they were after the print, on success and on failure.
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
        if (toFile is not null && copies > 1)
        {
            throw new OperationException(ErrorCodes.BadRequest, "copies apply to paper only: printing to a file writes one file (pass copies 1)", refused: true);
        }
        progress.Report((10, name));
        // Revit's printer is session-wide (every open document follows SelectNewPrintDriver) and rolling a transaction back
        // does not put it back: the printer, print setting, range, view set and print-to-file state are read here and put
        // back after the print, on success and on failure alike.
        PrintState original = PrintState.Read(doc.PrintManager);
        string usedPrinter = original.Printer;
        string step = "reading the printer";
        bool submitted = false;
        List<string> restoreFailed = new();
        try
        {
            using var t = new Transaction(doc, "Agent: print_sheets");
            t.Start();
            try
            {
                PrintManager pm = doc.PrintManager;
                if (printer is not null && !string.Equals(printer, pm.PrinterName, StringComparison.Ordinal))
                {
                    step = "selecting the printer '" + printer + "'";
                    pm.SelectNewPrintDriver(printer);
                    pm = doc.PrintManager;
                }
                usedPrinter = pm.PrinterName;
                // Order matters: Revit answers "This property is not available" for a property the current state does
                // not offer (CombinedFile and PrintToFileName exist only once PrintToFile is on; copies only on paper).
                step = "choosing the views";
                pm.PrintRange = PrintRange.Select;
                ViewSheetSetting vss = pm.ViewSheetSetting;
                vss.CurrentViewSheetSet = vss.InSession;
                var set = new ViewSet();
                foreach (View v in views)
                {
                    set.Insert(v);
                }
                vss.CurrentViewSheetSet.Views = set;
                if (setting is not null)
                {
                    step = "choosing the print setting";
                    pm.PrintSetup.CurrentPrintSetting = setting;
                }
                step = toFile is not null ? "turning print to file on" : "turning print to file off";
                if (pm.PrintToFile != (toFile is not null))
                {
                    pm.PrintToFile = toFile is not null;
                }
                // Checked in Revit 2026 with "Microsoft Print to PDF": Revit sees it as a virtual PDF printer, keeps
                // PrintToFile off whatever is set and ignores PrintToFileName; the driver then asks the user for the
                // file name in a Windows dialog nobody expects (and the job fails when it is not answered). Such a
                // print is refused before anything is submitted; export_pdf writes a PDF to a named file.
                bool virtualPrinter = pm.IsVirtual != VirtualPrinterType.None;
                if ((toFile is not null && !pm.PrintToFile) || (toFile is null && virtualPrinter))
                {
                    throw new OperationException(ErrorCodes.BadRequest,
                        "the printer '" + Sanitizer.Sanitize(usedPrinter, 120) + "' " + (virtualPrinter ? "is a virtual printer that" : "")
                        + " does not take the file name from Revit: it would ask the user for it in a Windows dialog. Nothing was printed."
                        + " For a PDF use export_pdf (it writes to the folder and name you give); print_sheets is for paper"
                        + " or for a printer that prints to a file.", refused: true);
                }
                if (toFile is not null)
                {
                    if (views.Count > 1)
                    {
                        step = "choosing a combined file";
                        pm.CombinedFile = combined;
                    }
                    step = "naming the file";
                    pm.PrintToFileName = toFile;
                }
                else if (pm.CopyNumber != copies)
                {
                    step = "setting the number of copies";
                    pm.CopyNumber = copies;
                }
                step = "applying the print settings";
                pm.Apply();
                progress.Report((40, "submitting " + views.Count + " view(s) to " + usedPrinter));
                step = "submitting the print";
                submitted = pm.SubmitPrint();
            }
            finally
            {
                // Put the session back first (inside the open transaction, which Revit needs for the print setting and
                // the view set), then keep the transaction on success, roll it back on failure.
                restoreFailed = original.Restore(doc);
                if (t.HasStarted() && !t.HasEnded())
                {
                    if (submitted)
                    {
                        t.Commit();
                    }
                    else
                    {
                        t.RollBack();
                    }
                }
            }
        }
        catch (OperationException)
        {
            throw;
        }
        catch (Exception ex) when (SettingsDocumentGuards.IsRevitRefusal(ex))
        {
            _services.Log.Write(name + " failed while " + step + ": " + ex.GetType().Name + " " + ex.Message);
            string restored = restoreFailed.Count == 0
                ? " The printer and print settings are back as they were ('" + Sanitizer.Sanitize(original.Printer, 120) + "')."
                : " Could not put back: " + string.Join("; ", restoreFailed) + " (the session printer was '" + Sanitizer.Sanitize(original.Printer, 120) + "').";
            throw new OperationException(ErrorCodes.BadRequest,
                name + " failed while " + Sanitizer.Sanitize(step, 160) + ": " + Sanitizer.Sanitize(ex.Message, 300)
                + " (printer '" + Sanitizer.Sanitize(usedPrinter, 120) + "')." + restored, refused: true);
        }
        if (!submitted)
        {
            // SubmitPrint answered false: nothing went to the printer. That is a failure, not a receipt.
            string back = restoreFailed.Count == 0
                ? " The printer and print settings are back as they were."
                : " Could not put back: " + string.Join("; ", restoreFailed) + ".";
            throw new OperationException(ErrorCodes.BadRequest,
                name + ": Revit did not start the print on '" + Sanitizer.Sanitize(usedPrinter, 120)
                + "' (printer unreachable, or it needs an answer in a dialog). Nothing was printed." + back, refused: true);
        }
        _services.Log.Write("print submitted by the assistant (" + views.Count + " views, to file=" + (toFile is not null) + ")");
        JsonObject described = SettingsDocumentGuards.Describe(doc, submitted ? "submitted to the printer" : "the printer refused the job");
        described["printer"] = Sanitizer.Sanitize(usedPrinter, 200);
        described["views"] = new JsonArray(views.Select(v => (JsonNode?)new JsonObject { ["id"] = v.Id.Value, ["name"] = Sanitizer.Sanitize(v.Name, 260) }).ToArray());
        described["copies"] = copies;
        described["to_file"] = toFile;
        described["submitted"] = submitted;
        described["session_printer"] = Sanitizer.Sanitize(original.Printer, 200);
        described["settings_restored"] = restoreFailed.Count == 0;
        if (restoreFailed.Count > 0)
        {
            described["restore_failed"] = new JsonArray(restoreFailed.Select(s => (JsonNode?)s).ToArray());
        }
        described["undo"] = "paper or a file cannot be called back; the session's printer and print settings are put back as they were";
        return described;
    }

    /// <summary>The session's print state before the call, put back after it (Revit's printer is shared by every open document).</summary>
    private sealed class PrintState
    {
        public string Printer { get; private init; } = "";
        private IPrintSetting? _setting;
        private PrintRange _range;
        private bool _toFile;
        private IViewSheetSet? _currentSet;
        private ViewSet? _inSessionViews;

        public static PrintState Read(PrintManager pm)
        {
            var s = new PrintState { Printer = pm.PrinterName };
            s._setting = Try(() => pm.PrintSetup.CurrentPrintSetting);
            s._range = pm.PrintRange;
            s._toFile = Try(() => pm.PrintToFile);
            s._currentSet = Try(() => pm.ViewSheetSetting.CurrentViewSheetSet);
            s._inSessionViews = Try(() =>
            {
                var copy = new ViewSet();
                foreach (View v in pm.ViewSheetSetting.InSession.Views)
                {
                    copy.Insert(v);
                }
                return copy;
            });
            return s;
        }

        /// <summary>Puts every part back it can; returns what could not be put back (empty when all is back).</summary>
        public List<string> Restore(Document doc)
        {
            var failed = new List<string>();
            void Step(string what, Action action)
            {
                try
                {
                    action();
                }
                catch (Exception ex) when (SettingsDocumentGuards.IsRevitRefusal(ex))
                {
                    failed.Add(what + ": " + Sanitizer.Sanitize(ex.Message, 120));
                }
            }
            if (!string.Equals(doc.PrintManager.PrinterName, Printer, StringComparison.Ordinal))
            {
                Step("printer", () => doc.PrintManager.SelectNewPrintDriver(Printer));
            }
            PrintManager pm = doc.PrintManager;
            if (_inSessionViews is not null)
            {
                Step("in-session view set", () => pm.ViewSheetSetting.InSession.Views = _inSessionViews);
            }
            if (_currentSet is not null)
            {
                Step("current view/sheet set", () => pm.ViewSheetSetting.CurrentViewSheetSet = _currentSet);
            }
            if (_setting is not null)
            {
                Step("print setting", () => pm.PrintSetup.CurrentPrintSetting = _setting);
            }
            if (pm.PrintRange != _range)
            {
                Step("print range", () => pm.PrintRange = _range);
            }
            if (Try(() => pm.PrintToFile) != _toFile)
            {
                Step("print to file", () => pm.PrintToFile = _toFile);
            }
            Step("applying", () => pm.Apply());
            if (!string.Equals(doc.PrintManager.PrinterName, Printer, StringComparison.Ordinal) && !failed.Any(f => f.StartsWith("printer", StringComparison.Ordinal)))
            {
                failed.Add("printer: still '" + Sanitizer.Sanitize(doc.PrintManager.PrinterName, 120) + "'");
            }
            return failed;
        }

        private static T? Try<T>(Func<T> read)
        {
            try
            {
                return read();
            }
            catch (Exception ex) when (SettingsDocumentGuards.IsRevitRefusal(ex))
            {
                return default;
            }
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
