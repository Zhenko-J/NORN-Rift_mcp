// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

using Rift.Core.Json;
using Rift.Core.Protocol;
using Rift.Revit.Dispatch;
using Rift.Scripting.Beyond;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain beyond: <c>fleet.open</c> and <c>fleet.close</c>, the documents a run over several files
/// (<c>for_each_document</c>, served by the server) opens in the background and closes again. Opening changes no model and
/// shows nothing; the document can then be the <c>expected_document</c> of any tool (ADR-041 §6). A file the user already
/// has open is never opened twice and never owned: it is reported <c>already_open</c> and stays as it is. Only a document
/// opened here is ever closed here, never with a save (saving goes through <c>document.save</c>), never while it is shown,
/// and never with unsaved changes unless the caller discards them. A workshared file is opened only detached from its
/// central (worksets preserved), so that nothing is ever saved over the central. Runs on the API thread between jobs.
/// </summary>
[DiscoveredToolHandler]
internal sealed class FleetOp : IToolHandler
{
    public const string Open = "fleet.open";
    public const string Close = "fleet.close";

    private static readonly string[] s_names = { Open, Close };

    private readonly RevitToolServices _services;
    private readonly BackgroundDocuments<Document> _owned = new();

    public FleetOp(RevitToolServices services) => _services = services;

    public string Prefix => "fleet.";

    public IEnumerable<string> Names => s_names;

    /// <summary>Opening and closing change no model (a close never saves).</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        UIApplication uiapp = RevitDispatcher.Current;
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        try
        {
            return name switch
            {
                Open => OpenDocument(uiapp, inputs, progress),
                Close => CloseDocument(uiapp, inputs),
                _ => throw new OperationException(ErrorCodes.BadRequest, "unknown fleet operation " + Sanitizer.Sanitize(name, 64), refused: true),
            };
        }
        catch (OperationException)
        {
            throw;
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or ArgumentException or InvalidOperationException)
        {
            _services.Log.Write(name + " failed: " + ex.GetType().Name + " " + ex.Message);
            throw new OperationException(ErrorCodes.BadRequest, name + " failed: " + Sanitizer.Sanitize(ex.Message, 300), refused: true);
        }
    }

    private JsonNode OpenDocument(UIApplication uiapp, JsonObject inputs, IProgress<(int Percent, string Message)> progress)
    {
        string? path = Str(inputs, "path")?.Trim('"');
        string? refusal = BackgroundDocumentRules.PathRefusal(path);
        if (refusal is not null)
        {
            throw new OperationException(ErrorCodes.BadRequest, refusal, refused: true);
        }
        if (!File.Exists(path))
        {
            throw new OperationException(ErrorCodes.BadRequest, "no such file", refused: true);
        }
        Document? open = uiapp.Application.Documents.Cast<Document>()
            .FirstOrDefault(d => !d.IsLinked && BackgroundDocumentRules.SameFile(RevitRunHost.DocumentPath(d), path));
        if (open is not null)
        {
            JsonObject already = Describe(uiapp, open);
            already["already_open"] = true;
            already["owned"] = _owned.Owns(open);
            return already;
        }
        BasicFileInfo info = BasicFileInfo.Extract(path);
        bool detach = Flag(inputs, "detach");
        if (info.IsWorkshared && !detach)
        {
            throw new OperationException(ErrorCodes.BadRequest,
                "the file is workshared: pass detach true to open it detached from its central (worksets kept; it can then only be saved under another name)",
                refused: true);
        }
        progress.Report((10, "opening " + Path.GetFileName(path)));
        Document doc = info.IsWorkshared
            ? uiapp.Application.OpenDocumentFile(ModelPathUtils.ConvertUserVisiblePathToModelPath(path),
                new OpenOptions { DetachFromCentralOption = DetachFromCentralOption.DetachAndPreserveWorksets })
            : uiapp.Application.OpenDocumentFile(path);
        string handle = _owned.Own(doc, path!);
        _services.Log.Write("document opened in the background for a run over several files");
        JsonObject described = Describe(uiapp, doc);
        described["already_open"] = false;
        described["owned"] = true;
        described["handle"] = handle;
        described["source"] = path;
        described["saved_in_version"] = Sanitizer.Sanitize(info.Format ?? string.Empty, 20);
        described["revit_version"] = uiapp.Application.VersionNumber;
        described["upgraded"] = !string.IsNullOrEmpty(info.Format) && !string.Equals(info.Format, uiapp.Application.VersionNumber, StringComparison.Ordinal);
        described["detached"] = info.IsWorkshared;
        return described;
    }

    private JsonNode CloseDocument(UIApplication uiapp, JsonObject inputs)
    {
        string handle = Str(inputs, "handle") ?? throw new OperationException(ErrorCodes.BadRequest, "handle is required (the one fleet.open returned)", refused: true);
        (Document Document, string Path)? entry = _owned.Find(handle);
        if (entry is null)
        {
            throw new OperationException(ErrorCodes.BadRequest, "no document opened by RIFT in the background under this handle: RIFT closes only the documents it opened", refused: true);
        }
        Document doc = entry.Value.Document;
        if (!doc.IsValidObject)
        {
            _owned.Release(handle);
            return new JsonObject { ["closed"] = false, ["reason"] = "the document was already closed", ["source"] = entry.Value.Path };
        }
        bool active = uiapp.ActiveUIDocument?.Document is { } shownDoc && shownDoc.Equals(doc);
        bool discard = Flag(inputs, "discard_changes");
        string? refusal = BackgroundDocumentRules.CloseRefusal(active, Shown(doc), doc.IsModified, discard);
        if (refusal is not null)
        {
            throw new OperationException(ErrorCodes.BadRequest, refusal, refused: true);
        }
        JsonObject described = Describe(uiapp, doc);
        bool modified = doc.IsModified;
        bool closed = doc.Close(false);
        if (closed)
        {
            _owned.Release(handle);
        }
        _services.Log.Write("document opened in the background closed without saving (discarded changes: " + (modified && discard) + ")");
        described["closed"] = closed;
        described["discarded_changes"] = modified && discard;
        described["source"] = entry.Value.Path;
        return described;
    }

    /// <summary>Whether a window shows the document (the user opened one on it).</summary>
    private static bool Shown(Document doc)
    {
        try
        {
            return new UIDocument(doc).GetOpenUIViews().Count > 0;
        }
        catch (Autodesk.Revit.Exceptions.ApplicationException)
        {
            return false;
        }
    }

    private static JsonObject Describe(UIApplication uiapp, Document doc) => new()
    {
        ["title"] = Sanitizer.Sanitize(doc.Title, 260),
        ["path"] = RevitRunHost.DocumentPath(doc),
        ["is_family"] = doc.IsFamilyDocument,
        ["is_workshared"] = doc.IsWorkshared,
        ["shown"] = (uiapp.ActiveUIDocument?.Document is { } a && a.Equals(doc)) || Shown(doc),
    };

    private static bool Flag(JsonObject inputs, string key) => inputs[key] is JsonValue v && v.TryGetValue(out bool b) && b;

    private static string? Str(JsonObject o, string key) =>
        o[key] is JsonValue v && v.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s) ? s : null;
}
