// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;

using Rift.Core.Control;
using Rift.Core.Json;
using Rift.Core.Protocol;
using Rift.Scripting.AutoCad;
using Rift.Scripting.Runs;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// ADR-043/044, domain autocad: the drawing life cycle, <c>op: tool</c> names <c>acaddoc.open|save|close</c> — names of
/// their own, so that a call routed to Revit by mistake is refused there instead of saving or closing a Revit model; the
/// fragment declares saving <c>kept</c> (saved at once) and closing <c>agreement</c> (Heimdall asks the user). Opening
/// changes no drawing and needs no mode; saving and
/// closing need one (<c>MODE_REQUIRED</c>). The drawing saved or closed is the one <c>expected_document</c> names (title or
/// path of an open drawing), the active one included. Runs between jobs in AutoCAD's application context (these handlers
/// never "may write" for the dispatcher): closing a drawing from a command is not possible, and none of this is undone by U.
/// </summary>
[DiscoveredToolHandler]
internal sealed class AcadDocumentOp : IToolHandler
{
    public const string Open = "acaddoc.open";
    public const string Save = "acaddoc.save";
    public const string Close = "acaddoc.close";

    private static readonly string[] s_names = { Open, Save, Close };

    private readonly AcadToolServices _services;

    public AcadDocumentOp(AcadToolServices services) => _services = services;

    public string Prefix => "acaddoc.";

    public IEnumerable<string> Names => s_names;

    /// <summary>Application context (ADR-044): no undo entry, and AutoCAD lets a drawing be closed only from there.</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        if (name != Open && WorkMode.Of(request) is null)
        {
            throw new OperationException(ErrorCodes.ModeRequired, WorkMode.RequiredMessage, refused: true);
        }
        return name switch
        {
            Open => OpenDrawing(inputs),
            Save => SaveDrawing(Named(request), inputs),
            Close => CloseDrawing(Named(request), inputs),
            _ => throw new OperationException(ErrorCodes.BadRequest, "unknown document operation " + Sanitizer.Sanitize(name, 64), refused: true),
        };
    }

    private JsonNode OpenDrawing(JsonObject inputs)
    {
        string path = AcadArgs.DrawingToOpen(AcadArgs.Str(inputs, "path"));
        if (!File.Exists(path))
        {
            throw new OperationException(ErrorCodes.BadRequest, "no such file", refused: true);
        }
        DocumentCollection docs = AcApp.DocumentManager;
        Document? already = docs.Cast<Document>().FirstOrDefault(d => string.Equals(AcadContextOp.PathOf(d), path, StringComparison.OrdinalIgnoreCase));
        if (already is not null)
        {
            return Describe(already, "already open");
        }
        bool readOnly = AcadArgs.Flag(inputs, "read_only");
        Document opened = docs.Open(path, readOnly);
        _services.Log.Write("drawing opened by the assistant (read_only=" + readOnly + ")");
        return Describe(opened, readOnly ? "opened read-only" : "opened");
    }

    private JsonNode SaveDrawing(Document doc, JsonObject inputs)
    {
        string? saveAs = AcadArgs.Str(inputs, "save_as");
        bool overwrite = AcadArgs.Flag(inputs, "overwrite");
        string? current = AcadContextOp.PathOf(doc);
        string target;
        if (saveAs is not null)
        {
            target = AcadArgs.DwgPath(saveAs, "save_as");
            if (File.Exists(target) && !overwrite && !string.Equals(target, current, StringComparison.OrdinalIgnoreCase))
            {
                throw new OperationException(ErrorCodes.FileExists, "a file exists at save_as: pass overwrite true to replace it", refused: true);
            }
        }
        else
        {
            if (string.IsNullOrEmpty(current) || !doc.IsNamedDrawing)
            {
                throw new OperationException(ErrorCodes.BadRequest, "the drawing was never saved: pass save_as with the .dwg path to save it under", refused: true);
            }
            if (!string.Equals(Path.GetExtension(current), ".dwg", StringComparison.OrdinalIgnoreCase))
            {
                throw new OperationException(ErrorCodes.BadRequest, "the drawing is not a .dwg file: pass save_as with a .dwg path", refused: true);
            }
            target = current;
        }
        if (doc.IsReadOnly && string.Equals(target, current, StringComparison.OrdinalIgnoreCase))
        {
            throw new OperationException(ErrorCodes.BadRequest, "the drawing is open read-only: pass save_as with another path", refused: true);
        }
        using (doc.LockDocument())
        {
            Database db = doc.Database;
            db.SaveAs(target, true, DwgVersion.Current, db.SecurityParameters);
        }
        _services.Log.Write("drawing saved by the assistant (save_as=" + (saveAs is not null) + ", overwrite=" + overwrite + ")");
        return Describe(doc, saveAs is null ? "saved" : "saved as", target);
    }

    private JsonNode CloseDrawing(Document doc, JsonObject inputs)
    {
        bool save = AcadArgs.Flag(inputs, "save");
        string? path = AcadContextOp.PathOf(doc);
        if (save && (string.IsNullOrEmpty(path) || !doc.IsNamedDrawing || doc.IsReadOnly
            || !string.Equals(Path.GetExtension(path), ".dwg", StringComparison.OrdinalIgnoreCase)))
        {
            throw new OperationException(ErrorCodes.BadRequest, "this drawing cannot be saved in place (never saved, read-only or not a .dwg): save it with acad_save_drawing save_as first, or close without saving", refused: true);
        }
        JsonObject described = Describe(doc, save ? "saved and closed" : "closed without saving");
        if (save)
        {
            doc.CloseAndSave(path!);
        }
        else
        {
            doc.CloseAndDiscard();
        }
        _services.Log.Write("drawing closed by the assistant (save=" + save + ")");
        return described;
    }

    /// <summary>The open drawing <c>expected_document</c> names (title or path); refused when none or several match.</summary>
    private static Document Named(RequestEnvelope request)
    {
        string? path = request.ExpectedDocument?["path"] is JsonValue p && p.TryGetValue(out string? ps) && !string.IsNullOrWhiteSpace(ps) ? ps : null;
        string? title = request.ExpectedDocument?["title"] is JsonValue t && t.TryGetValue(out string? ts) && !string.IsNullOrWhiteSpace(ts) ? ts : null;
        if (path is not null && !Path.IsPathFullyQualified(path) && title is null)
        {
            // The server sends a name ending with .dwg as a path; an AutoCAD drawing's title is its file name.
            (path, title) = (null, path);
        }
        if (path is null && title is null)
        {
            throw new OperationException(ErrorCodes.ExpectedDocumentRequired, "name the drawing in expected_document (its title or path, get_context gives them)", refused: true);
        }
        Document[] matches = AcApp.DocumentManager.Cast<Document>()
            .Where(d => (path is null || string.Equals(AcadContextOp.PathOf(d), path, StringComparison.OrdinalIgnoreCase))
                && (title is null || string.Equals(Path.GetFileName(d.Name), title, StringComparison.Ordinal)))
            .ToArray();
        return matches.Length == 1
            ? matches[0]
            : throw new OperationException(matches.Length == 0 ? ErrorCodes.DocumentMismatch : ErrorCodes.BadRequest,
                matches.Length == 0 ? "no open drawing has that title or path" : "several open drawings match; pass the path", refused: true);
    }

    private static JsonObject Describe(Document doc, string done, string? path = null) => new()
    {
        ["done"] = done,
        ["title"] = Sanitizer.Sanitize(Path.GetFileName(doc.Name), 260),
        ["path"] = path ?? AcadContextOp.PathOf(doc),
        ["read_only"] = doc.IsReadOnly,
        ["active"] = ReferenceEquals(doc, AcApp.DocumentManager.MdiActiveDocument),
    };
}
