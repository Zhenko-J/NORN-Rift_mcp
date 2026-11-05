// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;

using Rift.Core.Protocol;

namespace Rift.Scripting.Runs;

/// <summary>An open, non-linked document as the resolver sees it (<see cref="Key"/> is the Revit document).</summary>
public sealed record OpenDocumentInfo(object Key, string Title, string? Path, bool IsFamily, bool IsActive);

/// <summary>
/// ADR-041 §6: which open document a run works in. Nothing expected: the document shown in Revit. A title or a path:
/// that document, shown or not (a run on a document that is not shown has no <c>uidoc</c>). Unknown or ambiguous:
/// refused before anything runs.
/// </summary>
public static class TargetResolver
{
    public static OpenDocumentInfo? Pick(IReadOnlyList<OpenDocumentInfo> open, string? title, string? path)
    {
        ArgumentNullException.ThrowIfNull(open);
        bool wantsTitle = !string.IsNullOrWhiteSpace(title);
        bool wantsPath = !string.IsNullOrWhiteSpace(path);
        if (!wantsTitle && !wantsPath)
        {
            return open.FirstOrDefault(d => d.IsActive);
        }
        OpenDocumentInfo[] matches = open.Where(d =>
            (!wantsTitle || string.Equals(d.Title, title, StringComparison.Ordinal))
            && (!wantsPath || string.Equals(d.Path, path, StringComparison.OrdinalIgnoreCase))).ToArray();
        if (matches.Length == 1)
        {
            return matches[0];
        }
        if (matches.Length == 0)
        {
            throw new OperationException(ErrorCodes.DocumentMismatch,
                "no open document is the expected one (" + Describe(title, path) + "); open documents: " + string.Join(", ", open.Select(d => d.Title)), refused: true);
        }
        throw new OperationException(ErrorCodes.BadRequest, "several open documents match " + Describe(title, path) + ": pass the path", refused: true);
    }

    private static string Describe(string? title, string? path) =>
        string.Join(", ", new[] { title is null ? null : "title " + title, path is null ? null : "path " + path }.Where(s => s is not null));
}
