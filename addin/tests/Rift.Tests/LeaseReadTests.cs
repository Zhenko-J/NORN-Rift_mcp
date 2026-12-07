// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Core.Control;
using Rift.Core.Jobs;
using Rift.Core.Lease;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Core.Protocol.Ops;

namespace Rift.Tests;

/// <summary>
/// ADR-004 revision 2026-12-07 (RIFT-JOR-01, -02): a request that only reads is admitted whoever holds the lease, takes and
/// renews nothing for a client that is not the holder; anything else is still refused <c>LEASE_HELD</c>, now with
/// <c>retry_after_s</c>; a pause still refuses reads.
/// </summary>
public sealed class LeaseReadTests
{
    private static readonly DateTimeOffset T0 = new(2026, 12, 7, 12, 0, 0, TimeSpan.Zero);

    private sealed class Handler : IOperationHandler
    {
        private readonly bool _reads;

        public Handler(string op, bool reads)
        {
            Op = op;
            _reads = reads;
        }

        public string Op { get; }

        public bool NeedsApiThread => false;

        public int Runs { get; private set; }

        public bool ReadsOnly(RequestEnvelope request) => _reads;

        public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
        {
            Runs++;
            return new JsonObject { ["ran"] = Op };
        }
    }

    private sealed class NoRunner : IJobRunner
    {
        public void Enqueue(Job job) => throw new InvalidOperationException("no job expected");

        public string? BusyReason() => null;
    }

    private sealed class Clock
    {
        public DateTimeOffset Now { get; set; } = T0;
    }

    private static (RequestRouter Router, LeaseManager Lease, Handler Read, Handler Write, PauseGate Pause, ModeGate Modes, Clock Clock) Build()
    {
        var clock = new Clock();
        var lease = new LeaseManager(TimeSpan.FromSeconds(60), () => clock.Now);
        var jobs = new JobTable(TimeSpan.FromMinutes(1));
        var pause = new PauseGate(lease, jobs);
        var modes = new ModeGate();
        var read = new Handler("read", true);
        var write = new Handler("write", false);
        var router = new RequestRouter(new IOperationHandler[] { read, write, new LeaseOp(lease) }, jobs, new NoRunner(),
            () => new TargetInfo(42, 1, null), FileLog.Null, lease: lease, pause: pause, modes: modes);
        return (router, lease, read, write, pause, modes, clock);
    }

    private static ResponseEnvelope Send(RequestRouter router, string op, string session, string? mode = null) =>
        router.Handle(Encoding.UTF8.GetBytes("{\"v\":\"2.0\",\"id\":\"x\",\"op\":\"" + op + "\",\"client\":{\"session_id\":\"" + session
            + "\",\"name\":\"" + session + "\"" + (mode is null ? string.Empty : ",\"mode\":\"" + mode + "\"") + "}}"), CancellationToken.None);

    [Fact]
    public void A_second_client_reads_while_the_first_holds_the_lease()
    {
        var (router, lease, read, _, _, _, clock) = Build();
        Assert.Equal("ok", Send(router, "write", "claude").Status);
        DateTimeOffset? until = lease.Until;

        clock.Now = T0.AddSeconds(20);
        ResponseEnvelope r = Send(router, "read", "jor");

        Assert.Equal("ok", r.Status);
        Assert.Equal(1, read.Runs);
        Assert.Equal("claude", lease.Holder!.ClientId);
        Assert.Equal(until, lease.Until);
    }

    [Fact]
    public void A_second_client_that_writes_is_refused_with_the_holder_and_a_retry_delay()
    {
        var (router, _, _, write, _, _, clock) = Build();
        Send(router, "write", "claude");
        clock.Now = T0.AddSeconds(15);

        ResponseEnvelope r = Send(router, "write", "jor");

        Assert.Equal("refused", r.Status);
        Assert.Equal(ErrorCodes.LeaseHeld, r.Error!.Code);
        Assert.Equal("claude", r.Result!["holder"]!["name"]!.GetValue<string>());
        Assert.False(string.IsNullOrEmpty(r.Result["holder"]!["since_utc"]!.GetValue<string>()));
        Assert.Equal(45, r.Result["retry_after_s"]!.GetValue<int>());
        Assert.Equal(1, write.Runs);
    }

    [Fact]
    public void The_lease_op_refusal_carries_the_retry_delay_too()
    {
        var (router, _, _, _, _, _, clock) = Build();
        Send(router, "write", "claude");
        clock.Now = T0.AddSeconds(59.5);

        ResponseEnvelope r = router.Handle(Encoding.UTF8.GetBytes(
            "{\"v\":\"2.0\",\"id\":\"l\",\"op\":\"lease\",\"args\":{\"client_id\":\"jor\",\"client\":{\"name\":\"jor\"}}}"), CancellationToken.None);

        Assert.Equal(ErrorCodes.LeaseHeld, r.Error!.Code);
        Assert.Equal(1, r.Result!["retry_after_s"]!.GetValue<int>());
    }

    [Fact]
    public void A_read_takes_no_free_lease_and_the_holders_read_renews_it()
    {
        var (router, lease, _, _, _, _, clock) = Build();
        Assert.Equal("ok", Send(router, "read", "jor").Status);
        Assert.Null(lease.Holder);

        Send(router, "write", "claude");
        clock.Now = T0.AddSeconds(30);
        Send(router, "read", "claude");
        Assert.Equal(T0.AddSeconds(90), lease.Until);
    }

    [Fact]
    public void A_reader_without_a_mode_is_not_refused_mode_changed()
    {
        var (router, _, _, _, _, modes, _) = Build();
        modes.Set(WorkMode.Heimdall, "Revit");
        Send(router, "write", "claude", WorkMode.Heimdall);

        Assert.Equal("ok", Send(router, "read", "jor").Status);
        Assert.Equal(ErrorCodes.LeaseHeld, Send(router, "write", "jor").Error!.Code);
    }

    [Fact]
    public void A_pause_refuses_reads_as_before()
    {
        var (router, _, read, _, pause, _, _) = Build();
        Send(router, "write", "claude");
        pause.Pause("user");

        ResponseEnvelope r = Send(router, "read", "jor");

        Assert.Equal(ErrorCodes.Paused, r.Error!.Code);
        Assert.Equal(0, read.Runs);
    }

    [Fact]
    public void Only_read_typed_tools_read()
    {
        var op = new Rift.Scripting.Tools.TypedToolOp(Rift.Scripting.Tools.TypedToolCatalog.Default, null!);
        var request = new RequestEnvelope("2.1", "t", "tool", 30, null, null, new JsonObject());
        Assert.True(op.ReadsOnly("list_rooms", request));
        Assert.True(op.ReadsOnly("get_room_boundaries", request));
        Assert.True(op.ReadsOnly("list_levels", request));
        Assert.False(op.ReadsOnly("create_wall", request));
        Assert.False(op.ReadsOnly(Rift.Scripting.Tools.TypedToolOp.BatchName, request));
        Assert.False(op.ReadsOnly("no_such_tool", request));
    }

    [Fact]
    public void Polling_a_job_reads_and_cancelling_one_does_not()
    {
        var op = new JobOp(new JobTable(TimeSpan.FromMinutes(1)));
        static RequestEnvelope Req(string args) => RequestRouter.TryParse(Encoding.UTF8.GetBytes("{\"v\":\"2.0\",\"op\":\"job\",\"args\":" + args + "}"), out _)!;

        Assert.True(op.ReadsOnly(Req("{\"job_id\":\"j\",\"wait_s\":5}")));
        Assert.True(op.ReadsOnly(Req("{\"list\":true}")));
        Assert.False(op.ReadsOnly(Req("{\"job_id\":\"j\",\"cancel\":true}")));
    }
}
