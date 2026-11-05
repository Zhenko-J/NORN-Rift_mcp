// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;

using Rift.Core.Json;
using Rift.Core.Protocol;

namespace Rift.Scripting.Runs;

/// <summary>
/// ADR-041 §2: the files a modify run may write by saving-as a document it owns — <c>args.writes</c>, absolute
/// <c>.rfa</c>, <c>.rvt</c> or <c>.rte</c> paths, at most <see cref="MaxPaths"/>, compared without case after
/// normalisation. The family tools derive them from <c>save_to</c> on the server.
/// </summary>
public sealed class WritePermits
{
    public const int MaxPaths = 20;

    private static readonly string[] s_extensions = { ".rfa", ".rvt", ".rte" };

    private readonly string[] _paths;

    private WritePermits(IEnumerable<string> paths)
    {
        _paths = paths.ToArray();
    }

    /// <summary>Nothing may be written.</summary>
    public static WritePermits None { get; } = new(Array.Empty<string>());

    public IReadOnlyList<string> Paths => _paths;

    /// <summary>Parses <c>args.writes</c>; null or missing means <see cref="None"/>. Refuses (BAD_REQUEST) a relative path, another extension or too many paths.</summary>
    public static WritePermits Parse(JsonNode? writes)
    {
        if (writes is null)
        {
            return None;
        }
        if (writes is not JsonArray array)
        {
            throw new OperationException(ErrorCodes.BadRequest, "args.writes must be a list of absolute .rfa, .rvt or .rte paths", refused: true);
        }
        if (array.Count > MaxPaths)
        {
            throw new OperationException(ErrorCodes.BadRequest, "args.writes is limited to " + MaxPaths + " paths", refused: true);
        }
        var paths = new List<string>();
        foreach (JsonNode? item in array)
        {
            string? raw = item is JsonValue v && v.TryGetValue(out string? s) ? s : null;
            paths.Add(Normalise(raw));
        }
        return new WritePermits(paths);
    }

    public static WritePermits Of(params string[] paths) => new(paths.Select(Normalise));

    public bool Allows(string path)
    {
        string full;
        try
        {
            full = Path.GetFullPath(path);
        }
        catch (Exception ex) when (ex is ArgumentException or PathTooLongException or NotSupportedException)
        {
            return false;
        }
        return _paths.Any(p => string.Equals(p, full, StringComparison.OrdinalIgnoreCase));
    }

    private static string Normalise(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw) || !Path.IsPathFullyQualified(raw))
        {
            throw new OperationException(ErrorCodes.BadRequest, "writes: '" + Sanitizer.Sanitize(raw ?? string.Empty, 200) + "' is not an absolute path", refused: true);
        }
        if (!s_extensions.Contains(Path.GetExtension(raw), StringComparer.OrdinalIgnoreCase))
        {
            throw new OperationException(ErrorCodes.BadRequest, "writes: '" + Sanitizer.Sanitize(raw, 200) + "' must end with .rfa, .rvt or .rte", refused: true);
        }
        return Path.GetFullPath(raw);
    }
}
