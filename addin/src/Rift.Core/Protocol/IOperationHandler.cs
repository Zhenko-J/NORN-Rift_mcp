// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Text.Json.Nodes;
using System.Threading;

namespace Rift.Core.Protocol;

/// <summary>
/// One handler per <c>op</c>. <see cref="NeedsApiThread"/> decides whether the router runs it on the pipe thread
/// (lease, job, compile) or queues it as a job for the Revit API thread (context, run, tool).
/// </summary>
public interface IOperationHandler
{
    string Op { get; }

    bool NeedsApiThread { get; }

    /// <summary>
    /// ADR-043, domain see: whether this request needs the API thread; <see cref="NeedsApiThread"/> unless the handler
    /// knows better per request (<c>op: tool</c> names <c>dialog.*</c> run on the pipe thread, because a modal dialog
    /// blocks the API thread they are about).
    /// </summary>
    bool NeedsApiThreadFor(RequestEnvelope request) => NeedsApiThread;

    /// <summary>Returns the <c>result</c> node. Throws <see cref="OperationException"/> for a protocol-level error or refusal.</summary>
    JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation);

    /// <summary>
    /// Whether this request may change the document (ADR-039): AutoCAD runs only such jobs in its command context, which
    /// gives each of them an undo entry; reads run in the application context. True unless the handler knows better;
    /// Revit ignores it.
    /// </summary>
    bool MayWrite(RequestEnvelope request) => true;

    /// <summary>
    /// ADR-004 revision 2026-12-07: whether this request only reads, so that the lease admits it whoever holds the lease
    /// (it renews the holder's lease and never takes one). False unless the handler knows better: unlike
    /// <see cref="MayWrite"/>, which AutoCAD alone reads, a true answer here lets a second client through, so only a
    /// handler whose request cannot change a document, a file, the session or a job of another client says true.
    /// </summary>
    bool ReadsOnly(RequestEnvelope request) => false;
}

/// <summary>An error or a refusal with a protocol code; the router turns it into the response envelope.</summary>
public sealed class OperationException : Exception
{
    public OperationException(string code, string? message = null, JsonNode? details = null, bool refused = false)
        : base(message ?? code)
    {
        Code = code;
        Details = details;
        Refused = refused;
    }

    public string Code { get; }

    public JsonNode? Details { get; }

    public bool Refused { get; }
}
