// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Core.Control;
using Rift.Core.Jobs;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Core.Protocol.Ops;

namespace Rift.Tests;

/// <summary>ADR-037 revision 2026-10-30: the add-in holds the working mode; the ribbon switch and the chat both set it.</summary>
public sealed class ModeGateTests
{
    /// <summary>A pipe-thread op that records the mode its request carried.</summary>
    private sealed class Echo : IOperationHandler
    {
        private readonly bool _reads;

        public Echo(string op, bool reads = false)
        {
            Op = op;
            _reads = reads;
        }

        public string Op { get; }

        public bool NeedsApiThread => false;

        public bool ReadsOnly(RequestEnvelope request) => _reads;

        public string? Seen { get; private set; }

        public JsonNode? Execute(RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
        {
            Seen = WorkMode.Of(request);
            return new JsonObject { ["mode"] = Seen };
        }
    }

    private sealed class NoRunner : IJobRunner
    {
        public void Enqueue(Job job) => throw new InvalidOperationException("no job expected");

        public string? BusyReason() => null;
    }

    private readonly ModeGate _modes = new();
    private readonly Echo _run = new("run");
    private readonly Echo _context = new("context");
    private readonly RequestRouter _router;

    public ModeGateTests()
    {
        _router = new RequestRouter(new IOperationHandler[] { _run, _context, new ModeOp(_modes) }, new JobTable(TimeSpan.FromMinutes(1)),
            new NoRunner(), () => new TargetInfo(1, 1, null), FileLog.Null, modes: _modes);
    }

    private ResponseEnvelope Send(string op, string? mode, JsonObject? args = null)
    {
        var body = new JsonObject
        {
            ["v"] = "2.0", ["id"] = "m", ["op"] = op, ["timeout_s"] = 10, ["args"] = args ?? new JsonObject(),
            ["client"] = new JsonObject { ["session_id"] = "s1", ["name"] = "claude", ["mode"] = mode },
        };
        return _router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    private static (RequestRouter Router, Echo Run, Echo Context) RouterOn(ModeGate modes)
    {
        var run = new Echo("run");
        var context = new Echo("context");
        var router = new RequestRouter(new IOperationHandler[] { run, context, new ModeOp(modes) }, new JobTable(TimeSpan.FromMinutes(1)),
            new NoRunner(), () => new TargetInfo(1, 1, null), FileLog.Null, modes: modes);
        return (router, run, context);
    }

    private static ResponseEnvelope SendTo(RequestRouter router, string op, string? mode)
    {
        var body = new JsonObject
        {
            ["v"] = "2.0", ["id"] = "m", ["op"] = op, ["timeout_s"] = 10, ["args"] = new JsonObject(),
            ["client"] = new JsonObject { ["session_id"] = "s1", ["name"] = "claude", ["mode"] = mode },
        };
        return router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    [Fact]
    public void A_gate_started_with_the_default_mode_holds_it_before_any_request()
    {
        // ADR-054: config.json's default_mode (Loki unless the user changed it) is in force from start-up.
        var modes = new ModeGate(WorkMode.Loki);
        Assert.Equal(WorkMode.Loki, modes.Mode);
        Assert.Equal(ModeGate.DefaultSource, modes.Source);
        (RequestRouter router, Echo run, Echo context) = RouterOn(modes);

        ResponseEnvelope read = SendTo(router, "context", null);
        Assert.Equal("ok", read.Status);
        Assert.Equal(WorkMode.Loki, context.Seen);
        Assert.Equal(WorkMode.Loki, read.Target!.Mode);

        Assert.Equal("ok", SendTo(router, "run", WorkMode.Loki).Status);
        Assert.Equal(WorkMode.Loki, run.Seen);
    }

    [Fact]
    public void A_change_that_declares_no_mode_is_told_the_default_one_and_does_not_run()
    {
        var modes = new ModeGate(WorkMode.Loki);
        (RequestRouter router, Echo run, _) = RouterOn(modes);

        ResponseEnvelope r = SendTo(router, "run", null);
        Assert.Equal(ResponseEnvelope.Refused, r.Status);
        Assert.Equal(ErrorCodes.ModeChanged, r.Error!.Code);
        Assert.Equal(WorkMode.Loki, r.Target!.Mode);
        Assert.Null(run.Seen);
    }

    [Fact]
    public void The_ribbon_switches_a_default_loki_to_heimdall_for_the_session()
    {
        var modes = new ModeGate(WorkMode.Loki);
        (RequestRouter router, Echo run, _) = RouterOn(modes);

        Assert.Equal(WorkMode.Heimdall, modes.Toggle("Revit"));
        Assert.Equal("Revit", modes.Source);
        Assert.Equal(ErrorCodes.ModeChanged, SendTo(router, "run", WorkMode.Loki).Error!.Code);
        Assert.Equal("ok", SendTo(router, "run", WorkMode.Heimdall).Status);
        Assert.Equal(WorkMode.Heimdall, run.Seen);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("ask")]
    [InlineData("odin")]
    public void A_gate_started_without_a_valid_default_holds_no_mode(string? written)
    {
        // default_mode "ask" reaches the gate as null: reads only until the user chooses (ADR-037).
        var modes = new ModeGate(written);
        Assert.Null(modes.Mode);
        Assert.Null(modes.Source);
    }

    [Fact]
    public void The_first_mode_a_client_declares_is_adopted()
    {
        ResponseEnvelope r = Send("run", WorkMode.Loki);
        Assert.Equal("ok", r.Status);
        Assert.Equal(WorkMode.Loki, _modes.Mode);
        Assert.Equal(WorkMode.Loki, r.Target!.Mode);
    }

    [Fact]
    public void After_a_switch_in_revit_a_request_in_the_old_mode_is_refused_and_told_the_new_one()
    {
        _modes.Set(WorkMode.Loki, "chat");
        _modes.Toggle("Revit");
        Assert.Equal(WorkMode.Heimdall, _modes.Mode);

        ResponseEnvelope r = Send("run", WorkMode.Loki);
        Assert.Equal(ResponseEnvelope.Refused, r.Status);
        Assert.Equal(ErrorCodes.ModeChanged, r.Error!.Code);
        Assert.Equal(WorkMode.Heimdall, r.Target!.Mode);
        Assert.Null(_run.Seen);

        Assert.Equal("ok", Send("run", WorkMode.Heimdall).Status);
        Assert.Equal(WorkMode.Heimdall, _run.Seen);
    }

    [Fact]
    public void A_context_request_goes_through_and_carries_the_mode_the_add_in_holds()
    {
        _modes.Set(WorkMode.Heimdall, "Revit");
        ResponseEnvelope r = Send("context", null);
        Assert.Equal("ok", r.Status);
        Assert.Equal(WorkMode.Heimdall, _context.Seen);
        Assert.Equal(WorkMode.Heimdall, r.Target!.Mode);
    }

    [Fact]
    public void The_chat_switches_the_mode_with_op_mode_whatever_the_add_in_held()
    {
        _modes.Set(WorkMode.Heimdall, "Revit");
        ResponseEnvelope r = Send("mode", WorkMode.Loki, new JsonObject { ["mode"] = WorkMode.Loki });
        Assert.Equal("ok", r.Status);
        Assert.Equal(WorkMode.Loki, _modes.Mode);
        Assert.Equal("claude", _modes.Source);
        Assert.Equal("ok", Send("run", WorkMode.Loki).Status);
    }

    [Fact]
    public void The_ribbon_switch_goes_from_no_mode_to_heimdall_then_alternates_and_says_who_set_it()
    {
        string? seen = null;
        _modes.Changed += (mode, source) => seen = mode + " by " + source;
        Assert.Equal(WorkMode.Heimdall, _modes.Toggle("Revit"));
        Assert.Equal("heimdall by Revit", seen);
        Assert.Equal(WorkMode.Loki, _modes.Toggle("Revit"));
        Assert.Equal(WorkMode.Heimdall, _modes.Toggle("Revit"));
        Assert.False(_modes.Set(WorkMode.Heimdall, "chat"));
    }

    // R7: the mode is adopted only from a request that holds the write lease, never from a read.

    private static ResponseEnvelope SendAs(RequestRouter router, string session, string op, string? mode, JsonObject? args = null)
    {
        var body = new JsonObject
        {
            ["v"] = "2.0", ["id"] = "m", ["op"] = op, ["timeout_s"] = 10, ["args"] = args ?? new JsonObject(),
            ["client"] = new JsonObject { ["session_id"] = session, ["name"] = session, ["mode"] = mode },
        };
        return router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    private (RequestRouter Router, ModeGate Modes, Echo Write, Echo Read) Leased()
    {
        var modes = new ModeGate();
        var write = new Echo("run");
        var read = new Echo("context", reads: true);
        var router = new RequestRouter(new IOperationHandler[] { write, read, new ModeOp(modes) }, new JobTable(TimeSpan.FromMinutes(1)),
            new NoRunner(), () => new TargetInfo(1, 1, null), FileLog.Null, lease: new Rift.Core.Lease.LeaseManager(TimeSpan.FromMinutes(1)), modes: modes);
        return (router, modes, write, read);
    }

    [Fact]
    public void A_read_from_a_second_client_never_sets_the_mode_and_is_served_without_its_own()
    {
        (RequestRouter router, ModeGate modes, Echo _, Echo read) = Leased();
        Assert.Equal("ok", SendAs(router, "holder", "run", null).Status);

        ResponseEnvelope r = SendAs(router, "reader", "context", WorkMode.Loki);
        Assert.Equal("ok", r.Status);
        Assert.Null(modes.Mode);
        Assert.Null(read.Seen);
        Assert.Null(r.Target!.Mode);
    }

    [Fact]
    public void The_holder_s_first_write_sets_the_mode_and_a_second_client_in_loki_cannot_change_it()
    {
        (RequestRouter router, ModeGate modes, Echo write, Echo read) = Leased();
        Assert.Equal("ok", SendAs(router, "holder", "run", WorkMode.Heimdall).Status);
        Assert.Equal(WorkMode.Heimdall, modes.Mode);

        Assert.Equal("ok", SendAs(router, "reader", "context", WorkMode.Loki).Status);
        Assert.Equal(WorkMode.Heimdall, read.Seen);
        Assert.Equal(ErrorCodes.LeaseHeld, SendAs(router, "reader", "run", WorkMode.Loki).Error!.Code);
        Assert.Equal(ErrorCodes.LeaseHeld, SendAs(router, "reader", "mode", WorkMode.Loki, new JsonObject { ["mode"] = WorkMode.Loki }).Error!.Code);
        Assert.Equal(WorkMode.Heimdall, modes.Mode);
        Assert.Equal(WorkMode.Heimdall, write.Seen);
    }

    [Fact]
    public void The_holder_s_read_keeps_its_own_mode_but_does_not_set_it()
    {
        (RequestRouter router, ModeGate modes, Echo _, Echo read) = Leased();
        Assert.Equal("ok", SendAs(router, "holder", "run", null).Status);

        Assert.Equal("ok", SendAs(router, "holder", "context", WorkMode.Heimdall).Status);
        Assert.Null(modes.Mode);
        Assert.Equal(WorkMode.Heimdall, read.Seen);
    }

    [Fact]
    public void Without_a_lease_a_read_does_not_set_the_mode_either()
    {
        var modes = new ModeGate();
        var read = new Echo("context", reads: true);
        var router = new RequestRouter(new IOperationHandler[] { read, new ModeOp(modes) }, new JobTable(TimeSpan.FromMinutes(1)),
            new NoRunner(), () => new TargetInfo(1, 1, null), FileLog.Null, modes: modes);
        Assert.Equal("ok", SendAs(router, "any", "context", WorkMode.Loki).Status);
        Assert.Null(modes.Mode);
    }
}
