// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

using Rift.Core.Config;
using Rift.Core.Control;
using Rift.Core.Json;
using Rift.Core.Logging;
using Rift.Core.Policy;
using Rift.Core.Protocol;
using Rift.Revit.Dispatch;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-042 §4, <c>op: tool</c> names <c>link.create|reload|unload</c>: Revit links, outside the script guards. Revit reads the
/// linked file (a path the user gave, checked by the server and again here), and loading or unloading a link is not undone
/// by Revit's undo: so these are operations without dry run, in the document named by <c>expected_document</c> (the one
/// shown), refused while another agent add-in is loaded (ADR-019), and Heimdall asks the user before reloading or unloading.
/// Creating the link type and its instance runs in one transaction named <c>Agent: link_model</c> (one undo entry);
/// reloading and unloading run outside any transaction, as Revit requires.
/// </summary>
internal sealed class LinkOp : IToolHandler
{
    public const string Create = "link.create";
    public const string Reload = "link.reload";
    public const string Unload = "link.unload";

    private static readonly string[] s_names = { Create, Reload, Unload };

    private readonly FileLog _log;
    private readonly Func<RiftConfig> _config;

    public LinkOp(FileLog log, Func<RiftConfig> config)
    {
        _log = log;
        _config = config;
    }

    public string Prefix => "link.";

    public IEnumerable<string> Names => s_names;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        if (WorkMode.Of(request) is null)
        {
            throw new OperationException(ErrorCodes.ModeRequired, WorkMode.RequiredMessage, refused: true);
        }
        RiftConfig config = _config();
        string? refusal = Coexistence.Refusal(Coexistence.Detect(RevitRunHost.LoadedAssemblyNames(), config.AgentPatterns),
            config.CoexistWithOtherAgents, name);
        if (refusal is not null)
        {
            throw new OperationException(ErrorCodes.AgentConflict, refusal, refused: true);
        }
        UIApplication uiapp = RevitDispatcher.Current;
        Document doc = uiapp.ActiveUIDocument?.Document ?? throw new OperationException(ErrorCodes.NoDocument, "no active document", refused: true);
        RunQueryOp.CheckExpectedDocument(request, new RunTarget(new object(), new object(), null, doc, doc.Title, RevitRunHost.DocumentPath(doc), null));
        if (doc.IsFamilyDocument)
        {
            throw new OperationException(ErrorCodes.BadRequest, "a family document has no Revit links", refused: true);
        }
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        progress.Report((10, name));
        try
        {
            return name switch
            {
                Create => CreateLink(doc, inputs),
                Reload => ReloadLink(doc, inputs),
                Unload => UnloadLink(doc, inputs),
                _ => throw new OperationException(ErrorCodes.BadRequest, "unknown link operation " + name, refused: true),
            };
        }
        catch (OperationException)
        {
            throw;
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or ArgumentException or InvalidOperationException)
        {
            _log.Write(name + " failed: " + ex.GetType().Name + " " + ex.Message);
            throw new OperationException(ErrorCodes.BadRequest, name + " failed: " + Sanitizer.Sanitize(ex.Message, 300), refused: true);
        }
    }

    private JsonNode CreateLink(Document doc, JsonObject inputs)
    {
        string path = RvtPath(Str(inputs, "path") ?? throw new OperationException(ErrorCodes.BadRequest, "path is required", refused: true));
        string own = RevitRunHost.DocumentPath(doc) ?? string.Empty;
        if (string.Equals(Path.GetFullPath(path), own.Length > 0 ? Path.GetFullPath(own) : string.Empty, StringComparison.OrdinalIgnoreCase))
        {
            throw new OperationException(ErrorCodes.BadRequest, "a model cannot link itself", refused: true);
        }
        ImportPlacement placement = Str(inputs, "placement") switch
        {
            null or "origin" => ImportPlacement.Origin,
            "shared" => ImportPlacement.Shared,
            "center" => ImportPlacement.Centered,
            "base_point" => ImportPlacement.Site,
            string other => throw new OperationException(ErrorCodes.BadRequest, "placement must be origin, shared, center or base_point, not " + Sanitizer.Sanitize(other, 40), refused: true),
        };
        bool relative = Str(inputs, "path_type") is null or "relative";
        AttachmentType attachment = Str(inputs, "reference_type") == "attachment" ? AttachmentType.Attachment : AttachmentType.Overlay;
        ModelPath model = ModelPathUtils.ConvertUserVisiblePathToModelPath(path);
        using var t = new Transaction(doc, "Agent: link_model");
        t.Start();
        try
        {
            LinkLoadResult loaded = RevitLinkType.Create(doc, model, new RevitLinkOptions(relative));
            if (doc.GetElement(loaded.ElementId) is not RevitLinkType type)
            {
                throw new OperationException(ErrorCodes.BadRequest, "Revit did not create the link: " + loaded.LoadResult, refused: true);
            }
            type.AttachmentType = attachment;
            RevitLinkInstance instance = RevitLinkInstance.Create(doc, type.Id, placement);
            if (t.Commit() != TransactionStatus.Committed)
            {
                throw new OperationException(ErrorCodes.BadRequest, "Revit did not keep the link (the transaction was rolled back)", refused: true);
            }
            _log.Write("model linked by the assistant");
            return new JsonObject
            {
                ["link_type"] = type.Id.Value,
                ["link_instance"] = instance.Id.Value,
                ["name"] = Sanitizer.Sanitize(type.Name, 260),
                ["load_result"] = loaded.LoadResult.ToString(),
                ["placement"] = placement.ToString(),
                ["reference_type"] = attachment.ToString(),
                ["path_type"] = relative ? "relative" : "absolute",
                ["undo"] = "one entry 'Agent: link_model'; unload_link or Revit's undo removes it",
            };
        }
        finally
        {
            if (t.HasStarted() && !t.HasEnded())
            {
                t.RollBack();
            }
        }
    }

    private JsonNode ReloadLink(Document doc, JsonObject inputs)
    {
        RevitLinkType type = LinkType(doc, inputs);
        string before = State(type);
        string? from = Str(inputs, "from_path");
        LinkLoadResult result = from is null
            ? type.Reload()
            : type.LoadFrom(ModelPathUtils.ConvertUserVisiblePathToModelPath(RvtPath(from)), new WorksetConfiguration());
        _log.Write("link reloaded by the assistant");
        return Described(type, before, result.LoadResult.ToString());
    }

    private JsonNode UnloadLink(Document doc, JsonObject inputs)
    {
        RevitLinkType type = LinkType(doc, inputs);
        string before = State(type);
        if (!RevitLinkType.IsLoaded(doc, type.Id))
        {
            return Described(type, before, "already unloaded");
        }
        type.Unload(null);
        _log.Write("link unloaded by the assistant");
        return Described(type, before, "unloaded");
    }

    private static JsonObject Described(RevitLinkType type, string before, string outcome) => new()
    {
        ["link_type"] = type.Id.Value,
        ["name"] = Sanitizer.Sanitize(type.Name, 260),
        ["state_before"] = before,
        ["state_after"] = State(type),
        ["outcome"] = outcome,
        ["undo"] = "Revit's undo does not restore a link's load state: reload_link or unload_link again",
    };

    private static string State(RevitLinkType type) =>
        RevitLinkType.IsLoaded(type.Document, type.Id) ? "loaded" : "unloaded";

    /// <summary>A link type by id or name, or the type of a link instance given by id or name.</summary>
    private static RevitLinkType LinkType(Document doc, JsonObject inputs)
    {
        JsonNode? reference = inputs["link"] ?? throw new OperationException(ErrorCodes.BadRequest, "link is required", refused: true);
        string text = reference.ToString();
        if (long.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out long id))
        {
            Element? el = doc.GetElement(new ElementId(id));
            if (el is RevitLinkType t)
            {
                return t;
            }
            if (el is RevitLinkInstance i && doc.GetElement(i.GetTypeId()) is RevitLinkType ti)
            {
                return ti;
            }
            throw new OperationException(ErrorCodes.BadRequest, "no Revit link with id " + id.ToString(CultureInfo.InvariantCulture), refused: true);
        }
        RevitLinkType[] types = new FilteredElementCollector(doc).OfClass(typeof(RevitLinkType)).Cast<RevitLinkType>().ToArray();
        RevitLinkType[] named = types.Where(t => string.Equals(t.Name, text, StringComparison.Ordinal)
            || string.Equals(Path.GetFileNameWithoutExtension(t.Name), text, StringComparison.Ordinal)).ToArray();
        if (named.Length == 0)
        {
            named = new FilteredElementCollector(doc).OfClass(typeof(RevitLinkInstance)).Cast<RevitLinkInstance>()
                .Where(i => string.Equals(i.Name, text, StringComparison.Ordinal))
                .Select(i => doc.GetElement(i.GetTypeId())).OfType<RevitLinkType>().Distinct().ToArray();
        }
        return named.Length switch
        {
            1 => named[0],
            0 => throw new OperationException(ErrorCodes.BadRequest, "Revit link '" + Sanitizer.Sanitize(text, 120) + "' not found (list_links)", refused: true),
            _ => throw new OperationException(ErrorCodes.BadRequest, "Revit link '" + Sanitizer.Sanitize(text, 120) + "' is ambiguous; pass its id", refused: true),
        };
    }

    /// <summary>The server checked the path (ADR-042 §4); the add-in checks it again: absolute, .rvt, present.</summary>
    private static string RvtPath(string path)
    {
        if (!Path.IsPathFullyQualified(path) || path.StartsWith(@"\\?\", StringComparison.Ordinal) || path.StartsWith(@"\\.\", StringComparison.Ordinal)
            || !string.Equals(Path.GetExtension(path), ".rvt", StringComparison.OrdinalIgnoreCase))
        {
            throw new OperationException(ErrorCodes.BadRequest, "the link path must be the absolute path of a .rvt file", refused: true);
        }
        if (!File.Exists(path))
        {
            throw new OperationException(ErrorCodes.BadRequest, "no such file", refused: true);
        }
        return path;
    }

    private static string? Str(JsonObject o, string key) =>
        o[key] is JsonValue v && v.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s) ? s : null;
}
