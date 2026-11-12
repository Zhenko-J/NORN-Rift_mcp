// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;

using Rift.Core.Protocol;

namespace Rift.Scripting.Documents;

/// <summary>
/// ADR-043, domain <c>settings_schedules_worksharing_documents</c>: the rules for a file path the user gave to a document
/// operation (new document, save as, open with options, file information, print to file). Pure: no Revit, so it is
/// tested by xUnit. A path is absolute (local or UNC), has no device prefix (<c>\\?\</c>, <c>\\.\</c>), no URL, no
/// <c>..</c> segment and one of the expected extensions; it never points into RIFT's own folders; it exists when it is
/// read, and an existing file is replaced only when the caller allows it.
/// </summary>
public static class DocumentFiles
{
    /// <summary>Validates <paramref name="path"/> and returns its full path, or throws <c>BAD_REQUEST</c> / <c>FILE_EXISTS</c>.</summary>
    /// <param name="what">The argument's name, for the message.</param>
    /// <param name="mustExist">True for a file Revit reads; false for a file Revit writes.</param>
    /// <param name="overwrite">For a file Revit writes: whether an existing file may be replaced.</param>
    public static string Check(string? path, IReadOnlyCollection<string> extensions, string what, bool mustExist, bool overwrite,
        IEnumerable<string> forbidden)
    {
        ArgumentNullException.ThrowIfNull(extensions);
        ArgumentNullException.ThrowIfNull(forbidden);
        string p = (path ?? string.Empty).Trim().Trim('"');
        string expected = string.Join(", ", extensions);
        if (p.Length == 0)
        {
            throw Refused(what + " is required: the absolute path of a " + expected + " file");
        }
        if (p.StartsWith(@"\\?\", StringComparison.Ordinal) || p.StartsWith(@"\\.\", StringComparison.Ordinal)
            || p.Contains("://", StringComparison.Ordinal) || p.StartsWith("file:", StringComparison.OrdinalIgnoreCase))
        {
            throw Refused(what + " must be a plain local or network file path (no device prefix, no URL)");
        }
        if (!Path.IsPathFullyQualified(p) || p.Replace('/', '\\').Split('\\').Any(s => s == ".."))
        {
            throw Refused(what + " must be an absolute path, without '..'");
        }
        if (!extensions.Any(e => string.Equals(Path.GetExtension(p), e, StringComparison.OrdinalIgnoreCase)))
        {
            throw Refused(what + " must end with " + expected);
        }
        string full = Path.GetFullPath(p);
        foreach (string root in forbidden.Where(r => !string.IsNullOrWhiteSpace(r)))
        {
            string r = Path.TrimEndingDirectorySeparator(Path.GetFullPath(root));
            if (full.StartsWith(r + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            {
                throw Refused(what + " never points into RIFT's own folders; choose another folder");
            }
        }
        bool exists = File.Exists(full);
        if (mustExist && !exists)
        {
            throw Refused("no such file: " + what);
        }
        if (!mustExist && exists && !overwrite)
        {
            throw new OperationException(ErrorCodes.FileExists, "a file exists at " + what + ": pass overwrite true to replace it (Heimdall asks first)",
                new JsonObject { ["path"] = full }, refused: true);
        }
        if (!mustExist && !Directory.Exists(Path.GetDirectoryName(full)))
        {
            throw Refused("the folder of " + what + " does not exist");
        }
        return full;
    }

    /// <summary>A boolean input: <paramref name="fallback"/> when absent; refused when not a boolean.</summary>
    public static bool Flag(JsonObject inputs, string key, bool fallback)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        JsonNode? node = inputs[key];
        if (node is null)
        {
            return fallback;
        }
        return node is JsonValue v && v.TryGetValue(out bool b) ? b : throw Refused(key + " is true or false");
    }

    /// <summary>A text input, or null when absent or blank.</summary>
    public static string? Text(JsonObject inputs, string key)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        return inputs[key] is JsonValue v && v.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s) ? s.Trim() : null;
    }

    /// <summary>One of <paramref name="allowed"/>, <paramref name="fallback"/> when absent; refused otherwise.</summary>
    public static string Choice(JsonObject inputs, string key, string fallback, params string[] allowed)
    {
        string value = Text(inputs, key) ?? fallback;
        return allowed.Contains(value, StringComparer.Ordinal)
            ? value
            : throw Refused(key + " must be one of " + string.Join(", ", allowed) + ", not '" + Truncate(value, 40) + "'");
    }

    /// <summary>An integer input within bounds, <paramref name="fallback"/> when absent.</summary>
    public static int Number(JsonObject inputs, string key, int fallback, int min, int max)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        JsonNode? node = inputs[key];
        if (node is null)
        {
            return fallback;
        }
        if (node is JsonValue v && v.TryGetValue(out int n) && n >= min && n <= max)
        {
            return n;
        }
        throw Refused(key + " must be an integer from " + min + " to " + max);
    }

    /// <summary>A list of texts (ids or names), empty when absent.</summary>
    public static IReadOnlyList<string> Texts(JsonObject inputs, string key)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        if (inputs[key] is not JsonArray array)
        {
            return inputs[key] is null ? Array.Empty<string>() : throw Refused(key + " is a list");
        }
        return array.Select(n => n?.ToString().Trim() ?? string.Empty).Where(s => s.Length > 0).ToArray();
    }

    internal static OperationException Refused(string message) => new(ErrorCodes.BadRequest, message, refused: true);

    private static string Truncate(string s, int max) => s.Length <= max ? s : s[..max];
}
