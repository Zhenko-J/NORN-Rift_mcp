// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System.Text.Json.Nodes;

using Rift.Core.Protocol;

namespace Rift.Core.Control;

/// <summary>
/// ADR-037: the working mode the user chose in the chat, sent by the server with every request (<c>client.mode</c>).
/// <c>heimdall</c>: almost full auto, the server keeps a change only after its dry run and asks the user before deleting;
/// <c>loki</c>: minimum guards, assistant scripts unrestricted (they may start programs and call the user's add-ins). No mode: reads only (<c>MODE_REQUIRED</c>).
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

/// <summary>
/// ADR-037, revision 2026-10-30: the working mode of this Revit, held by the add-in. The chat sets it (op <c>mode</c>, from
/// <c>choose_mode</c>) and so does the user from the ribbon switch; the last choice wins. A request that declares another
/// mode is refused with <c>MODE_CHANGED</c> (reads that only describe the session are let through) and the response's
/// <c>target.mode</c> tells the server the current one, so the server's Heimdall guards always follow the user's choice.
/// A choice made in the chat or on the ribbon is never remembered between Revit sessions: every session starts in the
/// <c>default_mode</c> of <c>config.json</c> (ADR-054: Loki unless the user wrote <c>heimdall</c> or <c>ask</c> there),
/// set by the host at start-up with the source <see cref="DefaultSource"/>.
/// </summary>
public sealed class ModeGate
{
    /// <summary>Who set a mode that comes from <c>default_mode</c> in <c>config.json</c> (ADR-054).</summary>
    public const string DefaultSource = "default";

    private readonly object _gate = new();
    private string? _mode;
    private string? _source;

    public ModeGate()
    {
    }

    /// <summary>A gate that starts in <paramref name="defaultMode"/> (null or unknown: no mode), without raising <see cref="Changed"/>.</summary>
    public ModeGate(string? defaultMode)
    {
        if (WorkMode.Parse(defaultMode) is { } valid)
        {
            _mode = valid;
            _source = DefaultSource;
        }
    }

    /// <summary>Raised when the mode changes (mode, who set it: "Revit" or the client's name).</summary>
    public event System.Action<string, string>? Changed;

    public string? Mode
    {
        get
        {
            lock (_gate)
            {
                return _mode;
            }
        }
    }

    public string? Source
    {
        get
        {
            lock (_gate)
            {
                return _source;
            }
        }
    }

    /// <summary>Sets the mode; returns false (and raises nothing) when it was already the current one.</summary>
    public bool Set(string mode, string source)
    {
        string valid = WorkMode.Parse(mode) ?? throw new System.ArgumentException("mode must be heimdall or loki", nameof(mode));
        lock (_gate)
        {
            if (string.Equals(_mode, valid, System.StringComparison.Ordinal))
            {
                return false;
            }
            _mode = valid;
            _source = source;
        }
        Changed?.Invoke(valid, source);
        return true;
    }

    /// <summary>The ribbon switch: no mode or Loki goes to Heimdall, Heimdall goes to Loki. Returns the new mode.</summary>
    public string Toggle(string source)
    {
        string next = Mode == WorkMode.Heimdall ? WorkMode.Loki : WorkMode.Heimdall;
        Set(next, source);
        return next;
    }
}
