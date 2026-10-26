// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

using Xunit;

using Rift.Core.Control;
using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>ADR-037: the write policy as a pure function of the requested policy and the working mode.</summary>
public sealed class WritePolicyTests
{
    [Theory]
    [InlineData(WorkMode.Heimdall, "auto")]
    [InlineData(WorkMode.Heimdall, "ask")]
    [InlineData(WorkMode.Loki, "auto")]
    [InlineData(WorkMode.Loki, "ask")]
    public void With_a_mode_the_run_gets_the_requested_policy(string mode, string requested)
    {
        PolicyDecision d = WritePolicy.Decide(requested, mode);
        Assert.False(d.Refused);
        Assert.Equal(requested, d.Applied);
        Assert.Null(d.Reason);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("odin")]
    [InlineData("HEIMDALL")]
    public void Without_a_known_mode_every_change_is_refused_with_mode_required(string? mode)
    {
        PolicyDecision d = WritePolicy.Decide("auto", mode);
        Assert.True(d.Refused);
        Assert.Equal(ErrorCodes.ModeRequired, d.RefusalCode);
        Assert.Contains("choose_mode", WritePolicy.RefusalMessage(d), StringComparison.Ordinal);
    }

    [Fact]
    public void An_unknown_policy_is_a_programming_error()
    {
        Assert.Throws<ArgumentException>(() => WritePolicy.Decide("always", WorkMode.Heimdall));
    }
}
