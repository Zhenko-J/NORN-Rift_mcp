// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.AutoCAD.Ops;

/// <summary>
/// ADR-044, domain autocad: <c>history.list</c> and <c>history.record</c> in AutoCAD — the change receipts of the active
/// drawing and the reason attached to one, read from and written to the same per-document history as Revit's
/// (<see cref="HistoryOp"/>, keyed by the drawing's path or title). Neither touches the drawing: application context.
/// </summary>
[DiscoveredToolHandler]
internal sealed class AcadHistoryOp : IToolHandler
{
    private readonly AcadToolServices _services;

    public AcadHistoryOp(AcadToolServices services) => _services = services;

    public string Prefix => "history.";

    public IEnumerable<string> Names => new[] { HistoryOp.List, HistoryOp.Record };

    /// <summary>Reads or appends a line of RIFT's history file: never a command, never an undo entry.</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        var inner = new HistoryOp(
            _services.Journal ?? throw new OperationException(ErrorCodes.Internal, "the run journal could not be opened: no history", refused: true),
            _services.RunHost);
        return inner.Execute(name, request, progress, cancellation);
    }
}
