// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Linq;
using System.Text.Json.Nodes;

using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

using Rift.Core.Config;
using Rift.Core.Control;
using Rift.Core.Json;
using Rift.Core.Policy;
using Rift.Core.Protocol;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain <c>settings_schedules_worksharing_documents</c>: what the worksharing, document-file and print
/// operations check before acting, as <see cref="DocumentOp"/> and <see cref="LinkOp"/> do: a working mode (ADR-037),
/// no other agent add-in loaded (ADR-019, ADR-042 §6), and the document named by <c>expected_document</c>.
/// </summary>
internal static class SettingsDocumentGuards
{
    public static void RequireMode(RequestEnvelope request)
    {
        if (WorkMode.Of(request) is null)
        {
            throw new OperationException(ErrorCodes.ModeRequired, WorkMode.RequiredMessage, refused: true);
        }
    }

    public static void RefuseWithOtherAgents(RiftConfig config, string name)
    {
        string? refusal = Coexistence.Refusal(Coexistence.Detect(RevitRunHost.LoadedAssemblyNames(), config.AgentPatterns),
            config.CoexistWithOtherAgents, name);
        if (refusal is not null)
        {
            throw new OperationException(ErrorCodes.AgentConflict, refusal, refused: true);
        }
    }

    /// <summary>
    /// The open, non-linked document <c>expected_document</c> names (its path, else its title); the active one when the
    /// request names none. Refused when nothing or several documents match.
    /// </summary>
    public static Document Target(UIApplication uiapp, RequestEnvelope request)
    {
        string? path = null;
        string? title = null;
        if (request.ExpectedDocument is JsonObject expected)
        {
            path = expected["path"] is JsonValue p && p.TryGetValue(out string? ps) && !string.IsNullOrEmpty(ps) ? ps : null;
            title = expected["title"] is JsonValue t && t.TryGetValue(out string? ts) && !string.IsNullOrEmpty(ts) ? ts : null;
        }
        if (path is null && title is null)
        {
            return uiapp.ActiveUIDocument?.Document ?? throw new OperationException(ErrorCodes.NoDocument, "no active document", refused: true);
        }
        Document[] matches = uiapp.Application.Documents.Cast<Document>()
            .Where(d => !d.IsLinked
                && (path is null || string.Equals(RevitRunHost.DocumentPath(d), path, StringComparison.OrdinalIgnoreCase))
                && (title is null || string.Equals(d.Title, title, StringComparison.Ordinal)))
            .ToArray();
        return matches.Length == 1
            ? matches[0]
            : throw new OperationException(ErrorCodes.DocumentMismatch,
                matches.Length == 0 ? "no open document matches expected_document" : "several open documents match expected_document; pass its path",
                refused: true);
    }

    public static JsonObject Describe(Document doc, string done) => new()
    {
        ["done"] = done,
        ["title"] = Sanitizer.Sanitize(doc.Title, 260),
        ["path"] = RevitRunHost.DocumentPath(doc),
        ["is_workshared"] = doc.IsWorkshared,
    };

    /// <summary>A Revit refusal (an API exception) becomes a readable <c>BAD_REQUEST</c>; anything else goes up.</summary>
    public static bool IsRevitRefusal(Exception ex) =>
        ex is Autodesk.Revit.Exceptions.ApplicationException or ArgumentException or InvalidOperationException;
}
