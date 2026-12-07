// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;

using Rift.AutoCAD.Dispatch;
using Rift.Core.Config;
using Rift.Core.Control;
using Rift.Core.Json;
using Rift.Core.Policy;
using Rift.Core.Protocol;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// <c>op: context</c> in AutoCAD (ADR-038): AutoCAD version and product, the active drawing (title, path, class of
/// ADR-009, read-only state, units, current layout), the open drawings, the working mode the client declared and the state
/// of the script engine. Runs on the main thread like every job.
/// </summary>
internal sealed class AcadContextOp : IOperationHandler
{
    private readonly string _addinVersion;
    private readonly Func<RiftConfig> _config;
    private readonly Func<JsonNode?> _engineState;

    public AcadContextOp(string addinVersion, Func<RiftConfig> config, Func<JsonNode?> engineState)
    {
        _addinVersion = addinVersion;
        _config = config;
        _engineState = engineState;
    }

    public string Op => "context";

    public bool NeedsApiThread => true;

    /// <summary>A read: runs in the application context, leaves no undo entry (ADR-039 evidence).</summary>
    public bool MayWrite(RequestEnvelope request) => false;

    /// <summary>Describes the session and changes nothing: admitted without the lease (ADR-004 revision 2026-12-07).</summary>
    public bool ReadsOnly(RequestEnvelope request) => true;

    public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        DocumentCollection docs = AcApp.DocumentManager;
        Document? active = docs.MdiActiveDocument;
        RiftConfig config = _config();
        var documents = new JsonArray();
        foreach (Document d in docs)
        {
            documents.Add(Describe(d, active, config));
        }
        string? mode = WorkMode.Of(request);
        return new JsonObject
        {
            ["host"] = "autocad",
            ["autocad"] = new JsonObject
            {
                ["version"] = AcApp.Version.ToString(),
                ["release"] = SysVar("ACADVER"),
                ["product"] = SysVar("PRODUCT"),
                ["program"] = SysVar("PROGRAM"),
                ["locale"] = SysVar("LOCALE"),
            },
            ["addin"] = new JsonObject { ["version"] = _addinVersion, ["pid"] = Environment.ProcessId },
            ["document"] = active is null ? null : Describe(active, active, config),
            ["documents"] = documents,
            ["mode"] = mode is null
                ? new JsonObject { ["mode"] = null, ["hint"] = WorkMode.RequiredMessage }
                : new JsonObject { ["mode"] = mode, ["label"] = WorkMode.Label(mode) },
            ["policy"] = new JsonObject
            {
                // M8 (ADR-044): run_modify and the acad_* writes change the drawing under the write guard.
                ["read_only"] = false,
                ["milestone"] = "M8",
                ["run_modes"] = new JsonArray("query", "modify"),
                ["dry_run_default"] = true,
                ["script_variables"] = new JsonArray("doc", "db", "ed", "DbS", "Geo", "Acad", "System", "h", "inputs", "report_progress"),
                ["document_class"] = active is null ? null : DocumentClassifier.Name(DocumentClassifier.Classify(PathOf(active), config)),
            },
            ["command_context"] = AcadDispatcher.InCommandContext,
            ["engine"] = _engineState(),
        };
    }

    /// <summary>The drawing's file, or null for a drawing never saved (<c>Drawing1.dwg</c>).</summary>
    public static string? PathOf(Document d)
    {
        try
        {
            return d.IsNamedDrawing && !string.IsNullOrEmpty(d.Name) ? d.Name : null;
        }
        catch (Autodesk.AutoCAD.Runtime.Exception)
        {
            return null;
        }
    }

    private static JsonObject Describe(Document d, Document? active, RiftConfig config)
    {
        string? path = PathOf(d);
        bool isActive = active is not null && ReferenceEquals(d, active);
        var o = new JsonObject
        {
            ["title"] = Sanitizer.Sanitize(Path.GetFileName(d.Name), 260),
            ["path"] = path,
            ["class"] = DocumentClassifier.Name(DocumentClassifier.Classify(path, config)),
            ["is_active"] = isActive,
            ["is_read_only"] = d.IsReadOnly,
            ["units"] = d.Database.Insunits.ToString(),
        };
        if (isActive)
        {
            try
            {
                o["current_layout"] = Sanitizer.Sanitize(LayoutManager.Current.CurrentLayout, 260);
                o["is_modified"] = Convert.ToInt32(AcApp.GetSystemVariable("DBMOD"), System.Globalization.CultureInfo.InvariantCulture) != 0;
            }
            catch (Autodesk.AutoCAD.Runtime.Exception)
            {
            }
        }
        return o;
    }

    private static string? SysVar(string name)
    {
        try
        {
            return Convert.ToString(AcApp.GetSystemVariable(name), System.Globalization.CultureInfo.InvariantCulture);
        }
        catch (Autodesk.AutoCAD.Runtime.Exception)
        {
            return null;
        }
    }
}
