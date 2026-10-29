// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

using Rift.AutoCAD.Dispatch;
using Rift.Core.Config;
using Rift.Core.Policy;
using Rift.Core.Protocol;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// M5 tranche 1 prototype (ADR-039, uncertainties 1 and 2): measures, on a SANDBOX drawing only, whether what one job
/// commits inside the command context is undone by a single <c>U</c>, and whether a transaction can be held on an open
/// drawing that is not active. Not an MCP tool: reached only through <c>op: tool</c> by the acceptance script; removed or
/// turned into a selftest check once the answers are recorded in ADR-039.
/// </summary>
internal sealed class AcadProbeOp : IToolHandler
{
    private static readonly string[] s_names = { "probe.undo.make", "probe.undo.u", "probe.undo.check", "probe.inactive" };

    private readonly Func<RiftConfig> _config;

    public AcadProbeOp(Func<RiftConfig> config)
    {
        _config = config;
    }

    public string Prefix => "probe.";

    public IEnumerable<string> Names => s_names;

    /// <summary>Only the probe that commits lines runs as a command; posting the U and checking run in the application context.</summary>
    public bool MayWrite(string name, RequestEnvelope request) => name == "probe.undo.make";

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        Document doc = AcApp.DocumentManager.MdiActiveDocument
            ?? throw new OperationException(ErrorCodes.NoDocument, "no drawing is open in AutoCAD");
        string? path = AcadContextOp.PathOf(doc);
        if (DocumentClassifier.Classify(path, _config()) != DocumentClass.Sandbox)
        {
            throw new OperationException(ErrorCodes.BadRequest, "the undo probe runs only on a drawing whose file name carries a SANDBOX marker", refused: true);
        }
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        return name switch
        {
            "probe.undo.make" => Make(doc),
            "probe.undo.u" => PostUndo(doc),
            "probe.undo.check" => Check(doc, inputs),
            "probe.inactive" => Inactive(doc),
            _ => throw new OperationException(ErrorCodes.BadRequest, "unknown probe " + name, refused: true),
        };
    }

    /// <summary>Two transactions in one job, each committing one line on a probe layer: one undo entry should hold both.</summary>
    private static JsonObject Make(Document doc)
    {
        Database db = doc.Database;
        var handles = new JsonArray();
        for (int i = 0; i < 2; i++)
        {
            using Transaction tx = db.TransactionManager.StartTransaction();
            var space = (BlockTableRecord)tx.GetObject(db.CurrentSpaceId, OpenMode.ForWrite);
            using var line = new Line(new Point3d(0, i * 100, 0), new Point3d(1000, i * 100, 0));
            space.AppendEntity(line);
            tx.AddNewlyCreatedDBObject(line, true);
            handles.Add(line.Handle.ToString(CultureInfo.InvariantCulture));
            tx.Commit();
        }
        return new JsonObject
        {
            ["handles"] = handles,
            ["command_context"] = AcadDispatcher.InCommandContext,
            ["dbmod"] = SysVarInt("DBMOD"),
        };
    }

    /// <summary>Posts one <c>U</c> as the user would type it; it runs after this job's command has ended.</summary>
    private static JsonObject PostUndo(Document doc)
    {
        doc.SendStringToExecute("_.U ", true, false, false);
        return new JsonObject { ["posted"] = "_.U" };
    }

    private static JsonObject Check(Document doc, JsonObject inputs)
    {
        Database db = doc.Database;
        var result = new JsonArray();
        foreach (JsonNode? h in inputs["handles"] as JsonArray ?? new JsonArray())
        {
            string text = h?.GetValue<string>() ?? string.Empty;
            var item = new JsonObject { ["handle"] = text };
            try
            {
                ObjectId id = db.GetObjectId(false, new Handle(long.Parse(text, NumberStyles.HexNumber, CultureInfo.InvariantCulture)), 0);
                item["found"] = !id.IsNull;
                item["erased"] = id.IsNull || id.IsErased;
            }
            catch (Autodesk.AutoCAD.Runtime.Exception ex)
            {
                // An undone creation may leave no id behind at all: the object is gone.
                item["found"] = false;
                item["erased"] = true;
                item["status"] = ex.ErrorStatus.ToString();
            }
            result.Add(item);
        }
        return new JsonObject { ["objects"] = result, ["dbmod"] = SysVarInt("DBMOD") };
    }

    /// <summary>Opens (and aborts) a transaction on every open drawing that is not active, under a document lock.</summary>
    private static JsonObject Inactive(Document active)
    {
        var rows = new JsonArray();
        foreach (Document d in AcApp.DocumentManager.Cast<Document>().Where(d => !ReferenceEquals(d, active)))
        {
            var row = new JsonObject { ["title"] = System.IO.Path.GetFileName(d.Name) };
            try
            {
                using (d.LockDocument())
                using (Transaction tx = d.Database.TransactionManager.StartTransaction())
                {
                    var layers = (LayerTable)tx.GetObject(d.Database.LayerTableId, OpenMode.ForRead);
                    row["layers"] = layers.Cast<ObjectId>().Count();
                    tx.Abort();
                }
                row["ok"] = true;
            }
            catch (System.Exception ex)
            {
                row["ok"] = false;
                row["error"] = ex.GetType().Name + ": " + ex.Message;
            }
            rows.Add(row);
        }
        return new JsonObject { ["inactive"] = rows };
    }

    private static int? SysVarInt(string name)
    {
        try
        {
            return Convert.ToInt32(AcApp.GetSystemVariable(name), CultureInfo.InvariantCulture);
        }
        catch (Autodesk.AutoCAD.Runtime.Exception)
        {
            return null;
        }
    }
}
