// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Json;
using Rift.Core.Protocol;

namespace Rift.Scripting.Runs;

/// <summary>A family of fixed tools behind <c>op: tool</c>, chosen by the prefix of <c>args.name</c> (<c>audit.</c>, <c>history.</c>).</summary>
public interface IToolHandler
{
    string Prefix { get; }

    /// <summary>Every tool name the handler serves, for the refusal message.</summary>
    IEnumerable<string> Names { get; }

    /// <summary>Whether this handler serves <paramref name="name"/> (by default: the name starts with <see cref="Prefix"/>).</summary>
    bool Serves(string name) => name.StartsWith(Prefix, StringComparison.Ordinal);

    JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation);

    /// <summary>Whether tool <paramref name="name"/> may change the document (ADR-039); true unless the handler knows better.</summary>
    bool MayWrite(string name, RequestEnvelope request) => true;

    /// <summary>Whether tool <paramref name="name"/> only reads (ADR-004 revision 2026-12-07: admitted without the lease); false unless the handler knows better.</summary>
    bool ReadsOnly(string name, RequestEnvelope request) => false;

    /// <summary>
    /// ADR-043, domain see: whether tool <paramref name="name"/> runs as a job on the API thread (true unless the handler
    /// knows better). False only for a tool that never touches the Revit API and must answer while the API thread is
    /// blocked, such as reading or answering the modal dialog that blocks it.
    /// </summary>
    bool NeedsApiThread(string name) => true;
}

/// <summary>
/// <c>op: tool</c> (M2): routes <c>args.name</c> to the handler whose prefix matches; an unknown name is refused with the
/// list of every tool served. Runs on the API thread (every family reads at least the active document).
/// </summary>
public sealed class ToolOp : IOperationHandler
{
    private readonly IReadOnlyList<IToolHandler> _handlers;

    public ToolOp(IEnumerable<IToolHandler> handlers)
    {
        ArgumentNullException.ThrowIfNull(handlers);
        _handlers = handlers.ToArray();
    }

    public string Op => "tool";

    public bool NeedsApiThread => true;

    /// <summary>The serving handler's answer (ADR-043, domain see); an unknown name goes to the API thread as before.</summary>
    public bool NeedsApiThreadFor(RequestEnvelope request)
    {
        string name = NameOf(request);
        IToolHandler? handler = _handlers.FirstOrDefault(h => h.Serves(name));
        return handler is null || handler.NeedsApiThread(name);
    }

    public IEnumerable<string> Names => _handlers.SelectMany(h => h.Names);

    /// <summary>The serving handler's answer; an unknown name is refused before it runs, so it writes nothing.</summary>
    public bool MayWrite(RequestEnvelope request)
    {
        string name = NameOf(request);
        IToolHandler? handler = _handlers.FirstOrDefault(h => h.Serves(name));
        return handler is not null && handler.MayWrite(name, request);
    }

    /// <summary>The serving handler's answer; an unknown name is not a read (it is refused after the lease, as before).</summary>
    public bool ReadsOnly(RequestEnvelope request)
    {
        string name = NameOf(request);
        IToolHandler? handler = _handlers.FirstOrDefault(h => h.Serves(name));
        return handler is not null && handler.ReadsOnly(name, request);
    }

    private static string NameOf(RequestEnvelope request) =>
        request.Args?["name"] is JsonValue v && v.TryGetValue(out string? s) ? s : string.Empty;

    public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        string name = NameOf(request);
        foreach (IToolHandler handler in _handlers)
        {
            if (handler.Serves(name))
            {
                return handler.Execute(name, request, progress, cancellation);
            }
        }
        throw new OperationException(ErrorCodes.BadRequest, "tool " + Sanitizer.Sanitize(name, 64) + " is not available in this build (available: "
            + string.Join(", ", Names) + ")", refused: true);
    }
}
