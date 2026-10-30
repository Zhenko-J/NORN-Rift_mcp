// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Control;

namespace Rift.Core.Protocol.Ops;

/// <summary>
/// <c>op: mode</c> {mode: heimdall|loki}: the working mode the user chose in the chat (<c>choose_mode</c>), set on the add-in
/// so that the ribbon switch and the chat share one mode (ADR-037, revision 2026-10-30). Answers {mode, label, source}.
/// </summary>
public sealed class ModeOp : IOperationHandler
{
    private readonly ModeGate _modes;

    public ModeOp(ModeGate modes)
    {
        _modes = modes;
    }

    public string Op => "mode";

    public bool NeedsApiThread => false;

    public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        string? mode = request.Args?["mode"] is JsonValue v && v.TryGetValue(out string? s) ? WorkMode.Parse(s) : null;
        if (mode is null)
        {
            throw new OperationException(ErrorCodes.BadRequest, "mode must be heimdall or loki", refused: true);
        }
        string source = request.Client is JsonObject c && c["name"] is JsonValue n && n.TryGetValue(out string? name) && !string.IsNullOrWhiteSpace(name)
            ? name
            : "chat";
        _modes.Set(mode, source);
        return new JsonObject { ["mode"] = _modes.Mode, ["label"] = WorkMode.Label(_modes.Mode), ["source"] = _modes.Source };
    }
}
