// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;

using Rift.Core.Json;

namespace Rift.Scripting.Runs;

/// <summary>One element touched by a run, shown as a sample of the receipt (ADR-020: name sanitised, nothing else).</summary>
public sealed record ChangeSample(long Id, string Category, string? Name, string Kind)
{
    /// <summary>AutoCAD (ADR-044): the object's handle in hexadecimal, the way a tool names it back; null in Revit.</summary>
    public string? Handle { get; init; }

    /// <summary>AutoCAD (ADR-044): the entity's layer; null in Revit and for non-graphical objects.</summary>
    public string? Layer { get; init; }
}

/// <summary>Counts of one category in a receipt.</summary>
public sealed record CategoryChanges(int Added, int Modified, int Deleted);

/// <summary>
/// The change receipt of a write run (ADR-026 §2): what the guard saw between arming and the decision, from
/// <c>DocumentChanged</c> on the target document — element counts, by category, a few samples, the number of transactions
/// the script committed. Returned on every <c>run_modify</c>, dry run included, and kept in the per-document history.
/// </summary>
public sealed record ChangeReceipt(
    int Added,
    int Modified,
    int Deleted,
    int Transactions,
    IReadOnlyDictionary<string, CategoryChanges> ByCategory,
    IReadOnlyList<ChangeSample> Samples)
{
    public const int MaxSamples = 20;

    public static ChangeReceipt Empty { get; } =
        new(0, 0, 0, 0, new Dictionary<string, CategoryChanges>(StringComparer.Ordinal), Array.Empty<ChangeSample>());

    public int Total => Added + Modified + Deleted;

    /// <summary>
    /// AutoCAD (ADR-044): the same counts by layer, beside <see cref="ByCategory"/> (by object class there); null in Revit,
    /// where the JSON has no <c>by_layer</c>.
    /// </summary>
    public IReadOnlyDictionary<string, CategoryChanges>? ByLayer { get; init; }

    public JsonObject ToJson()
    {
        var samples = new JsonArray();
        foreach (ChangeSample s in Samples.Take(MaxSamples))
        {
            var sample = new JsonObject
            {
                ["id"] = s.Id,
                ["category"] = Sanitizer.Sanitize(s.Category, 120),
                ["name"] = s.Name is null ? null : Sanitizer.Sanitize(s.Name, 260),
                ["kind"] = s.Kind,
            };
            if (s.Handle is not null)
            {
                sample["handle"] = Sanitizer.Sanitize(s.Handle, 32);
            }
            if (s.Layer is not null)
            {
                sample["layer"] = Sanitizer.Sanitize(s.Layer, 260);
            }
            samples.Add(sample);
        }
        var json = new JsonObject
        {
            ["added"] = Added,
            ["modified"] = Modified,
            ["deleted"] = Deleted,
            ["transactions"] = Transactions,
            ["by_category"] = Counts(ByCategory),
            ["samples"] = samples,
        };
        if (ByLayer is not null)
        {
            json["by_layer"] = Counts(ByLayer);
        }
        return json;
    }

    private static JsonObject Counts(IReadOnlyDictionary<string, CategoryChanges> counts)
    {
        var by = new JsonObject();
        foreach (KeyValuePair<string, CategoryChanges> kv in counts.OrderBy(kv => kv.Key, StringComparer.Ordinal))
        {
            by[Sanitizer.Sanitize(kv.Key, 120)] = new JsonObject
            {
                ["added"] = kv.Value.Added,
                ["modified"] = kv.Value.Modified,
                ["deleted"] = kv.Value.Deleted,
            };
        }
        return by;
    }

    /// <summary>Builds a receipt from raw sets (ids by kind and category), the way the Revit guard collects them.</summary>
    public static ChangeReceipt From(
        IEnumerable<(long Id, string Category, string? Name)> added,
        IEnumerable<(long Id, string Category, string? Name)> modified,
        IEnumerable<long> deleted,
        int transactions)
    {
        var by = new Dictionary<string, (int A, int M, int D)>(StringComparer.Ordinal);
        var samples = new List<ChangeSample>();
        int a = 0;
        int m = 0;
        foreach ((long id, string category, string? name) in added)
        {
            a++;
            by[category] = by.TryGetValue(category, out (int A, int M, int D) c) ? (c.A + 1, c.M, c.D) : (1, 0, 0);
            if (samples.Count < MaxSamples)
            {
                samples.Add(new ChangeSample(id, category, name, "added"));
            }
        }
        foreach ((long id, string category, string? name) in modified)
        {
            m++;
            by[category] = by.TryGetValue(category, out (int A, int M, int D) c) ? (c.A, c.M + 1, c.D) : (0, 1, 0);
            if (samples.Count < MaxSamples)
            {
                samples.Add(new ChangeSample(id, category, name, "modified"));
            }
        }
        int d = 0;
        foreach (long id in deleted)
        {
            d++;
            // A deleted element has no category any more: counted under "(deleted)".
            by["(deleted)"] = by.TryGetValue("(deleted)", out (int A, int M, int D) c) ? (c.A, c.M, c.D + 1) : (0, 0, 1);
            if (samples.Count < MaxSamples)
            {
                samples.Add(new ChangeSample(id, "(deleted)", null, "deleted"));
            }
        }
        return new ChangeReceipt(a, m, d, transactions,
            by.ToDictionary(kv => kv.Key, kv => new CategoryChanges(kv.Value.A, kv.Value.M, kv.Value.D), StringComparer.Ordinal), samples);
    }
}
