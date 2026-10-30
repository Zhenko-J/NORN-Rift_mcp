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
        public Echo(string op) => Op = op;

        public string Op { get; }

        public bool NeedsApiThread => false;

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
}
