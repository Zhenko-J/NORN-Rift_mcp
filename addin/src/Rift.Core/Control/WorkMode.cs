// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System.Text.Json.Nodes;

using Rift.Core.Protocol;

namespace Rift.Core.Control;

/// <summary>
/// ADR-037: the working mode the user chose in the chat, sent by the server with every request (<c>client.mode</c>).
/// <c>heimdall</c>: almost full auto, the server keeps a change only after its dry run and asks the user before deleting;
/// <c>loki</c>: minimum guards, assistant scripts trusted like RIFT's own. No mode: reads only (<c>MODE_REQUIRED</c>).
/// Nothing is asked in Revit.
/// </summary>
public static class WorkMode
{
    public const string Heimdall = "heimdall";
    public const string Loki = "loki";

    /// <summary>The mode of the request's client, or null when it declares none (or an unknown one).</summary>
    public static string? Of(RequestEnvelope request) =>
        request.Client is JsonObject client && client["mode"] is JsonValue value && value.TryGetValue(out string? mode)
            ? Parse(mode)
            : null;

    public static string? Parse(string? mode) => mode switch
    {
        Heimdall => Heimdall,
        Loki => Loki,
        _ => null,
    };

    /// <summary>"Heimdall", "Loki" or "no mode", for the activity card, the Status window and the log.</summary>
    public static string Label(string? mode) => mode switch
    {
        Heimdall => "Heimdall",
        Loki => "Loki",
        _ => "no mode",
    };

    /// <summary>The message of a <c>MODE_REQUIRED</c> refusal.</summary>
    public const string RequiredMessage =
        "no working mode chosen yet: ask the user in the chat whether this session works in Heimdall (almost full auto: dry run first, agreement before deleting) or Loki (minimum guards), then call choose_mode with their answer";
}
