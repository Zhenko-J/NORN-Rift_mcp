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
using Rift.Scripting.Documents;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain <c>settings_schedules_worksharing_documents</c>, <c>op: tool</c> names <c>docfile.new|saveas|open|info</c>:
/// document files outside the script guards. <c>new</c> creates a project or project template from a template file (or
/// with no template) and saves it where the user said; <c>saveas</c> saves an open document under a new path with
/// options (compact, backups, as the central model); <c>open</c> opens with options <c>open_document</c> does not take
/// (detach from central, audit, which worksets); <c>info</c> reads a file's header (version, worksharing, central
/// path, size) without opening it. Paths follow <see cref="DocumentFiles"/>. <c>new</c> and <c>saveas</c> need a working
/// mode and are refused while another agent add-in is loaded; Heimdall asks the user before <c>saveas</c>.
/// </summary>
[DiscoveredToolHandler]
internal sealed class DocumentFileOp : IToolHandler
{
    public const string New = "docfile.new";
    public const string SaveAs = "docfile.saveas";
    public const string Open = "docfile.open";
    public const string Info = "docfile.info";

    private static readonly string[] s_names = { New, SaveAs, Open, Info };
    private static readonly string[] s_models = { ".rvt", ".rte", ".rfa" };
    private static readonly string[] s_templates = { ".rte" };
    private static readonly string[] s_projects = { ".rvt", ".rte" };

    private readonly RevitToolServices _services;

    public DocumentFileOp(RevitToolServices services) => _services = services;

    public string Prefix => "docfile.";

    public IEnumerable<string> Names => s_names;

    /// <summary>Reading a file's header and opening a file change no document.</summary>
    public bool MayWrite(string name, RequestEnvelope request) => name is New or SaveAs;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        UIApplication uiapp = RevitDispatcher.Current;
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        if (name is New or SaveAs)
        {
            SettingsDocumentGuards.RequireMode(request);
            SettingsDocumentGuards.RefuseWithOtherAgents(_services.Config(), name);
        }
        progress.Report((10, name));
        try
        {
            return name switch
            {
                New => NewDocument(uiapp, inputs),
                SaveAs => SaveDocumentAs(SettingsDocumentGuards.Target(uiapp, request), inputs),
                Open => OpenDocument(uiapp, inputs),
                Info => FileInfo(inputs),
                _ => throw new OperationException(ErrorCodes.BadRequest, "unknown document file operation " + name, refused: true),
            };
        }
        catch (OperationException)
        {
            throw;
        }
        catch (Exception ex) when (SettingsDocumentGuards.IsRevitRefusal(ex) || ex is IOException or UnauthorizedAccessException)
        {
            _services.Log.Write(name + " failed: " + ex.GetType().Name + " " + ex.Message);
            throw new OperationException(ErrorCodes.BadRequest, name + " failed: " + Sanitizer.Sanitize(ex.Message, 300), refused: true);
        }
    }

    private JsonNode NewDocument(UIApplication uiapp, JsonObject inputs)
    {
        string? templateRef = DocumentFiles.Text(inputs, "template");
        string? template = templateRef is null ? null
            : DocumentFiles.Check(templateRef, s_templates, "template", mustExist: true, overwrite: false, _services.ForbiddenRoots);
        string saveTo = DocumentFiles.Check(DocumentFiles.Text(inputs, "save_to"), s_projects, "save_to", mustExist: false,
            overwrite: false, _services.ForbiddenRoots);
        string units = DocumentFiles.Choice(inputs, "units", "metric", "metric", "imperial");
        bool activate = DocumentFiles.Flag(inputs, "activate", true);
        if (template is not null && inputs["units"] is not null)
        {
            throw new OperationException(ErrorCodes.BadRequest, "units applies without a template only (a template brings its own units)", refused: true);
        }
        bool asTemplate = string.Equals(Path.GetExtension(saveTo), ".rte", StringComparison.OrdinalIgnoreCase);
        Document doc = template is null
            ? uiapp.Application.NewProjectDocument(units == "imperial" ? UnitSystem.Imperial : UnitSystem.Metric)
            : asTemplate ? uiapp.Application.NewProjectTemplateDocument(template) : uiapp.Application.NewProjectDocument(template);
        try
        {
            doc.SaveAs(saveTo, new SaveAsOptions { OverwriteExistingFile = false });
        }
        finally
        {
            // The document was born here: it is closed (saved or not) so that the user's session holds nothing hidden.
            doc.Close(false);
        }
        _services.Log.Write("new " + (asTemplate ? "template" : "project") + " created by the assistant");
        var described = new JsonObject
        {
            ["done"] = "created",
            ["path"] = saveTo,
            ["kind"] = asTemplate ? "project template" : "project",
            ["template"] = template,
            ["units"] = template is null ? units : null,
        };
        if (activate)
        {
            UIDocument opened = uiapp.OpenAndActivateDocument(saveTo);
            described["active"] = Sanitizer.Sanitize(opened.Document.Title, 260);
        }
        return described;
    }

    private JsonNode SaveDocumentAs(Document doc, JsonObject inputs)
    {
        string[] allowed = doc.IsFamilyDocument ? new[] { ".rfa" } : new[] { ".rvt", ".rte" };
        bool overwrite = DocumentFiles.Flag(inputs, "overwrite", false);
        string path = DocumentFiles.Check(DocumentFiles.Text(inputs, "path"), allowed, "path", mustExist: false, overwrite, _services.ForbiddenRoots);
        string? own = RevitRunHost.DocumentPath(doc);
        if (!string.IsNullOrEmpty(own) && string.Equals(Path.GetFullPath(own), path, StringComparison.OrdinalIgnoreCase))
        {
            throw new OperationException(ErrorCodes.BadRequest, "path is the document's own file: use save_document", refused: true);
        }
        bool asCentral = DocumentFiles.Flag(inputs, "as_central", false);
        if (asCentral && !doc.IsWorkshared)
        {
            throw new OperationException(ErrorCodes.BadRequest, "as_central needs a workshared document (enable_worksharing)", refused: true);
        }
        var options = new SaveAsOptions
        {
            OverwriteExistingFile = overwrite,
            Compact = DocumentFiles.Flag(inputs, "compact", false),
            MaximumBackups = DocumentFiles.Number(inputs, "max_backups", 3, 1, 999),
        };
        if (doc.IsWorkshared)
        {
            options.SetWorksharingOptions(new WorksharingSaveAsOptions { SaveAsCentral = asCentral });
        }
        bool existed = File.Exists(path);
        doc.SaveAs(path, options);
        _services.Log.Write("document saved as by the assistant (overwrite=" + existed + ", central=" + asCentral + ")");
        JsonObject described = SettingsDocumentGuards.Describe(doc, asCentral ? "saved as the central model" : "saved as");
        described["previous_path"] = own;
        described["replaced_a_file"] = existed;
        described["compact"] = options.Compact;
        described["max_backups"] = options.MaximumBackups;
        return described;
    }

    private JsonNode OpenDocument(UIApplication uiapp, JsonObject inputs)
    {
        string path = DocumentFiles.Check(DocumentFiles.Text(inputs, "path"), s_models, "path", mustExist: true, overwrite: false, _services.ForbiddenRoots);
        string detach = DocumentFiles.Choice(inputs, "detach", "none", "none", "preserve_worksets", "discard_worksets");
        string worksets = DocumentFiles.Choice(inputs, "worksets", "last_viewed", "all", "none", "last_viewed", "these");
        IReadOnlyList<string> these = DocumentFiles.Texts(inputs, "open_worksets");
        if ((worksets == "these") != (these.Count > 0))
        {
            throw new OperationException(ErrorCodes.BadRequest, "open_worksets lists the worksets to open, with worksets 'these' (and only then)", refused: true);
        }
        bool audit = DocumentFiles.Flag(inputs, "audit", false);
        Document? alreadyOpen = uiapp.Application.Documents.Cast<Document>()
            .FirstOrDefault(d => !d.IsLinked && !string.IsNullOrEmpty(d.PathName) && SamePath(d.PathName, path));
        if (alreadyOpen is not null)
        {
            // Revit only shows a file it already has open: detach, audit and the workset choice would not happen.
            if (detach != "none" || audit || worksets != "last_viewed")
            {
                throw new OperationException(ErrorCodes.BadRequest, "'" + Sanitizer.Sanitize(alreadyOpen.Title, 120) + "' is already open in this Revit "
                    + "session, so detach, audit and worksets cannot apply (Revit would only show it): ask the user to close it first, "
                    + "or open_document to show it as it is", refused: true);
            }
        }
        ModelPath model = ModelPathUtils.ConvertUserVisiblePathToModelPath(path);
        var options = new OpenOptions
        {
            Audit = audit,
            DetachFromCentralOption = detach switch
            {
                "preserve_worksets" => DetachFromCentralOption.DetachAndPreserveWorksets,
                "discard_worksets" => DetachFromCentralOption.DetachAndDiscardWorksets,
                _ => DetachFromCentralOption.DoNotDetach,
            },
        };
        BasicFileInfo header = BasicFileInfo.Extract(path);
        var opened = new List<string>();
        if (header.IsWorkshared && detach != "discard_worksets")
        {
            var config = new WorksetConfiguration(worksets switch
            {
                "all" => WorksetConfigurationOption.OpenAllWorksets,
                "none" or "these" => WorksetConfigurationOption.CloseAllWorksets,
                _ => WorksetConfigurationOption.OpenLastViewed,
            });
            if (worksets == "these")
            {
                IList<WorksetPreview> previews = WorksharingUtils.GetUserWorksetInfo(model);
                var ids = new List<WorksetId>();
                foreach (string w in these)
                {
                    WorksetPreview? found = previews.FirstOrDefault(p => string.Equals(p.Name, w, StringComparison.Ordinal))
                        ?? previews.FirstOrDefault(p => string.Equals(p.Name, w, StringComparison.OrdinalIgnoreCase));
                    if (found is null)
                    {
                        throw new OperationException(ErrorCodes.BadRequest, "the file has no user workset '" + Sanitizer.Sanitize(w, 120) + "' (get_file_info lists them)", refused: true);
                    }
                    ids.Add(found.Id);
                    opened.Add(found.Name);
                }
                config.Open(ids);
            }
            options.SetOpenWorksetsConfiguration(config);
        }
        else if (worksets != "last_viewed")
        {
            throw new OperationException(ErrorCodes.BadRequest, "worksets applies to a workshared file opened without discarding its worksets", refused: true);
        }
        bool background = DocumentFiles.Flag(inputs, "background", false);
        Document doc = background
            ? uiapp.Application.OpenDocumentFile(model, options)
            : uiapp.OpenAndActivateDocument(model, options, false).Document;
        _services.Log.Write("document opened with options by the assistant (detach=" + detach + ", audit=" + options.Audit + ")");
        JsonObject described = SettingsDocumentGuards.Describe(doc, alreadyOpen is not null ? "already open: shown as it is"
            : background ? "opened in the background" : "opened");
        described["already_open"] = alreadyOpen is not null;
        described["detached"] = doc.IsDetached;
        described["audited"] = alreadyOpen is null && options.Audit;
        described["worksets"] = worksets;
        if (opened.Count > 0)
        {
            described["opened_worksets"] = new JsonArray(opened.Select(n => (JsonNode?)Sanitizer.Sanitize(n, 120)).ToArray());
        }
        return described;
    }

    /// <summary>Whether two file paths name the same file (full paths compared, case ignored as Windows does).</summary>
    private static bool SamePath(string a, string b)
    {
        try
        {
            return string.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception ex) when (ex is ArgumentException or NotSupportedException or PathTooLongException)
        {
            return string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
        }
    }

    private static JsonNode FileInfo(JsonObject inputs)
    {
        string path = DocumentFiles.Check(DocumentFiles.Text(inputs, "path"), s_models, "path", mustExist: true, overwrite: false, Array.Empty<string>());
        BasicFileInfo header = BasicFileInfo.Extract(path);
        var file = new System.IO.FileInfo(path);
        var info = new JsonObject
        {
            ["path"] = path,
            ["bytes"] = file.Length,
            ["modified_utc"] = file.LastWriteTimeUtc.ToString("o", System.Globalization.CultureInfo.InvariantCulture),
            ["saved_in"] = Sanitizer.Sanitize(header.Format, 60),
            ["saved_in_current_version"] = header.IsSavedInCurrentVersion,
            ["saved_in_later_version"] = header.IsSavedInLaterVersion,
            ["is_workshared"] = header.IsWorkshared,
            ["is_central"] = header.IsCentral,
            ["is_local"] = header.IsLocal,
            ["central_path"] = string.IsNullOrEmpty(header.CentralPath) ? null : Sanitizer.Sanitize(header.CentralPath, 400),
            ["all_local_changes_saved_to_central"] = header.IsWorkshared ? header.AllLocalChangesSavedToCentral : null,
            ["last_saved_by"] = Sanitizer.Sanitize(header.Username ?? string.Empty, 120),
            ["language"] = header.LanguageWhenSaved.ToString(),
            ["opened"] = false,
        };
        if (header.IsWorkshared && DocumentFiles.Flag(inputs, "worksets", true))
        {
            IList<WorksetPreview> previews = WorksharingUtils.GetUserWorksetInfo(ModelPathUtils.ConvertUserVisiblePathToModelPath(path));
            info["worksets"] = new JsonArray(previews.Take(500).Select(p => (JsonNode?)new JsonObject
            {
                ["id"] = p.Id.IntegerValue,
                ["name"] = Sanitizer.Sanitize(p.Name, 120),
                ["owner"] = string.IsNullOrEmpty(p.Owner) ? null : Sanitizer.Sanitize(p.Owner, 120),
                ["is_default"] = p.IsDefaultWorkset,
            }).ToArray());
        }
        return info;
    }
}
