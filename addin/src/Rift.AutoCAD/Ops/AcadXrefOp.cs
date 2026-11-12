// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

using Rift.Core.Control;
using Rift.Core.Json;
using Rift.Core.Protocol;
using Rift.Scripting.AutoCad;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// ADR-044, domain autocad: <c>xref.edit</c> (tool <c>acad_edit_xrefs</c>), the external references of the active drawing:
/// attach or overlay a .dwg (and insert it at a point of model space), detach, reload, unload, or give one a new path and
/// reload it. AutoCAD does these outside any transaction a guard could abort, so this is an operation without a dry run:
/// it needs a working mode, Heimdall asks the user first, and nothing of it is undone by U (it runs in the application
/// context, the drawing locked). An attach inserts its block reference in its own transaction, committed at once.
/// </summary>
[DiscoveredToolHandler]
internal sealed class AcadXrefOp : IToolHandler
{
    public const string Edit = "acadxref.edit";

    private static readonly string[] s_names = { Edit };

    private readonly AcadToolServices _services;

    public AcadXrefOp(AcadToolServices services) => _services = services;

    public string Prefix => "acadxref.";

    public IEnumerable<string> Names => s_names;

    /// <summary>Application context (ADR-044): AutoCAD's own xref operations run outside the command's undo anyway.</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        if (name != Edit)
        {
            throw new OperationException(ErrorCodes.BadRequest, "unknown xref operation " + Sanitizer.Sanitize(name, 64), refused: true);
        }
        if (WorkMode.Of(request) is null)
        {
            throw new OperationException(ErrorCodes.ModeRequired, WorkMode.RequiredMessage, refused: true);
        }
        Document doc = AcApp.DocumentManager.MdiActiveDocument
            ?? throw new OperationException(ErrorCodes.NoDocument, "no drawing is open in AutoCAD", refused: true);
        RunQueryOp.CheckExpectedDocument(request, _services.RunHost().Target);
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        string op = AcadArgs.Xref(inputs);
        Database db = doc.Database;
        using DocumentLock lk = doc.LockDocument();
        JsonObject result = op switch
        {
            "attach" or "overlay" => Attach(db, inputs, op == "overlay"),
            _ => OnNamed(db, op, inputs),
        };
        _services.Log.Write("xref " + op + " by the assistant");
        result["operation"] = op;
        return result;
    }

    private static JsonObject Attach(Database db, JsonObject inputs, bool overlay)
    {
        string path = AcadArgs.DwgPath(AcadArgs.Str(inputs, "path"), "path");
        if (!File.Exists(path))
        {
            throw new OperationException(ErrorCodes.BadRequest, "no such file", refused: true);
        }
        string blockName = AcadArgs.Str(inputs, "name") ?? Path.GetFileNameWithoutExtension(path);
        using (Transaction tx = db.TransactionManager.StartTransaction())
        {
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            if (table.Has(blockName))
            {
                tx.Abort();
                throw new OperationException(ErrorCodes.BadRequest, "a block named " + Sanitizer.Sanitize(blockName, 120) + " exists: pass another name", refused: true);
            }
            tx.Abort();
        }
        Point3d at = Point(inputs["point"]);
        double scale = inputs["scale"] is JsonValue s && s.TryGetValue(out double sv) && sv > 0 ? sv : 1.0;
        ObjectId xref = overlay ? db.OverlayXref(path, blockName) : db.AttachXref(path, blockName);
        string handle;
        using (Transaction tx = db.TransactionManager.StartTransaction())
        {
            var model = (BlockTableRecord)tx.GetObject(SymbolUtilityServices.GetBlockModelSpaceId(db), OpenMode.ForWrite);
            using var reference = new BlockReference(at, xref) { ScaleFactors = new Scale3d(scale) };
            model.AppendEntity(reference);
            tx.AddNewlyCreatedDBObject(reference, true);
            handle = reference.Handle.ToString(System.Globalization.CultureInfo.InvariantCulture);
            tx.Commit();
        }
        return new JsonObject
        {
            ["name"] = Sanitizer.Sanitize(blockName, 260),
            ["path"] = path,
            ["overlay"] = overlay,
            ["inserted"] = handle,
            ["point"] = new JsonArray(at.X, at.Y, at.Z),
        };
    }

    private static JsonObject OnNamed(Database db, string op, JsonObject inputs)
    {
        IReadOnlyList<string> names = AcadArgs.Names(inputs);
        var ids = new ObjectIdCollection();
        var done = new JsonArray();
        using (Transaction tx = db.TransactionManager.StartTransaction())
        {
            var table = (BlockTable)tx.GetObject(db.BlockTableId, OpenMode.ForRead);
            foreach (string n in names)
            {
                if (!table.Has(n))
                {
                    tx.Abort();
                    throw new OperationException(ErrorCodes.BadRequest, "no external reference named " + Sanitizer.Sanitize(n, 120) + " (acad_list_xrefs gives them)", refused: true);
                }
                var btr = (BlockTableRecord)tx.GetObject(table[n], OpenMode.ForRead);
                if (!btr.IsFromExternalReference)
                {
                    tx.Abort();
                    throw new OperationException(ErrorCodes.BadRequest, Sanitizer.Sanitize(n, 120) + " is a block, not an external reference", refused: true);
                }
                ids.Add(btr.ObjectId);
                done.Add(Sanitizer.Sanitize(btr.Name, 260));
            }
            if (op == "repath")
            {
                string path = AcadArgs.DwgPath(AcadArgs.Str(inputs, "path"), "path");
                var btr = (BlockTableRecord)tx.GetObject(ids[0], OpenMode.ForWrite);
                btr.PathName = path;
                tx.Commit();
            }
            else
            {
                tx.Abort();
            }
        }
        switch (op)
        {
            case "detach":
                foreach (ObjectId id in ids)
                {
                    db.DetachXref(id);
                }
                break;
            case "unload":
                db.UnloadXrefs(ids);
                break;
            default:
                // reload, and repath (the new path takes effect when it is reloaded)
                db.ReloadXrefs(ids);
                break;
        }
        return new JsonObject { ["names"] = done };
    }

    private static Point3d Point(JsonNode? node)
    {
        if (node is null)
        {
            return Point3d.Origin;
        }
        if (node is JsonArray a && a.Count is 2 or 3 && a.All(v => v is JsonValue jv && jv.TryGetValue(out double _)))
        {
            return new Point3d(a[0]!.GetValue<double>(), a[1]!.GetValue<double>(), a.Count == 3 ? a[2]!.GetValue<double>() : 0.0);
        }
        throw new OperationException(ErrorCodes.BadRequest, "point must be [x, y] or [x, y, z] in drawing units", refused: true);
    }
}
