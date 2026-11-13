// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Text.Json.Nodes;

namespace Rift.Scripting.Documents;

/// <summary>What to relinquish, as Revit's <c>RelinquishOptions</c> names it (every flag true by default).</summary>
public sealed record RelinquishFlags(bool BorrowedElements, bool UserWorksets, bool ViewWorksets, bool FamilyWorksets, bool StandardWorksets)
{
    public static RelinquishFlags All { get; } = new(true, true, true, true, true);

    public static RelinquishFlags Nothing { get; } = new(false, false, false, false, false);

    public bool Any => BorrowedElements || UserWorksets || ViewWorksets || FamilyWorksets || StandardWorksets;
}

/// <summary>
/// ADR-043: the inputs of <c>worksharing_operation</c> (<c>workshare.central</c>), read and checked without Revit:
/// <c>operation</c> (reload_latest, borrow, relinquish, sync), the elements and worksets to borrow, and the
/// synchronisation options (comment, compact, save the local file, relinquish flags).
/// </summary>
public sealed record CentralRequest(
    string Operation,
    IReadOnlyList<string> Elements,
    IReadOnlyList<string> Worksets,
    string? Comment,
    bool Compact,
    bool SaveLocal,
    RelinquishFlags Relinquish)
{
    public const string ReloadLatest = "reload_latest";
    public const string Borrow = "borrow";
    public const string Relinquishing = "relinquish";
    public const string Sync = "sync";

    public static IReadOnlyList<string> Operations { get; } = new[] { ReloadLatest, Borrow, Relinquishing, Sync };

    /// <summary>Reads <paramref name="inputs"/>; throws <c>BAD_REQUEST</c> with a readable message when they do not fit.</summary>
    public static CentralRequest Parse(JsonObject inputs)
    {
        ArgumentNullException.ThrowIfNull(inputs);
        string operation = DocumentFiles.Text(inputs, "operation")
            ?? throw DocumentFiles.Refused("operation is required: " + string.Join(", ", Operations));
        if (!((IList<string>)Operations).Contains(operation))
        {
            throw DocumentFiles.Refused("operation must be one of " + string.Join(", ", Operations));
        }
        IReadOnlyList<string> elements = DocumentFiles.Texts(inputs, "elements");
        IReadOnlyList<string> worksets = DocumentFiles.Texts(inputs, "worksets");
        if (operation == Borrow && elements.Count == 0 && worksets.Count == 0)
        {
            throw DocumentFiles.Refused("borrow needs elements or worksets");
        }
        if (operation != Borrow && (elements.Count > 0 || worksets.Count > 0))
        {
            throw DocumentFiles.Refused("elements and worksets apply to borrow only");
        }
        if (elements.Count > 10000)
        {
            throw DocumentFiles.Refused("borrow at most 10000 elements at a time");
        }
        string? comment = DocumentFiles.Text(inputs, "comment");
        if (comment is not null && operation != Sync)
        {
            throw DocumentFiles.Refused("comment applies to sync only");
        }
        bool compact = DocumentFiles.Flag(inputs, "compact", false);
        if (compact && operation != Sync)
        {
            throw DocumentFiles.Refused("compact applies to sync only");
        }
        RelinquishFlags flags = Flags(inputs["relinquish"] as JsonObject, inputs["relinquish"] is JsonValue v && v.TryGetValue(out bool all) ? all : null);
        if (operation == Relinquishing && !flags.Any)
        {
            throw DocumentFiles.Refused("relinquish with every flag false relinquishes nothing");
        }
        return new CentralRequest(operation, elements, worksets, comment, compact, DocumentFiles.Flag(inputs, "save_local", true), flags);
    }

    private static RelinquishFlags Flags(JsonObject? o, bool? all)
    {
        if (all is bool b)
        {
            return b ? RelinquishFlags.All : RelinquishFlags.Nothing;
        }
        if (o is null)
        {
            return RelinquishFlags.All;
        }
        foreach (KeyValuePair<string, JsonNode?> kv in o)
        {
            if (Array.IndexOf(s_keys, kv.Key) < 0)
            {
                throw DocumentFiles.Refused("relinquish takes " + string.Join(", ", s_keys) + ", not '" + kv.Key + "'");
            }
        }
        return new RelinquishFlags(
            DocumentFiles.Flag(o, "borrowed_elements", true),
            DocumentFiles.Flag(o, "user_worksets", true),
            DocumentFiles.Flag(o, "view_worksets", true),
            DocumentFiles.Flag(o, "family_worksets", true),
            DocumentFiles.Flag(o, "standard_worksets", true));
    }

    private static readonly string[] s_keys = { "borrowed_elements", "user_worksets", "view_worksets", "family_worksets", "standard_worksets" };
}
