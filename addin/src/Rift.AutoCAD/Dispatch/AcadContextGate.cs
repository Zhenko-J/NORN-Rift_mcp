// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Protocol;
using Rift.Scripting.AutoCad;

namespace Rift.AutoCAD.Dispatch;

/// <summary>
/// ADR-044: an operation of the AutoCAD router whose jobs enter AutoCAD's command context only when they may write and are
/// not an explicit dry run (<see cref="AcadRunContext"/>). In the command context every job is an <c>EXECUTEFUNCTION</c>
/// command with its own undo entry, even when it changes nothing (ADR-039 evidence): a dry run there would leave an empty
/// undo entry in the user's drawing for every change dry-run in Heimdall. A dry run runs in the application context under
/// the same write guard (the drawing locked, the transaction aborted); keeping the same change runs in the command context.
/// </summary>
internal sealed class AcadContextGate : IOperationHandler
{
    private readonly IOperationHandler _inner;

    public AcadContextGate(IOperationHandler inner) => _inner = inner;

    public string Op => _inner.Op;

    public bool NeedsApiThread => _inner.NeedsApiThread;

    /// <summary>For the AutoCAD dispatcher, "may write" means "runs as a command" (one undo entry).</summary>
    public bool MayWrite(RequestEnvelope request) =>
        AcadRunContext.InCommandContext(_inner.MayWrite(request), request.Args as JsonObject);

    public bool ReadsOnly(RequestEnvelope request) => _inner.ReadsOnly(request);

    public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation) =>
        _inner.Execute(request, progress, cancellation);
}
