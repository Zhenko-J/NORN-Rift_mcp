// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;

using Xunit;

using Rift.Core.Config;
using Rift.Core.Control;
using Rift.Core.Protocol;
using Rift.Scripting.Runs;
using Rift.Ui;

namespace Rift.Tests;

/// <summary>ADR-033: the session question asked in Revit, and what it does to the write policy.</summary>
public sealed class SessionTests
{
    [Fact]
    public void A_new_client_clears_the_answer_and_the_same_client_keeps_it()
    {
        var gate = new SessionGate();
        var events = new List<(string, SessionChoice?)>();
        gate.Changed += (c, choice) => events.Add((c, choice));

        Assert.Equal(SessionStart.New, gate.Begin("a", "rift-mcp"));
        Assert.Null(gate.Choice);
        Assert.True(gate.Choose("a", WorkScope.ActiveProject, Supervision.FullAuto, @"C:\w\PLAN.rvt", "PLAN"));
        Assert.Equal("active project · full auto", gate.Choice!.Text());
        Assert.Equal(SessionStart.Same, gate.Begin("a", "rift-mcp"));
        Assert.NotNull(gate.Choice);

        // A lease that simply expired (no release, no exit seen) leaves nothing to resume, whatever the name.
        Assert.Equal(SessionStart.New, gate.Begin("b", "rift-mcp"));
        Assert.Null(gate.Choice);
        Assert.False(gate.Choose("a", WorkScope.Sandbox, Supervision.Supervised, null, null));
        Assert.Null(gate.Choice);
        Assert.Equal(new[] { "a" }, events.ConvertAll(e => e.Item1));
    }

    [Fact]
    public void The_question_is_asked_at_the_first_change_only_once_and_never_for_a_client_that_only_reads()
    {
        var gate = new SessionGate();
        var asked = new List<string>();
        gate.Changed += (c, choice) =>
        {
            if (choice is null)
            {
                asked.Add(c);
            }
        };

        Assert.False(gate.Ask());                        // no session yet
        gate.Begin("probe-1", "rift-selftest");          // reads only, then quits
        gate.End("probe-1");
        gate.Begin("probe-2", "rift-selftest");
        Assert.Empty(asked);
        Assert.False(gate.Asked);

        gate.Begin("a", "rift-mcp");
        Assert.True(gate.Ask());                         // first SESSION_PENDING: the window opens
        Assert.True(gate.Asked);
        Assert.False(gate.Ask());                        // later refusals do not reopen it
        Assert.True(gate.Choose("a", WorkScope.Sandbox, Supervision.FullAuto, null, null));
        Assert.False(gate.Ask());                        // answered
        Assert.Equal(new[] { "a" }, asked);
    }

    [Fact]
    public void An_answer_is_resumed_by_the_same_name_within_ten_minutes_of_the_end_of_its_lease()
    {
        DateTimeOffset now = new(2026, 10, 23, 12, 0, 0, TimeSpan.Zero);
        var gate = new SessionGate(() => now);
        Assert.Equal(TimeSpan.FromMinutes(10), SessionGate.DefaultResumeWindow);

        gate.Begin("a", "rift-mcp");
        gate.Choose("a", WorkScope.ActiveProject, Supervision.FullAuto, @"C:\w\PLAN.rvt", "PLAN");
        Assert.True(gate.End("a"));                      // released, or its process exited

        // Other clients in between (a selftest) neither take it nor cancel it.
        now += TimeSpan.FromMinutes(2);
        Assert.Equal(SessionStart.New, gate.Begin("s", "rift-selftest"));
        Assert.Null(gate.Choice);
        Assert.False(gate.End("s"));                     // never answered: nothing to keep

        now += TimeSpan.FromMinutes(7);
        Assert.Equal(SessionStart.Resumed, gate.Begin("a2", "rift-mcp"));
        Assert.Equal("a2", gate.Client);
        Assert.Equal("a2", gate.Choice!.ClientId);
        Assert.Equal("active project · full auto", gate.Choice.Text());
        Assert.True(gate.Choice.IsProject(@"C:\w\PLAN.rvt", "PLAN"));
        Assert.False(gate.Ask());                        // a resumed session is never asked again
        Assert.True(gate.Choose("a2", WorkScope.Sandbox, Supervision.Supervised, null, null));

        // Consumed: the next client of that name is a new session.
        Assert.Equal(SessionStart.New, gate.Begin("a3", "rift-mcp"));
        Assert.Null(gate.Choice);
    }

    [Fact]
    public void An_answer_is_not_resumed_by_another_name_without_a_name_or_after_ten_minutes()
    {
        DateTimeOffset now = new(2026, 10, 23, 12, 0, 0, TimeSpan.Zero);
        var gate = new SessionGate(() => now);
        void Answered(string id, string? name)
        {
            gate.Begin(id, name);
            gate.Choose(id, WorkScope.ActiveProject, Supervision.FullAuto, @"C:\w\PLAN.rvt", "PLAN");
        }

        Answered("a", "rift-mcp");
        gate.End("a");
        Assert.Equal(SessionStart.New, gate.Begin("x", "other-assistant"));
        Assert.Null(gate.Choice);
        Assert.Equal(SessionStart.New, gate.Begin("y", null));
        Assert.Null(gate.Choice);

        now += TimeSpan.FromMinutes(10) + TimeSpan.FromSeconds(1);
        Assert.Equal(SessionStart.New, gate.Begin("a2", "rift-mcp"));
        Assert.Null(gate.Choice);

        // A client without a name never leaves a resumable answer either.
        Answered("n", null);
        Assert.False(gate.End("n"));
        // End only counts for the client of the current session.
        Answered("b", "rift-mcp");
        Assert.False(gate.End("a"));
    }

    [Fact]
    public void The_active_project_is_matched_by_path_or_by_title_when_unsaved()
    {
        var saved = new SessionChoice("a", WorkScope.ActiveProject, Supervision.FullAuto, @"C:\w\PLAN.rvt", "PLAN", DateTimeOffset.UtcNow);
        Assert.True(saved.IsProject(@"c:\W\plan.RVT", "PLAN"));
        Assert.False(saved.IsProject(@"C:\w\OTHER.rvt", "PLAN"));
        var unsaved = saved with { ProjectPath = null, ProjectTitle = "Project1" };
        Assert.True(unsaved.IsProject(null, "Project1"));
        Assert.False(unsaved.IsProject(@"C:\w\Project1.rvt", "Project1"));
        Assert.False((saved with { Scope = WorkScope.Sandbox }).IsProject(@"C:\w\PLAN.rvt", "PLAN"));
        // A sandbox choice never records a project.
        var gate = new SessionGate();
        gate.Begin("a");
        gate.Choose("a", WorkScope.Sandbox, Supervision.FullAuto, @"C:\w\PLAN.rvt", "PLAN");
        Assert.Null(gate.Choice!.ProjectPath);
    }

    [Theory]
    [InlineData("sandbox", false, false, false, "auto", null, null)]
    [InlineData("sandbox", false, false, true, "ask", null, "supervised_session")]
    [InlineData("unmarked", false, false, false, null, ErrorCodes.SandboxRequired, "unmarked_document")]
    [InlineData("unmarked", true, true, false, "auto", null, null)]
    [InlineData("reference", true, true, false, "auto", null, null)]
    [InlineData("unsaved", true, true, true, "ask", null, "supervised_session")]
    [InlineData("sandbox", false, false, false, null, ErrorCodes.SessionPending, "session_pending")]
    public void The_session_decides_with_the_document_class(string cls, bool chosen, bool inProject, bool supervised,
        string? applied, string? refusal, string? reason)
    {
        // Row 7 is the unanswered session: chosen is false only there.
        bool answered = chosen || refusal != ErrorCodes.SessionPending;
        PolicyDecision d = WritePolicy.Decide(cls, WritePolicy.Auto, allowReference: false, new SessionPolicy(answered, inProject, supervised, "x"));
        Assert.Equal(applied, d.Applied);
        Assert.Equal(refusal, d.RefusalCode);
        Assert.Equal(reason, d.Reason);
    }

    [Fact]
    public void Without_a_session_the_policy_is_the_one_of_adr_009()
    {
        Assert.Equal(ErrorCodes.SandboxRequired, WritePolicy.Decide("unmarked", WritePolicy.Auto, false).RefusalCode);
        Assert.Equal(WritePolicy.Auto, WritePolicy.Decide("sandbox", WritePolicy.Auto, false, null).Applied);
        Assert.Contains("session window", WritePolicy.RefusalMessage(new PolicyDecision(null, ErrorCodes.SessionPending, "session_pending")),
            StringComparison.Ordinal);
    }

    [Fact]
    public void The_session_question_is_on_by_default_and_can_be_turned_off()
    {
        Assert.True(RiftConfig.Default.SessionPrompt);
        string path = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "rift-session-" + Guid.NewGuid().ToString("N") + ".json");
        try
        {
            System.IO.File.WriteAllText(path, "{\"session_prompt\": false}");
            Assert.False(RiftConfig.Load(path).SessionPrompt);
            RiftConfig.Default.Save(path);
            Assert.Contains("\"session_prompt\": true", System.IO.File.ReadAllText(path), StringComparison.Ordinal);
        }
        finally
        {
            System.IO.File.Delete(path);
        }
    }

    [Fact]
    public void The_card_says_when_the_answer_is_waited_for()
    {
        Assert.Equal(PastilleState.Paused, CardContent.Session(null).State);
        var choice = new SessionChoice("a", WorkScope.Sandbox, Supervision.Supervised, null, null, DateTimeOffset.UtcNow);
        Assert.Equal("session: sandbox copies · supervised", CardContent.Session(choice).Aside);
    }
}
