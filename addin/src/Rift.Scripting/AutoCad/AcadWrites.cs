// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Scripting.AutoCad;

/// <summary>
/// One object an AutoCAD run touched, as the write guard reads it among the objects of the open transactions before any
/// decision (ADR-039 evidence: object events fire only at commit). <paramref name="Handle"/> is hexadecimal.
/// </summary>
public sealed record AcadObjectState(string Handle, string Class, string? Layer, bool IsNew, bool IsErased, bool IsModified);

/// <summary>
/// The change receipt of an AutoCAD run (ADR-044): added, modified and erased objects counted by object class (DXF name,
/// <c>by_category</c>) and by layer (<c>by_layer</c>), with at most <see cref="ChangeReceipt.MaxSamples"/> samples that carry
/// the handle and the layer. An object created and erased in the same run is not counted (as in Revit). Pure.
/// </summary>
public static class AcadReceipt
{
    /// <summary>Layer key of objects that are not entities (layers, styles, dictionaries…).</summary>
    public const string NoLayer = "(no layer)";

    public static ChangeReceipt From(IEnumerable<AcadObjectState> objects, int transactions)
    {
        ArgumentNullException.ThrowIfNull(objects);
        var byClass = new Dictionary<string, (int A, int M, int D)>(StringComparer.Ordinal);
        var byLayer = new Dictionary<string, (int A, int M, int D)>(StringComparer.Ordinal);
        var samples = new List<ChangeSample>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int added = 0;
        int modified = 0;
        int erased = 0;
        foreach (AcadObjectState o in objects)
        {
            if (!seen.Add(o.Handle))
            {
                continue;
            }
            string? kind = KindOf(o);
            if (kind is null)
            {
                continue;
            }
            switch (kind)
            {
                case "added":
                    added++;
                    break;
                case "modified":
                    modified++;
                    break;
                default:
                    erased++;
                    break;
            }
            string cls = string.IsNullOrEmpty(o.Class) ? "?" : o.Class;
            Count(byClass, cls, kind);
            Count(byLayer, string.IsNullOrEmpty(o.Layer) ? NoLayer : o.Layer!, kind);
            if (samples.Count < ChangeReceipt.MaxSamples)
            {
                samples.Add(new ChangeSample(HandleValue(o.Handle), cls, null, kind) { Handle = o.Handle, Layer = o.Layer });
            }
        }
        return new ChangeReceipt(added, modified, erased, transactions, Freeze(byClass), samples) { ByLayer = Freeze(byLayer) };
    }

    /// <summary><c>added</c>, <c>modified</c>, <c>deleted</c>, or null when the object does not count.</summary>
    public static string? KindOf(AcadObjectState o)
    {
        ArgumentNullException.ThrowIfNull(o);
        if (o.IsNew)
        {
            return o.IsErased ? null : "added";
        }
        if (o.IsErased)
        {
            return "deleted";
        }
        return o.IsModified ? "modified" : null;
    }

    /// <summary>The handle as a number (the receipt's <c>id</c>), 0 when it is not hexadecimal.</summary>
    public static long HandleValue(string handle) =>
        long.TryParse(handle, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out long v) ? v : 0;

    private static void Count(Dictionary<string, (int A, int M, int D)> by, string key, string kind)
    {
        (int a, int m, int d) = by.TryGetValue(key, out (int A, int M, int D) c) ? c : (0, 0, 0);
        by[key] = kind switch
        {
            "added" => (a + 1, m, d),
            "modified" => (a, m + 1, d),
            _ => (a, m, d + 1),
        };
    }

    private static Dictionary<string, CategoryChanges> Freeze(Dictionary<string, (int A, int M, int D)> by) =>
        by.ToDictionary(kv => kv.Key, kv => new CategoryChanges(kv.Value.A, kv.Value.M, kv.Value.D), StringComparer.Ordinal);
}

/// <summary>
/// Where an AutoCAD job runs (ADR-039, ADR-044). A job in AutoCAD's command context is a command (<c>EXECUTEFUNCTION</c>)
/// and leaves one undo entry even when it changes nothing; the application context leaves none. Only a job that may write
/// and is not explicitly a dry run enters the command context: a kept change is then one undo entry, while a dry run, a
/// read and the drawing operations (open, save, close, plot) leave the user's undo list alone.
/// </summary>
public static class AcadRunContext
{
    public static bool InCommandContext(bool mayWrite, JsonObject? args) =>
        mayWrite && !(args?["dry_run"] is JsonValue v && v.TryGetValue(out bool dry) && dry);
}

/// <summary>Argument checks of the AutoCAD drawing operations (ADR-044), pure so that they are tested without AutoCAD.</summary>
public static class AcadArgs
{
    /// <summary>Drawings AutoCAD opens as documents. A template (<c>.dwt</c>) is never opened: saving it would overwrite it.</summary>
    public static readonly IReadOnlyList<string> DrawingExtensions = new[] { ".dwg", ".dxf" };

    /// <summary>The plot formats of <c>acad_export_pdf</c> and their AutoCAD plotter configurations.</summary>
    public static readonly IReadOnlyDictionary<string, (string Device, string Extension)> PlotFormats =
        new Dictionary<string, (string, string)>(StringComparer.Ordinal)
        {
            ["pdf"] = ("DWG To PDF.pc3", ".pdf"),
            ["dwf"] = ("DWF6 ePlot.pc3", ".dwf"),
        };

    private static readonly System.Buffers.SearchValues<char> s_badBlockChars = System.Buffers.SearchValues.Create("<>/\\\":;?*|,=`");

    /// <summary>The operations of <c>acad_edit_xrefs</c>.</summary>
    public static readonly IReadOnlyList<string> XrefOperations = new[] { "attach", "overlay", "detach", "reload", "unload", "repath" };

    /// <summary>A drawing to open: an absolute <c>.dwg</c> or <c>.dxf</c> path, not a template; throws <c>BAD_REQUEST</c>.</summary>
    public static string DrawingToOpen(string? path)
    {
        string p = Absolute(path, "path");
        string ext = Path.GetExtension(p);
        if (string.Equals(ext, ".dwt", StringComparison.OrdinalIgnoreCase))
        {
            throw Bad("a drawing template is not opened as a drawing (saving it would overwrite the template)");
        }
        if (!DrawingExtensions.Contains(ext, StringComparer.OrdinalIgnoreCase))
        {
            throw Bad("path must be the absolute path of a .dwg or .dxf file");
        }
        return p;
    }

    /// <summary>A path to save a drawing to, or to attach as an external reference: absolute, <c>.dwg</c>.</summary>
    public static string DwgPath(string? path, string argument)
    {
        string p = Absolute(path, argument);
        if (!string.Equals(Path.GetExtension(p), ".dwg", StringComparison.OrdinalIgnoreCase))
        {
            throw Bad(argument + " must be the absolute path of a .dwg file");
        }
        return p;
    }

    /// <summary>The plotter configuration and file extension of a plot format; throws <c>BAD_REQUEST</c>.</summary>
    public static (string Device, string Extension) PlotFormat(string? format) =>
        PlotFormats.TryGetValue((format ?? "pdf").Trim().ToLowerInvariant(), out (string Device, string Extension) f)
            ? f
            : throw Bad("format must be pdf or dwf");

    /// <summary>
    /// Checks the arguments of an external-reference operation: <c>operation</c>, then <c>path</c> (attach, overlay,
    /// repath) or <c>names</c> (every other one, and repath). Returns the operation.
    /// </summary>
    public static string Xref(JsonObject inputs)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        string op = Str(inputs, "operation")?.ToLowerInvariant() ?? throw Bad("operation is required: " + string.Join(", ", XrefOperations));
        if (!XrefOperations.Contains(op, StringComparer.Ordinal))
        {
            throw Bad("operation must be one of " + string.Join(", ", XrefOperations));
        }
        if (op is "attach" or "overlay" or "repath")
        {
            DwgPath(Str(inputs, "path"), "path");
        }
        if (op is "attach" or "overlay")
        {
            string? name = Str(inputs, "name");
            if (name is not null && name.AsSpan().IndexOfAny(s_badBlockChars) >= 0)
            {
                throw Bad("name holds a character a block name cannot have");
            }
        }
        else if (Names(inputs).Count == 0)
        {
            throw Bad(op + " needs names: the external references to " + op + " (acad_list_xrefs gives them)");
        }
        if (op == "repath" && Names(inputs).Count != 1)
        {
            throw Bad("repath changes one external reference at a time: pass one name");
        }
        return op;
    }

    /// <summary>The <c>names</c> array of <paramref name="inputs"/>, trimmed, without empties.</summary>
    public static IReadOnlyList<string> Names(JsonObject inputs)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        if (inputs["names"] is not JsonArray arr)
        {
            return Array.Empty<string>();
        }
        return arr.Select(n => n is JsonValue v && v.TryGetValue(out string? s) ? s?.Trim() : null)
            .Where(s => !string.IsNullOrEmpty(s)).Select(s => s!).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
    }

    public static string? Str(JsonObject o, string key)
    {
        ArgumentNullException.ThrowIfNull(o);
        return o[key] is JsonValue v && v.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s) ? s.Trim() : null;
    }

    public static bool Flag(JsonObject o, string key)
    {
        ArgumentNullException.ThrowIfNull(o);
        return o[key] is JsonValue v && v.TryGetValue(out bool b) && b;
    }

    private static string Absolute(string? path, string argument)
    {
        string? p = path?.Trim().Trim('"');
        if (string.IsNullOrEmpty(p) || !Path.IsPathFullyQualified(p) || p.StartsWith(@"\\?\", StringComparison.Ordinal)
            || p.StartsWith(@"\\.\", StringComparison.Ordinal) || p.Contains("://", StringComparison.Ordinal))
        {
            throw Bad(argument + " must be an absolute file path the user gave");
        }
        return Path.GetFullPath(p);
    }

    private static OperationException Bad(string message) => new(ErrorCodes.BadRequest, message, refused: true);
}
