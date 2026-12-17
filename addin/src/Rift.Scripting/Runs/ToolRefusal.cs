// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

using Rift.Core.Json;

namespace Rift.Scripting.Runs;

/// <summary>
/// Why a tool refuses, without Revit. A tool script that refuses raises a <c>ValueError</c> carrying
/// <see cref="Attribute"/> (<c>refusal()</c> of <c>_common.py</c>); the engine reads it and the run copies it into the
/// details of <c>SCRIPT_ERROR</c>: <c>kind</c> <see cref="BadArgument"/> (with <c>argument</c>), <see cref="NotFound"/>
/// and <see cref="Ambiguous"/> (with <c>candidates</c>: at most <see cref="MaxCandidates"/> <c>{id, name, type?}</c>),
/// <see cref="ApiLimit"/> (with <c>alternative</c>). A real failure carries no kind. The names are also the ones an
/// operation written in C# gives in the details of its own refusal (<see cref="Details"/>).
/// <para>
/// <see cref="Closeness"/> and <see cref="Closest{T}"/> are the twins of <c>closeness()</c> and <c>close_names()</c> of
/// <c>_common.py</c>: the same names come back in the same order from a script and from an operation.
/// </para>
/// </summary>
public static class ToolRefusal
{
    /// <summary>The attribute of the Python exception that carries the refusal.</summary>
    public const string Attribute = "rift_refusal";

    public const string BadArgument = "bad_argument";
    public const string NotFound = "not_found";
    public const string Ambiguous = "ambiguous";
    public const string ApiLimit = "api_limit";

    public const int MaxCandidates = 5;

    /// <summary>The closeness from which a name is offered as a candidate.</summary>
    public const double CloseEnough = 0.3;

    private const double HoldsTheOther = 0.8;

    private static readonly string[] s_kinds = { BadArgument, NotFound, Ambiguous, ApiLimit };

    private static readonly Regex s_separators = new(@"[\W_]+", RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));

    /// <summary>
    /// What the run keeps of the object a script attached to its exception: a known <c>kind</c> and the fields that go
    /// with it, sanitised and bounded. Null when the object is not a refusal (no kind, or an unknown one).
    /// </summary>
    public static JsonObject? Normalise(JsonNode? raw)
    {
        if (raw is not JsonObject o || Text(o["kind"], 32) is not { } kind || Array.IndexOf(s_kinds, kind) < 0)
        {
            return null;
        }
        var refusal = new JsonObject { ["kind"] = kind };
        if (Text(o["argument"], 120) is { } argument)
        {
            refusal["argument"] = argument;
        }
        if (o["candidates"] is JsonArray candidates)
        {
            var kept = new JsonArray();
            foreach (JsonNode? c in candidates.Take(MaxCandidates))
            {
                if (c is not JsonObject candidate)
                {
                    continue;
                }
                var one = new JsonObject { ["id"] = Id(candidate["id"]), ["name"] = Text(candidate["name"], 200) };
                if (Text(candidate["type"], 120) is { } type)
                {
                    one["type"] = type;
                }
                kept.Add(one);
            }
            refusal["candidates"] = kept;
        }
        if (Text(o["alternative"], 500) is { } alternative)
        {
            refusal["alternative"] = alternative;
        }
        return refusal;
    }

    /// <summary>The details of a refusal an operation written in C# answers itself (<c>capture_view</c>).</summary>
    public static JsonObject Details(string kind, IEnumerable<(long Id, string? Name, string? Type)> candidates)
    {
        ArgumentNullException.ThrowIfNull(candidates);
        var list = new JsonArray();
        foreach ((long id, string? name, string? type) in candidates.Take(MaxCandidates))
        {
            var one = new JsonObject { ["id"] = id, ["name"] = name is null ? null : Sanitizer.Sanitize(name, 200) };
            if (!string.IsNullOrEmpty(type))
            {
                one["type"] = Sanitizer.Sanitize(type, 120);
            }
            list.Add(one);
        }
        return new JsonObject { ["kind"] = kind, ["candidates"] = list };
    }

    /// <summary>A name reduced for comparison: lower case, every run of punctuation or spaces as one space.</summary>
    public static string NameKey(string? text) =>
        s_separators.Replace((text ?? string.Empty).ToLowerInvariant(), " ").Trim();

    /// <summary>
    /// How close two names are, from 0 to 1: the share of letter pairs they have in common, case and punctuation ignored;
    /// at least 0.8 when one holds the other whole.
    /// </summary>
    public static double Closeness(string? a, string? b)
    {
        string x = NameKey(a);
        string y = NameKey(b);
        if (x.Length == 0 || y.Length == 0)
        {
            return 0.0;
        }
        if (string.Equals(x, y, StringComparison.Ordinal))
        {
            return 1.0;
        }
        HashSet<string> px = Pairs(x);
        HashSet<string> py = Pairs(y);
        int total = px.Count + py.Count;
        px.IntersectWith(py);
        double score = 2.0 * px.Count / total;
        if (Math.Min(x.Length, y.Length) >= 2 && (x.Contains(y, StringComparison.Ordinal) || y.Contains(x, StringComparison.Ordinal)))
        {
            score = Math.Max(score, HoldsTheOther);
        }
        return score;
    }

    /// <summary>
    /// At most <see cref="MaxCandidates"/> of <paramref name="items"/> whose name is close to <paramref name="wanted"/>,
    /// the closest first (then by name); all of them, in that order, when there are no more than that.
    /// </summary>
    public static IReadOnlyList<T> Closest<T>(IEnumerable<T> items, Func<T, string?> name, string? wanted)
    {
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(name);
        List<T> all = items.ToList();
        var scored = all.Select((item, index) => (Item: item, Index: index, Name: name(item) ?? string.Empty, Score: Closeness(name(item), wanted)))
            .Where(s => all.Count <= MaxCandidates || s.Score >= CloseEnough)
            .ToList();
        scored.Sort((p, q) =>
        {
            int byScore = q.Score.CompareTo(p.Score);
            if (byScore != 0)
            {
                return byScore;
            }
            int byName = string.CompareOrdinal(p.Name, q.Name);
            return byName != 0 ? byName : p.Index.CompareTo(q.Index);
        });
        return scored.Take(MaxCandidates).Select(s => s.Item).ToList();
    }

    private static HashSet<string> Pairs(string key)
    {
        var pairs = new HashSet<string>(StringComparer.Ordinal);
        for (int i = 0; i < key.Length - 1; i++)
        {
            pairs.Add(key.Substring(i, 2));
        }
        if (pairs.Count == 0)
        {
            pairs.Add(key);
        }
        return pairs;
    }

    private static string? Text(JsonNode? node, int max)
    {
        if (node is not JsonValue value)
        {
            return null;
        }
        return value.TryGetValue(out string? text) && !string.IsNullOrWhiteSpace(text) ? Sanitizer.Sanitize(text.Trim(), max) : null;
    }

    private static JsonNode? Id(JsonNode? node)
    {
        if (node is not JsonValue value)
        {
            return null;
        }
        if (value.TryGetValue(out long id))
        {
            return id;
        }
        if (value.TryGetValue(out int small))
        {
            return (long)small;
        }
        if (value.TryGetValue(out double number) && Math.Abs(number % 1) < double.Epsilon && Math.Abs(number) < 9e15)
        {
            return (long)number;
        }
        return value.TryGetValue(out string? text) && !string.IsNullOrWhiteSpace(text) ? Sanitizer.Sanitize(text, 120) : null;
    }
}
