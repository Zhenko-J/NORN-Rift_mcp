// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Activity;
using Rift.Core.Control;
using Rift.Core.Jobs;
using Rift.Core.Json;
using Rift.Core.Lease;
using Rift.Core.Logging;
using Rift.Core.Protocol.Ops;
using Rift.Core.Transport;

namespace Rift.Core.Protocol;

/// <summary>Where the pipe thread hands a job to the Revit API thread (ADR-008/025). Implemented by the Revit dispatcher and by test fakes.</summary>
public interface IJobRunner
{
    /// <summary>Queues the job. Throws <see cref="OperationException"/> (LISTENER_DEAD) when the event handler is unusable.</summary>
    void Enqueue(Job job);

    /// <summary>Why Revit did not start a job in time (modal dialog title…), or null when unknown.</summary>
    string? BusyReason();
}

/// <summary>
/// Decodes the envelope, picks the operation handler, runs it on the pipe thread or as a job on the API thread,
/// and builds the response envelope. Never throws towards the listener.
/// </summary>
public sealed class RequestRouter : IRequestHandler
{
    private readonly Dictionary<string, IOperationHandler> _handlers = new(StringComparer.Ordinal);
    private readonly JobTable _jobs;
    private readonly IJobRunner _apiThread;
    private readonly Func<TargetInfo> _target;
    private readonly FileLog _log;
    private readonly TimeSpan _startTimeout;
    private readonly TimeSpan _defaultTimeout;
    private readonly LeaseManager? _lease;
    private readonly PauseGate? _pause;
    private readonly string _busyCode;
    private readonly string _hostName;
    private readonly object _modeGate = new();
    private string? _modeClient;
    private string? _mode;
    private readonly ModeGate? _modes;

    /// <summary>
    /// ADR-037: raised when an admitted client declares a working mode it had not declared before (client name, mode);
    /// the host logs it and shows it on the activity card. Never raised for a request without a mode.
    /// </summary>
    public event Action<string, string>? ModeDeclared;

    /// <summary>The working mode the last admitted client declared, or null (no client, or no mode yet).</summary>
    public string? CurrentMode
    {
        get
        {
            lock (_modeGate)
            {
                return _mode;
            }
        }
    }

    /// <param name="lease">When given, every op other than <c>lease</c> is admitted by the lease (ADR-004): renewed for its holder,
    /// refused with <c>LEASE_HELD</c> for any other client while the lease is live.</param>
    /// <param name="pause">When given and paused (ADR-029 §2), every authenticated request is refused with <c>PAUSED</c> before
    /// the handler lookup and the lease: no handler runs, no lease is taken, no job is created.</param>
    /// <param name="busyCode">The code of a job that did not start in time: <c>REVIT_BUSY</c>, or <c>ACAD_BUSY</c> in AutoCAD (ADR-038).</param>
    /// <param name="hostName">The host named in the default busy sentence.</param>
    public RequestRouter(IEnumerable<IOperationHandler> handlers, JobTable jobs, IJobRunner apiThread, Func<TargetInfo> target, FileLog log,
        TimeSpan? startTimeout = null, TimeSpan? defaultTimeout = null, LeaseManager? lease = null, PauseGate? pause = null,
        string busyCode = ErrorCodes.RevitBusy, string hostName = "Revit", ModeGate? modes = null)
    {
        _modes = modes;
        _busyCode = busyCode;
        _hostName = hostName;
        foreach (IOperationHandler h in handlers)
        {
            _handlers[h.Op] = h;
        }
        _jobs = jobs;
        _apiThread = apiThread;
        _target = target;
        _log = log;
        _startTimeout = startTimeout ?? TimeSpan.FromSeconds(30);
        _defaultTimeout = defaultTimeout ?? TimeSpan.FromSeconds(60);
        _lease = lease;
        _pause = pause;
    }

    /// <summary>
    /// Raised after every handled request with (label, status, error code or null, error message or null). The label is the
    /// MCP tool name sent by the server in <c>client.tool</c>, or the protocol op when absent. Used by the activity card.
    /// </summary>
    public event Action<string, string, string?, string?>? Completed;

    /// <summary>
    /// The same requests as one <see cref="RequestRecord"/> each for the session's activity (History, UI gate 3): a request
    /// that became a job is recorded once as <c>accepted</c> and again, with the same key, when the job finishes.
    /// Not raised for <c>op: job</c> (polling). Never raised under a lock.
    /// </summary>
    public event Action<RequestRecord>? Recorded;

    private long _sequence;

    /// <summary>The MCP tool name carried in <c>client.tool</c>, or the op when the client did not send one.</summary>
    public static string LabelOf(RequestEnvelope request)
    {
        if (request.Client is System.Text.Json.Nodes.JsonObject client
            && client["tool"] is JsonValue value
            && value.TryGetValue(out string? tool)
            && !string.IsNullOrWhiteSpace(tool))
        {
            return tool.Length <= 64 ? tool : tool[..64];
        }
        return request.Op;
    }

    /// <summary>Ops that only describe the session or wait on a job: they go through with the add-in's mode.</summary>
    private static readonly HashSet<string> s_modeFree = new(StringComparer.Ordinal) { "context", "job", "lease", "compile", "mode" };

    /// <summary>
    /// ADR-037 revision 2026-10-30: the add-in holds the mode. A request whose mode differs is refused with <c>MODE_CHANGED</c>
    /// (its target tells the server the current one), unless it only describes the session; a first declared mode is
    /// adopted only from a request that holds the write lease, never from a read (R7: a second client, or a read, cannot
    /// set the mode of the add-in). The request then carries the add-in's mode, which every handler reads.
    /// </summary>
    /// <param name="holder">Whether the requester holds the write lease (true when the router has no lease).</param>
    private ResponseEnvelope? ApplyMode(ref RequestEnvelope request, Stopwatch sw, bool readsOnly, bool holder)
    {
        string? declared = WorkMode.Of(request);
        string? held = _modes!.Mode;
        if (held is null)
        {
            if (declared is null || string.Equals(request.Op, "mode", StringComparison.Ordinal))
            {
                return null;
            }
            if (!readsOnly && holder)
            {
                _modes.Set(declared, ClientString(request, "name") ?? "chat");
            }
            else if (!holder)
            {
                // Served in the mode in force (none): a reader's own mode is never applied for it.
                JsonObject client = request.Client is JsonObject c ? (JsonObject)c.DeepClone() : new JsonObject();
                client.Remove("mode");
                request = request with { Client = client };
            }
            return null;
        }
        // A read changes nothing whatever the mode: a reader that never chose one (a second client) is not refused.
        if (!string.Equals(declared, held, StringComparison.Ordinal) && !s_modeFree.Contains(request.Op) && !readsOnly)
        {
            return ResponseEnvelope.Refuse(request.Id, ErrorCodes.ModeChanged,
                "the working mode is " + WorkMode.Label(held) + " (set by " + (_modes.Source ?? "?") + "): call again; ask the user before switching back",
                new JsonObject { ["mode"] = held }, SafeTarget(), sw.ElapsedMilliseconds);
        }
        if (!string.Equals(request.Op, "mode", StringComparison.Ordinal) && !string.Equals(declared, held, StringComparison.Ordinal))
        {
            JsonObject client = request.Client is JsonObject c ? (JsonObject)c.DeepClone() : new JsonObject();
            client["mode"] = held;
            request = request with { Client = client };
        }
        return null;
    }

    private void NoteMode(RequestEnvelope request)
    {
        string? client = ClientString(request, "session_id");
        string? mode = Control.WorkMode.Of(request);
        bool declared;
        lock (_modeGate)
        {
            declared = mode is not null && (!string.Equals(client, _modeClient, StringComparison.Ordinal) || !string.Equals(mode, _mode, StringComparison.Ordinal));
            if (!string.Equals(client, _modeClient, StringComparison.Ordinal) || mode is not null)
            {
                _modeClient = client;
                _mode = mode;
            }
        }
        if (declared)
        {
            ModeDeclared?.Invoke(ClientString(request, "name") ?? "assistant", mode!);
        }
    }

    private static string? ClientString(RequestEnvelope request, string name) =>
        request.Client is JsonObject client && client[name] is JsonValue value && value.TryGetValue(out string? s) && !string.IsNullOrWhiteSpace(s)
            ? (s.Length <= 128 ? s : s[..128])
            : null;

    public static RequestEnvelope? TryParse(ReadOnlySpan<byte> body, out string? errorCode)
    {
        errorCode = null;
        RequestEnvelope? req;
        try
        {
            req = JsonCodec.Deserialize<RequestEnvelope>(body);
        }
        catch (System.Text.Json.JsonException)
        {
            errorCode = ErrorCodes.BadRequest;
            return null;
        }
        if (req is null || string.IsNullOrEmpty(req.Op) || string.IsNullOrEmpty(req.V))
        {
            errorCode = ErrorCodes.BadRequest;
            return null;
        }
        if (!SameMajor(req.V, ProtocolVersion.Current))
        {
            errorCode = ErrorCodes.ProtocolMismatch;
            return null;
        }
        return req;
    }

    public ResponseEnvelope Handle(ReadOnlySpan<byte> body, CancellationToken cancellation)
    {
        var sw = Stopwatch.StartNew();
        RequestEnvelope? request = TryParse(body, out string? code);
        if (request is null)
        {
            return ResponseEnvelope.Fail(null, code!, null, SafeTarget(), sw.ElapsedMilliseconds);
        }
        ResponseEnvelope response = Handle(request, sw, cancellation);
        string label = LabelOf(request);
        // M8: the client polls a long job every couple of seconds; a poll that finds it still running carries no news.
        if (!IsQuietPoll(request, response))
        {
            Completed?.Invoke(label, response.Status, response.Error?.Code, response.Error?.Message);
        }
        if (!string.Equals(request.Op, "job", StringComparison.Ordinal))
        {
            string key = response.Status == ResponseEnvelope.Accepted && response.Result?["job_id"] is JsonValue id && id.TryGetValue(out string? jobId)
                ? jobId
                : "r" + Interlocked.Increment(ref _sequence).ToString(System.Globalization.CultureInfo.InvariantCulture);
            Record(key, label, response);
        }
        return response;
    }

    /// <summary>An <c>op: job</c> answered without news: the job still queued or running, or the list of jobs.</summary>
    public static bool IsQuietPoll(RequestEnvelope request, ResponseEnvelope response)
    {
        ArgumentNullException.ThrowIfNull(request);
        ArgumentNullException.ThrowIfNull(response);
        if (!string.Equals(request.Op, "job", StringComparison.Ordinal) || response.Error is not null)
        {
            return false;
        }
        if (request.Args?["list"] is JsonValue l && l.TryGetValue(out bool list) && list)
        {
            return true;
        }
        if (request.Args?["cancel"] is JsonValue c && c.TryGetValue(out bool cancel) && cancel)
        {
            return false;
        }
        return response.Result?["state"] is JsonValue s && s.TryGetValue(out string? state) && state is "queued" or "running";
    }

    private void Record(string key, string label, ResponseEnvelope response)
    {
        try
        {
            Recorded?.Invoke(new RequestRecord(key, DateTimeOffset.UtcNow, label, response.Status, response.Error?.Code, response.Error?.Message,
                response.ElapsedMs, response.Result?["outcome"] is JsonValue o && o.TryGetValue(out string? outcome) ? outcome : null,
                ChangeSummary.From(response.Result)));
        }
        catch (Exception ex)
        {
            // The activity log is a convenience: it must never cost the client its answer.
            _log.Write("activity record failed: " + ex.Message);
        }
    }

    private ResponseEnvelope Handle(RequestEnvelope request, Stopwatch sw, CancellationToken cancellation)
    {
        if (_pause is not null && _pause.State is { State: ServerState.Paused } paused)
        {
            return Paused(request.Id, paused, sw.ElapsedMilliseconds);
        }
        if (!_handlers.TryGetValue(request.Op, out IOperationHandler? handler))
        {
            return ResponseEnvelope.Fail(request.Id, ErrorCodes.BadRequest, "unknown op: " + request.Op, SafeTarget(), sw.ElapsedMilliseconds);
        }
        bool readsOnly = ReadsOnly(handler, request);
        bool holder = true;
        if (_lease is not null && !string.Equals(request.Op, "lease", StringComparison.Ordinal))
        {
            string? session = ClientString(request, "session_id");
            if (readsOnly)
            {
                // ADR-004 revision 2026-12-07: a read goes through whoever holds the lease; only the holder's renews it.
                LeaseResult read = _lease.AdmitRead(session);
                holder = read.Holder is { } h && string.Equals(h.ClientId, session, StringComparison.Ordinal);
                if (_modes is null && holder)
                {
                    NoteMode(request);
                }
            }
            else
            {
                LeaseResult admitted = _lease.Admit(session, ClientString(request, "name"), ClientString(request, "version"), LeaseOp.Pid(request.Client));
                if (!admitted.Granted)
                {
                    return LeaseHeld(request.Id, admitted, sw.ElapsedMilliseconds);
                }
                // A request without a client id is admitted only while nobody holds the lease, and takes none.
                holder = !string.IsNullOrEmpty(session);
                if (_modes is null)
                {
                    NoteMode(request);
                }
            }
        }
        if (_modes is not null)
        {
            ResponseEnvelope? changed = ApplyMode(ref request, sw, readsOnly, holder);
            if (changed is not null)
            {
                return changed;
            }
        }
        try
        {
            if (!handler.NeedsApiThreadFor(request))
            {
                JsonNode? result = handler.Execute(request, new Progress<(int, string)>(), cancellation);
                return new ResponseEnvelope(ProtocolVersion.Current, request.Id, ResponseEnvelope.Ok, SafeTarget(), result, null, sw.ElapsedMilliseconds);
            }
            if (_pause is not null && _pause.State is { State: ServerState.Paused } pausedSince)
            {
                // Paused between the gate and here: no job is created.
                return Paused(request.Id, pausedSince, sw.ElapsedMilliseconds);
            }
            Job job = _jobs.Create(request.Op, (progress, ct) => handler.Execute(request, progress, ct), handler.MayWrite(request), LabelOf(request),
                LeaseOp.Pid(request.Client));
            _apiThread.Enqueue(job);
            if (!job.WaitStarted(_startTimeout))
            {
                string reason = _apiThread.BusyReason() ?? _hostName + " did not start the job in time";
                // A job the client is told failed must never run later behind its back: cancel it unless it just started.
                if (JobTable.TryCancelBeforeStart(job, new ErrorInfo(_busyCode, null, reason)))
                {
                    return ResponseEnvelope.Fail(request.Id, _busyCode, reason, SafeTarget(), sw.ElapsedMilliseconds,
                        new JsonObject { ["busy_reason"] = reason, ["job_id"] = job.Id, ["cancelled"] = true });
                }
            }
            TimeSpan timeout = request.TimeoutS > 0 ? TimeSpan.FromSeconds(request.TimeoutS) : _defaultTimeout;
            if (!job.WaitFinished(timeout))
            {
                // History gets the final line when the job ends, even if the client never polls it.
                string label = LabelOf(request);
                int recorded = 0;
                void Final(Job j)
                {
                    if (Interlocked.Exchange(ref recorded, 1) == 0)
                    {
                        long ms = (long)((j.FinishedUtc ?? DateTimeOffset.UtcNow) - j.QueuedUtc).TotalMilliseconds;
                        Record(j.Id, label, FromJob(request.Id, j, ms));
                    }
                }
                job.Finished += Final;
                if (job.State == JobState.Done)
                {
                    Final(job);
                }
                var accepted = new JsonObject { ["job_id"] = job.Id, ["progress"] = job.Progress.Percent, ["message"] = job.Progress.Message };
                return new ResponseEnvelope(ProtocolVersion.Current, request.Id, ResponseEnvelope.Accepted, SafeTarget(), accepted, null, sw.ElapsedMilliseconds);
            }
            return FromJob(request.Id, job, sw.ElapsedMilliseconds);
        }
        catch (OperationException ex)
        {
            return ex.Refused
                ? ResponseEnvelope.Refuse(request.Id, ex.Code, ex.Message, ex.Details, SafeTarget(), sw.ElapsedMilliseconds)
                : ResponseEnvelope.Fail(request.Id, ex.Code, ex.Message, SafeTarget(), sw.ElapsedMilliseconds, ex.Details);
        }
        catch (Exception ex)
        {
            _log.Write("router: " + request.Op + " failed: " + ex);
            return ResponseEnvelope.Fail(request.Id, ErrorCodes.Internal, ex.GetType().Name + ": " + ex.Message, SafeTarget(), sw.ElapsedMilliseconds);
        }
    }

    /// <summary>Whether the handler says this request only reads; a handler that cannot tell is not trusted with it.</summary>
    private bool ReadsOnly(IOperationHandler handler, RequestEnvelope request)
    {
        try
        {
            return handler.ReadsOnly(request);
        }
        catch (Exception ex)
        {
            _log.Write("router: ReadsOnly of " + request.Op + " failed: " + ex.Message);
            return false;
        }
    }

    /// <summary><c>LEASE_HELD</c> with the holder and <c>retry_after_s</c>, the seconds before its lease ends unless renewed (RIFT-JOR-02).</summary>
    private ResponseEnvelope LeaseHeld(string? requestId, LeaseResult refused, long elapsedMs)
    {
        var details = new JsonObject { ["retry_after_s"] = _lease!.RetryAfterSeconds(refused.Until) };
        if (refused.Holder is not null)
        {
            details["holder"] = LeaseOp.ToJson(refused.Holder);
        }
        return ResponseEnvelope.Refuse(requestId, ErrorCodes.LeaseHeld, "held by " + (refused.Holder?.Name ?? "another client"), details, SafeTarget(), elapsedMs);
    }

    /// <summary>Builds the response of a finished (or still running) job; used by the <c>job</c> operation too.</summary>
    public ResponseEnvelope FromJob(string? requestId, Job job, long elapsedMs)
    {
        if (job.State != JobState.Done)
        {
            var running = new JsonObject { ["job_id"] = job.Id, ["progress"] = job.Progress.Percent, ["message"] = job.Progress.Message };
            return new ResponseEnvelope(ProtocolVersion.Current, requestId, ResponseEnvelope.Running, SafeTarget(), running, null, elapsedMs);
        }
        if (job.Error is not null)
        {
            return job.Refused
                ? ResponseEnvelope.Refuse(requestId, job.Error.Code, job.Error.Message, job.Details, SafeTarget(), elapsedMs)
                : new ResponseEnvelope(ProtocolVersion.Current, requestId, ResponseEnvelope.ErrorStatus, SafeTarget(), job.Details, job.Error, elapsedMs);
        }
        return new ResponseEnvelope(ProtocolVersion.Current, requestId, ResponseEnvelope.Ok, SafeTarget(), job.Result, null, elapsedMs);
    }

    private ResponseEnvelope Paused(string? requestId, PauseInfo paused, long elapsedMs)
    {
        var details = new JsonObject
        {
            ["paused_since_utc"] = paused.SinceUtc?.ToString("O", System.Globalization.CultureInfo.InvariantCulture),
        };
        return ResponseEnvelope.Refuse(requestId, ErrorCodes.Paused, PauseGate.Message, details, SafeTarget(), elapsedMs);
    }

    private TargetInfo? SafeTarget()
    {
        try
        {
            TargetInfo t = _target();
            return _modes is null ? t : t with { Mode = _modes.Mode };
        }
        catch (Exception ex)
        {
            _log.Write("target info failed: " + ex.Message);
            return null;
        }
    }

    private static bool SameMajor(string a, string b)
    {
        int ia = a.IndexOf('.', StringComparison.Ordinal);
        int ib = b.IndexOf('.', StringComparison.Ordinal);
        string ma = ia < 0 ? a : a[..ia];
        string mb = ib < 0 ? b : b[..ib];
        return string.Equals(ma, mb, StringComparison.Ordinal);
    }
}
