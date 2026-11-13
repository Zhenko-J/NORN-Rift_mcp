// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.PlottingServices;

using Rift.Core;
using Rift.Core.IO;
using Rift.Core.Json;
using Rift.Core.Protocol;
using Rift.Scripting.AutoCad;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// ADR-039 §5, ADR-044, domain autocad: <c>plot.export</c> (tool <c>acad_export_pdf</c>), one PDF or DWF file per layout
/// into a folder the user chose. It runs outside any guard, in the application context, with background plotting off for
/// its duration and restored after. Each layout is plotted with its own saved page setup, only the plotter replaced by the
/// format's (<c>DWG To PDF.pc3</c>, <c>DWF6 ePlot.pc3</c>) on a copy of the settings that never enters the drawing: no layout
/// changes. A layout whose paper size the plotter does not have keeps the plotter's default size and says so. Nothing is
/// asked and no progress window is shown in AutoCAD.
/// </summary>
[DiscoveredToolHandler]
internal sealed class AcadPlotOp : IToolHandler
{
    public const string Export = "acadplot.export";

    private static readonly string[] s_names = { Export };

    private readonly AcadToolServices _services;

    public AcadPlotOp(AcadToolServices services) => _services = services;

    public string Prefix => "acadplot.";

    public IEnumerable<string> Names => s_names;

    /// <summary>Application context (ADR-044): plotting writes files, never the drawing, and leaves no undo entry.</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        if (name != Export)
        {
            throw new OperationException(ErrorCodes.BadRequest, "unknown plot operation " + Sanitizer.Sanitize(name, 64), refused: true);
        }
        Document doc = AcApp.DocumentManager.MdiActiveDocument
            ?? throw new OperationException(ErrorCodes.NoDocument, "no drawing is open in AutoCAD", refused: true);
        RunQueryOp.CheckExpectedDocument(request, _services.RunHost().Target);
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        (string device, string extension) = AcadArgs.PlotFormat(AcadArgs.Str(inputs, "format"));
        string folder = ExportPaths.Folder(AcadArgs.Str(inputs, "folder"), Forbidden());
        bool overwrite = AcadArgs.Flag(inputs, "overwrite");
        string stem = ExportPaths.Stem(AcadArgs.Str(inputs, "name"), Path.GetFileNameWithoutExtension(doc.Name));
        IReadOnlyList<string> wanted = AcadArgs.Names(new JsonObject { ["names"] = inputs["layouts"]?.DeepClone() });
        if (PlotFactory.ProcessPlotState != ProcessPlotState.NotPlotting)
        {
            throw new OperationException(ErrorCodes.AcadBusy, "AutoCAD is already plotting", refused: true);
        }

        List<(ObjectId Id, string Name)> layouts = Layouts(doc, wanted);
        var plans = layouts.Select(l => (l.Id, l.Name, File: Path.Combine(folder, ExportPaths.Stem(stem + "-" + l.Name, stem) + extension))).ToList();
        string[] existing = plans.Where(p => File.Exists(p.File)).Select(p => p.File).ToArray();
        if (existing.Length > 0 && !overwrite)
        {
            throw new OperationException(ErrorCodes.FileExists, existing.Length + " file(s) of this export already in the folder; pass overwrite true to replace them",
                new JsonObject { ["existing"] = existing.Length }, refused: true);
        }
        Directory.CreateDirectory(folder);

        object background = AcApp.GetSystemVariable("BACKGROUNDPLOT");
        var written = new JsonArray();
        var notes = new JsonArray();
        AcApp.SetSystemVariable("BACKGROUNDPLOT", (short)0);
        try
        {
            using DocumentLock lk = doc.LockDocument();
            using Transaction tx = doc.Database.TransactionManager.StartTransaction();
            int i = 0;
            foreach ((ObjectId id, string layoutName, string file) in plans)
            {
                cancellation.ThrowIfCancellationRequested();
                progress.Report((100 * i++ / Math.Max(1, plans.Count), layoutName));
                string? note = PlotOne(tx, doc, id, device, file);
                written.Add(new JsonObject { ["layout"] = Sanitizer.Sanitize(layoutName, 260), ["file"] = file });
                if (note is not null)
                {
                    notes.Add(Sanitizer.Sanitize(layoutName, 260) + ": " + note);
                }
            }
            // Nothing of the drawing was opened for write: the transaction only read the layouts.
            tx.Abort();
        }
        finally
        {
            AcApp.SetSystemVariable("BACKGROUNDPLOT", background);
        }
        _services.Log.Write("plot export by the assistant: " + plans.Count + " layout(s), " + extension);
        return new JsonObject { ["format"] = extension.TrimStart('.'), ["folder"] = folder, ["files"] = written, ["notes"] = notes };
    }

    /// <summary>The paper layouts in tab order (or the ones named; <c>Model</c> may be named), refused when one is missing.</summary>
    private static List<(ObjectId Id, string Name)> Layouts(Document doc, IReadOnlyList<string> wanted)
    {
        var all = new List<(ObjectId Id, string Name, int Tab, bool Model)>();
        using (Transaction tx = doc.Database.TransactionManager.StartTransaction())
        {
            var dict = (DBDictionary)tx.GetObject(doc.Database.LayoutDictionaryId, OpenMode.ForRead);
            foreach (DBDictionaryEntry e in dict)
            {
                var layout = (Layout)tx.GetObject(e.Value, OpenMode.ForRead);
                all.Add((e.Value, layout.LayoutName, layout.TabOrder, layout.ModelType));
            }
            tx.Abort();
        }
        if (wanted.Count == 0)
        {
            List<(ObjectId, string)> paper = all.Where(l => !l.Model).OrderBy(l => l.Tab).Select(l => (l.Id, l.Name)).ToList();
            return paper.Count > 0
                ? paper
                : throw new OperationException(ErrorCodes.BadRequest, "the drawing has no paper layout: pass layouts [\"Model\"] to plot model space", refused: true);
        }
        var chosen = new List<(ObjectId, string)>();
        foreach (string w in wanted)
        {
            var match = all.Where(l => string.Equals(l.Name, w, StringComparison.OrdinalIgnoreCase)).ToList();
            if (match.Count == 0)
            {
                throw new OperationException(ErrorCodes.BadRequest, "no layout named " + Sanitizer.Sanitize(w, 120) + " (acad_list_layouts gives them)", refused: true);
            }
            chosen.Add((match[0].Id, match[0].Name));
        }
        return chosen;
    }

    /// <summary>Plots one layout to <paramref name="file"/>; returns a note when the paper size had to change.</summary>
    private static string? PlotOne(Transaction tx, Document doc, ObjectId layoutId, string device, string file)
    {
        var layout = (Layout)tx.GetObject(layoutId, OpenMode.ForRead);
        string? note = null;
        using var settings = new PlotSettings(layout.ModelType);
        settings.CopyFrom(layout);
        PlotSettingsValidator validator = PlotSettingsValidator.Current;
        string media = layout.CanonicalMediaName;
        validator.SetPlotConfigurationName(settings, device, null);
        validator.RefreshLists(settings);
        if (!string.IsNullOrEmpty(media) && validator.GetCanonicalMediaNameList(settings).Cast<string>().Contains(media, StringComparer.Ordinal))
        {
            validator.SetCanonicalMediaName(settings, media);
        }
        else
        {
            note = "paper size " + (string.IsNullOrEmpty(media) ? "(none)" : media) + " not offered by " + device + ": its default size was used";
        }
        using var info = new PlotInfo { Layout = layoutId, OverrideSettings = settings };
        using var check = new PlotInfoValidator { MediaMatchingPolicy = MatchingPolicy.MatchEnabled };
        check.Validate(info);
        using PlotEngine engine = PlotFactory.CreatePublishEngine();
        using var shown = new PlotProgressDialog(false, 1, false);
        engine.BeginPlot(shown, null);
        engine.BeginDocument(info, doc.Name, null, 1, true, file);
        using (var page = new PlotPageInfo())
        {
            engine.BeginPage(page, info, true, null);
        }
        engine.BeginGenerateGraphics(null);
        engine.EndGenerateGraphics(null);
        engine.EndPage(null);
        engine.EndDocument(null);
        engine.EndPlot(null);
        return note;
    }

    private static string[] Forbidden() => new[]
    {
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Brand.Id),
        Path.GetDirectoryName(typeof(AcadPlotOp).Assembly.Location) ?? string.Empty,
    };
}
