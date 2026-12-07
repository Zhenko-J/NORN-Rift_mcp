// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Lease;

namespace Rift.Core.Protocol.Ops;

/// <summary>
/// <c>op: lease</c> (ADR-004): acquire or renew the single-client lease, or with <c>release: true</c> end it when the caller
/// holds it (a client that quits). <c>client.pid</c> is the caller's process, so that a lease whose holder exited can be
/// taken at once. Runs on the pipe thread.
/// </summary>
public sealed class LeaseOp : IOperationHandler
{
    private readonly LeaseManager _lease;

    public LeaseOp(LeaseManager lease)
    {
        _lease = lease;
    }

    public string Op => "lease";

    public bool NeedsApiThread => false;

    public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        string? clientId = request.Args?["client_id"]?.GetValue<string>();
        if (string.IsNullOrEmpty(clientId))
        {
            throw new OperationException(ErrorCodes.BadRequest, "lease: client_id is required");
        }
        if (request.Args?["release"] is JsonValue release && release.TryGetValue(out bool releaseIt) && releaseIt)
        {
            return new JsonObject { ["released"] = _lease.Release(clientId) };
        }
        JsonNode? client = request.Args?["client"];
        var candidate = new LeaseHolder(clientId, client?["name"]?.GetValue<string>() ?? "unknown", client?["version"]?.GetValue<string>() ?? "?", DateTimeOffset.UtcNow,
            Pid(client));
        LeaseResult result = _lease.Acquire(candidate);
        if (!result.Granted)
        {
            throw new OperationException(ErrorCodes.LeaseHeld, "held by " + result.Holder!.Name,
                new JsonObject { ["holder"] = ToJson(result.Holder), ["retry_after_s"] = _lease.RetryAfterSeconds(result.Until) }, refused: true);
        }
        return new JsonObject { ["lease_until_utc"] = result.Until!.Value.ToString("O"), ["holder"] = ToJson(result.Holder!) };
    }

    /// <summary>The <c>pid</c> a client declared in <paramref name="client"/>: a positive integer, null otherwise.</summary>
    public static int? Pid(JsonNode? client) =>
        client?["pid"] is JsonValue value && value.TryGetValue(out int pid) && pid > 0 ? pid : null;

    public static JsonObject ToJson(LeaseHolder holder) => new()
    {
        ["client_id"] = holder.ClientId,
        ["name"] = holder.Name,
        ["version"] = holder.Version,
        ["since_utc"] = holder.Since.ToString("O"),
        ["pid"] = holder.Pid,
    };
}
