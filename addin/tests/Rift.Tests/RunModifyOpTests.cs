// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

using Xunit;

using Rift.Core.Jobs;
using Rift.Core.Journal;
using Rift.Core.Logging;
using Rift.Core.Policy;
using Rift.Core.Control;
using Rift.Core.Protocol;
using Rift.Core.Protocol.Ops;
using Rift.Scripting;
using Rift.Scripting.Runs;

namespace Rift.Tests;

/// <summary>
/// M2 plan tests 2 (run_modify), 4 (history) and 5 (job cancellation) outside Revit: <c>op: run</c> in <c>mode: modify</c>
/// through the router, the real IronPython engine, a fake document whose <c>Add/Change/Delete</c> feed a fake write guard,
/// a fake Keep/Discard dialog and the real run journal.
/// </summary>
public sealed class RunModifyOpTests : IClassFixture<EngineFixture>, IDisposable
{
    private readonly EngineFixture _fixture;
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "rift-modify-" + Guid.NewGuid().ToString("N"));

    public RunModifyOpTests(EngineFixture fixture)
    {
        _fixture = fixture;
    }

    /// <summary>What a script sees as <c>doc</c>: Add/Change/Delete stand for element changes, Fail for a Revit failure.</summary>
    public sealed class FakeDocument
    {
        private readonly FakeWriteGuard _guard;

        internal FakeDocument(FakeWriteGuard guard)
        {
            _guard = guard;
        }

        public string Title => "PLAN_SANDBOX";

        public void Add(long id, string category) => _guard.Added.Add((id, category, "new " + id));

        public void Change(long id, string category) => _guard.Modified.Add((id, category, "el " + id));

        public void Delete(long id) => _guard.Deleted.Add(id);

        public void Fail()
        {
            _guard.Failure = true;
            _guard.FailureNotes.Add(new FailureNote("warning", "Highlighted walls overlap.", "walls-overlap-definition", new long[] { 1, 2 }));
            _guard.FailureNotes.Add(new FailureNote("error", "Can't make extrusion.", null, Array.Empty<long>()));
        }

        public void Save() => _guard.Blocked.Add("save");

        /// <summary>A transaction committed into another open document (scenario 7 of the 2026-10-16 benchmark).</summary>
        public void WriteOther(string title) => _guard.OtherWrites[title] = _guard.OtherWrites.TryGetValue(title, out int n) ? n + 1 : 1;

        public void OpenOther(string title) => _guard.Opened.Add(title);

        /// <summary>A document the run creates itself (ADR-041), which the guard closes when disarmed unless it cannot.</summary>
        public void CreateOwned(string title, bool closes = true) => _guard.OwnedDocs.Add((title, closes));
    }

    public sealed class FakeWriteGuard : IWriteGuard
    {
        public bool AllowExports { get; set; }

        public List<(long, string, string?)> Added { get; } = new();

        public List<(long, string, string?)> Modified { get; } = new();

        public List<long> Deleted { get; } = new();

        public List<string> Blocked { get; } = new();

        public bool Failure { get; set; }

        public Dictionary<string, int> OtherWrites { get; } = new();

        public List<string> Opened { get; } = new();

        public IReadOnlyList<OtherDocumentWrite> OtherDocuments => OtherWrites.Select(kv => new OtherDocumentWrite(kv.Key, kv.Value)).ToArray();

        public IReadOnlyList<string> DocumentsOpened => Opened;

        public List<(string Title, bool Closes)> OwnedDocs { get; } = new();

        public IReadOnlyList<OwnedDocument> Owned => OwnedDocs.Select(d => new OwnedDocument(d.Title, OwnedHow.Created, null, false)).ToArray();

        public string? ArmedTitle { get; private set; }

        public bool? KeepAsked { get; private set; }

        public int Armed { get; private set; }

        public ChangeReceipt Changes => ChangeReceipt.From(Added, Modified, Deleted, Added.Count + Modified.Count + Deleted.Count > 0 ? 1 : 0);

        public bool FailureRolledBack => Failure;

        public List<FailureNote> FailureNotes { get; } = new();

        public IReadOnlyList<FailureNote> Failures => FailureNotes;

        public IReadOnlyList<string> Dialogs { get; } = new List<string>();

        public IRunFiles? RunFiles { get; set; }

        public void Arm(string title)
        {
            Armed++;
            ArmedTitle = title;
        }

        public GuardReport Disarm(IReadOnlyList<object> leftovers, bool keep)
        {
            KeepAsked = keep;
            // Like WriteGuard: owned documents are closed first; one that stays open forbids keeping the target.
            OwnedDocument[] owned = OwnedDocs.Select(d => new OwnedDocument(d.Title, OwnedHow.Created, null, d.Closes)).ToArray();
            string[] leftOpen = OwnedDocs.Where(d => !d.Closes).Select(d => d.Title).ToArray();
            bool kept = keep && leftOpen.Length == 0;
            return new GuardReport(Changes.Total > 0, Changes.Transactions, Blocked.ToArray(), kept ? Array.Empty<string>() : new[] { "target" }, "group",
                leftOpen.Length > 0 ? new[] { RunQueryOp.ReasonOwnedLeftOpen } : Array.Empty<string>())
            {
                Kept = kept,
                OtherDocumentsWritten = OtherDocuments,
                DocumentsOpened = Opened.Concat(leftOpen).ToArray(),
                Owned = owned,
                OwnedLeftOpen = leftOpen.Length > 0,
            };
        }
    }

    private sealed class FakeAsk : IAskDialog
    {
        public AskResult Answer { get; set; } = AskResult.Keep;

        public int Asked { get; private set; }

        public AskResult Ask(string title, ChangeReceipt changes)
        {
            Asked++;
            return Answer;
        }
    }

    private sealed class Host : IRunHost
    {
        public Host(string? documentClass, string? path, bool canAsk = true, CoexistenceReport? coexistence = null, bool coexistAllowed = false)
        {
            Doc = new FakeDocument(Guard);
            Target = new RunTarget(new object(), new object(), null, Doc, "PLAN_SANDBOX", path, documentClass, coexistence, coexistAllowed);
            AskDialog = canAsk ? new FakeAsk() : null;
        }

        public FakeWriteGuard Guard { get; } = new();

        public FakeDocument Doc { get; }

        public FakeAsk? AskDialog { get; }

        public RunTarget Target { get; }

        public IReadOnlyDictionary<string, object?> Extras { get; } = new Dictionary<string, object?>();

        public ForeignConverter? Converter => null;

        public IRunGuard CreateGuard() => throw new InvalidOperationException("query guard not expected");

        public IWriteGuard CreateWriteGuard() => Guard;

        public IAskDialog? Ask => AskDialog;
    }

    private sealed class Runner : IJobRunner
    {
        public void Enqueue(Job job) => _ = Task.Run(() =>
        {
            if (!JobTable.MarkStarted(job))
            {
                return;
            }
            try
            {
                JobTable.MarkDone(job, job.Work(new Progress<(int, string)>(), job.Token), null);
            }
            catch (OperationException ex)
            {
                JobTable.MarkDone(job, null, new ErrorInfo(ex.Code, null, ex.Message), ex.Refused, ex.Details);
            }
        });

        public string? BusyReason() => null;
    }

    private RunJournal Journal() => new(Path.Combine(_dir, "runs"), new RedactionContext("someone", "somehost"), TimeSpan.FromDays(14), FileLog.Null);

    private (RequestRouter Router, RunJournal Journal) Router(Host host, TimeSpan? wait = null)
    {
        IScriptEngine e = _fixture.Engine;
        var jobs = new JobTable(TimeSpan.FromMinutes(1));
        RunJournal journal = Journal();
        var run = new RunQueryOp(() => e, () => host, journal, FileLog.Null);
        var router = new RequestRouter(
            new IOperationHandler[] { run, new JobOp(jobs), new ToolOp(new IToolHandler[] { new HistoryOp(journal, () => host) }) },
            jobs, new Runner(), () => new TargetInfo(1, 1, null), FileLog.Null, TimeSpan.FromSeconds(10), wait ?? TimeSpan.FromSeconds(60));
        return (router, journal);
    }

    /// <param name="mode">The working mode the client declares (ADR-037); Heimdall unless a test says otherwise.</param>
    private static ResponseEnvelope Modify(RequestRouter router, string script, JsonObject? extra = null, bool expected = true, int timeoutS = 30, int waitS = 60,
        string? mode = WorkMode.Heimdall)
    {
        var args = new JsonObject { ["script"] = script, ["mode"] = "modify", ["title"] = "rename templates", ["timeout_s"] = timeoutS };
        foreach (KeyValuePair<string, JsonNode?> kv in extra ?? new JsonObject())
        {
            args[kv.Key] = kv.Value?.DeepClone();
        }
        var body = new JsonObject
        {
            ["v"] = "2.0", ["id"] = "m", ["op"] = "run", ["timeout_s"] = waitS, ["args"] = args,
            ["expected_document"] = expected ? new JsonObject { ["title"] = "PLAN_SANDBOX" } : null,
            ["client"] = mode is null ? null : new JsonObject { ["mode"] = mode },
        };
        return router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    private static ResponseEnvelope Tool(RequestRouter router, string name, JsonObject? extra = null)
    {
        var args = new JsonObject { ["name"] = name };
        foreach (KeyValuePair<string, JsonNode?> kv in extra ?? new JsonObject())
        {
            args[kv.Key] = kv.Value?.DeepClone();
        }
        var body = new JsonObject
        {
            ["v"] = "2.0", ["id"] = "t", ["op"] = "tool", ["timeout_s"] = 30, ["args"] = args,
            ["client"] = new JsonObject { ["mode"] = WorkMode.Heimdall },
        };
        return router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    private const string ThreeChanges = "doc.Add(10, 'Views')\ndoc.Change(11, 'Views')\ndoc.Delete(12)\nresult = 'renamed'\n";

    // ── (a) (b) refusals before anything runs ─────────────────────────────────────────────────

    [Fact]
    public void Without_expected_document_nothing_is_compiled_or_armed()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "x = (\n", expected: false);
        Assert.Equal("refused", r.Status);
        Assert.Equal(ErrorCodes.ExpectedDocumentRequired, r.Error!.Code);
        Assert.Equal(0, host.Guard.Armed);
    }

    [Fact]
    public void Without_a_working_mode_no_change_runs_not_even_a_dry_run()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject(), mode: null);
        Assert.Equal(ResponseEnvelope.Refused, r.Status);
        Assert.Equal(ErrorCodes.ModeRequired, r.Error!.Code);
        Assert.Contains("choose_mode", r.Error.Message, StringComparison.Ordinal);
        Assert.Equal(0, host.Guard.Armed);
    }

    [Theory]
    [InlineData("unmarked", @"C:\w\PLAN.rvt", WorkMode.Heimdall)]
    [InlineData("reference", @"C:\w\TEMPLATE.rte", WorkMode.Heimdall)]
    [InlineData("unsaved", null, WorkMode.Heimdall)]
    [InlineData("unmarked", @"C:\w\PLAN.rvt", WorkMode.Loki)]
    public void With_a_mode_the_document_shown_is_changed_whatever_its_name_and_without_a_dialog(string documentClass, string? path, string mode)
    {
        var host = new Host(documentClass, path);
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = false }, mode: mode);
        Assert.Equal("committed", r.Result!["outcome"]!.GetValue<string>());
        Assert.Equal("auto", r.Result["policy_applied"]!.GetValue<string>());
        Assert.Equal(mode, r.Result["work_mode"]!.GetValue<string>());
        Assert.Equal("modify", r.Result["mode"]!.GetValue<string>());
        Assert.Equal(0, host.AskDialog!.Asked);
    }

    /// <summary>ADR-045: a run that is kept lets the script's exports through, in both modes; a dry run does not.</summary>
    [Theory]
    [InlineData(WorkMode.Loki, false, true)]
    [InlineData(WorkMode.Loki, true, false)]
    [InlineData(WorkMode.Heimdall, true, false)]
    public void Exports_are_let_through_only_in_a_kept_run(string mode, bool dryRun, bool allowed)
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = dryRun }, mode: mode);
        Assert.Equal(allowed, host.Guard.AllowExports);
    }

    // ── (c) (d) dry run by default, then a kept run ──────────────────────────────────────────

    [Fact]
    public void By_default_a_modify_is_a_dry_run_rolled_back_with_its_receipt()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges);
        Assert.Equal("ok", r.Status);
        JsonNode run = r.Result!;
        Assert.Equal("rolled_back", run["outcome"]!.GetValue<string>());
        Assert.Equal("dry_run", run["reason"]!.GetValue<string>());
        Assert.True(run["dry_run"]!.GetValue<bool>());
        Assert.Equal("auto", run["policy_applied"]!.GetValue<string>());
        Assert.Equal((1, 1, 1), (run["changes"]!["added"]!.GetValue<int>(), run["changes"]!["modified"]!.GetValue<int>(), run["changes"]!["deleted"]!.GetValue<int>()));
        Assert.Equal(2, run["changes"]!["by_category"]!["Views"]!["added"]!.GetValue<int>() + run["changes"]!["by_category"]!["Views"]!["modified"]!.GetValue<int>());
        Assert.Equal("renamed", run["result"]!.GetValue<string>());
        Assert.False(host.Guard.KeepAsked);
        Assert.Equal("rename templates", host.Guard.ArmedTitle);
    }

    [Fact]
    public void Not_a_dry_run_on_a_sandbox_with_policy_auto_is_committed_and_journaled_in_the_history()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        (RequestRouter router, RunJournal journal) = Router(host);
        ResponseEnvelope r = Modify(router, ThreeChanges, new JsonObject { ["dry_run"] = false });
        Assert.Equal("ok", r.Status);
        Assert.Equal("committed", r.Result!["outcome"]!.GetValue<string>());
        Assert.Null(r.Result["reason"]);
        Assert.True(host.Guard.KeepAsked);
        string historyId = r.Result["history_id"]!.GetValue<string>();
        Assert.Equal(r.Result["run_id"]!.GetValue<string>(), historyId);
        Assert.Equal(0, host.AskDialog!.Asked);

        IReadOnlyList<JsonObject> history = journal.ReadHistory(RunJournal.HistoryKey(@"C:\w\PLAN_SANDBOX.rvt"), 10);
        JsonObject line = Assert.Single(history);
        Assert.Equal(historyId, line["history_id"]!.GetValue<string>());
        Assert.Equal("committed", line["outcome"]!.GetValue<string>());
        Assert.Equal(1, line["changes"]!["added"]!.GetValue<int>());
    }

    // ── F-R15 / F-R14: writes elsewhere are never reported as committed ──────────────────────

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void A_run_that_wrote_into_another_document_is_rolled_back_entirely_and_says_so(bool dryRun)
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        (RequestRouter router, RunJournal journal) = Router(host);
        ResponseEnvelope r = Modify(router, "doc.WriteOther('B_SANDBOX')\ndoc.WriteOther('B_SANDBOX')\nresult = 'done'\n", new JsonObject { ["dry_run"] = dryRun });
        Assert.Equal("error", r.Status);
        Assert.Equal(ErrorCodes.OtherDocumentWrite, r.Error!.Code);
        JsonNode run = r.Result!;
        Assert.Equal("rolled_back", run["outcome"]!.GetValue<string>());
        Assert.Equal(RunQueryOp.ReasonOtherDocumentWrite, run["reason"]!.GetValue<string>());
        JsonNode other = Assert.Single(run["other_documents"]!.AsArray())!;
        Assert.Equal("B_SANDBOX", other["title"]!.GetValue<string>());
        Assert.Equal(2, other["transactions"]!.GetValue<int>());
        Assert.False(host.Guard.KeepAsked);

        JsonObject line = Assert.Single(journal.ReadHistory(RunJournal.HistoryKey(@"C:\w\PLAN_SANDBOX.rvt"), 10));
        Assert.Equal("rolled_back", line["outcome"]!.GetValue<string>());
        Assert.Equal(RunQueryOp.ReasonOtherDocumentWrite, line["reason"]!.GetValue<string>());
        Assert.Equal("B_SANDBOX", line["other_documents"]![0]!["title"]!.GetValue<string>());
    }

    [Fact]
    public void A_run_that_opened_a_document_is_not_kept_and_names_the_document_left_open()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges + "doc.OpenOther('C')\n", new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.OtherDocumentWrite, r.Error!.Code);
        Assert.Equal(RunQueryOp.ReasonDocumentOpened, r.Result!["reason"]!.GetValue<string>());
        Assert.Equal("C", r.Result["documents_left_open"]![0]!.GetValue<string>());
        Assert.Contains("still open", r.Error.Message, StringComparison.Ordinal);
        Assert.False(host.Guard.KeepAsked);
    }

    // ── ADR-041: documents owned by the run ──────────────────────────────────────────────────

    [Theory]
    [InlineData(WorkMode.Heimdall)]
    [InlineData(WorkMode.Loki)]
    public void A_run_that_created_a_document_and_closed_it_is_kept_and_reports_it(string mode)
    {
        var host = new Host("unmarked", @"C:\w\PLAN.rvt");
        (RequestRouter router, RunJournal journal) = Router(host);
        ResponseEnvelope r = Modify(router, "doc.CreateOwned('Family1')\ndoc.Add(20, 'Furniture')\nresult = 'loaded'\n",
            new JsonObject { ["dry_run"] = false }, mode: mode);
        Assert.Equal("ok", r.Status);
        Assert.Equal("committed", r.Result!["outcome"]!.GetValue<string>());
        Assert.Null(r.Result["reason"]);
        Assert.Null(r.Result["documents_left_open"]);
        JsonNode owned = Assert.Single(r.Result["documents"]!.AsArray())!;
        Assert.Equal("Family1", owned["title"]!.GetValue<string>());
        Assert.Equal("created", owned["how"]!.GetValue<string>());
        Assert.True(owned["closed"]!.GetValue<bool>());
        Assert.True(host.Guard.KeepAsked);

        JsonObject line = Assert.Single(journal.ReadHistory(RunJournal.HistoryKey(@"C:\w\PLAN.rvt"), 10));
        Assert.Equal("Family1", line["documents"]![0]!["title"]!.GetValue<string>());
    }

    [Fact]
    public void A_dry_run_that_created_a_document_is_rolled_back_as_a_dry_run_only()
    {
        var host = new Host("unmarked", @"C:\w\PLAN.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "doc.CreateOwned('Family1')\ndoc.Add(20, 'Furniture')\n");
        Assert.Equal("rolled_back", r.Result!["outcome"]!.GetValue<string>());
        Assert.Equal("dry_run", r.Result["reason"]!.GetValue<string>());
        Assert.True(r.Result["documents"]![0]!["closed"]!.GetValue<bool>());
    }

    [Fact]
    public void An_owned_document_that_could_not_be_closed_condemns_the_run()
    {
        var host = new Host("unmarked", @"C:\w\PLAN.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "doc.CreateOwned('Family1', False)\ndoc.Add(20, 'Furniture')\n", new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.OtherDocumentWrite, r.Error!.Code);
        Assert.Equal("rolled_back", r.Result!["outcome"]!.GetValue<string>());
        Assert.Equal(RunQueryOp.ReasonOwnedLeftOpen, r.Result["reason"]!.GetValue<string>());
        Assert.Equal("Family1", r.Result["documents_left_open"]![0]!.GetValue<string>());
        Assert.False(r.Result["documents"]![0]!["closed"]!.GetValue<bool>());
    }

    [Fact]
    public void Rift_family_gets_the_staging_of_the_runs_write_guard()
    {
        // ADR-050: rift_family saves through the guard's staging, so the guard alone decides whether a file reaches its target.
        var host = new Host("unmarked", @"C:\w\PLAN.rvt");
        var files = new FamilyPreludeFilesTests.RecordingFiles { Exists = true };
        host.Guard.RunFiles = files;
        ResponseEnvelope r = Modify(Router(host).Router,
            "import rift_family as F\nclass D(object):\n    IsFamilyDocument = True\nresult = F.save_as(D(), r'C:\\w\\Desk.rfa', overwrite=True)\n",
            new JsonObject { ["writes"] = new JsonArray(@"C:\w\Desk.rfa") });
        Assert.Equal("dry_run", r.Result!["reason"]!.GetValue<string>());
        Assert.Equal(new[] { @"record C:\w\Desk.rfa" }, files.Calls);
        Assert.True(r.Result["result"]!["existed"]!.GetValue<bool>());
    }

    // ── (e) (f) (j) policy ask ───────────────────────────────────────────────────────────────

    [Theory]
    [InlineData(AskResult.Keep, "committed", null)]
    [InlineData(AskResult.Discard, "rolled_back", "user_discarded")]
    [InlineData(AskResult.Failed, "rolled_back", "ask_failed")]
    public void Policy_ask_keeps_or_discards_as_the_user_answers(AskResult answer, string outcome, string? reason)
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        host.AskDialog!.Answer = answer;
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = false, ["policy"] = "ask" });
        Assert.Equal(outcome, r.Result!["outcome"]!.GetValue<string>());
        Assert.Equal(reason, r.Result["reason"]?.GetValue<string>());
        Assert.Equal(1, host.AskDialog.Asked);
        Assert.Equal(answer == AskResult.Keep, host.Guard.KeepAsked);
    }

    // ── ADR-019: another assistant add-in loaded ─────────────────────────────────────────────

    private static readonly CoexistenceReport OtherAgent = new(false, new[] { "RvtMcp.Plugin" });

    [Fact]
    public void A_change_is_refused_with_agent_conflict_while_another_agent_is_loaded()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt", coexistence: OtherAgent);
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = false });
        Assert.Equal(ResponseEnvelope.Refused, r.Status);
        Assert.Equal(ErrorCodes.AgentConflict, r.Error!.Code);
        Assert.Contains("RvtMcp.Plugin", r.Error.Message, StringComparison.Ordinal);
        Assert.Equal("RvtMcp.Plugin", r.Result!["other_agents"]![0]!.GetValue<string>());
        Assert.Equal(0, host.Guard.Armed);
    }

    [Fact]
    public void A_dry_run_still_works_while_another_agent_is_loaded()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt", coexistence: OtherAgent);
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject());
        Assert.Equal("rolled_back", r.Result!["outcome"]!.GetValue<string>());
        Assert.Equal("dry_run", r.Result["reason"]!.GetValue<string>());
    }

    [Fact]
    public void Coexist_with_other_agents_keeps_the_change()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt", coexistence: OtherAgent, coexistAllowed: true);
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = false });
        Assert.Equal("committed", r.Result!["outcome"]!.GetValue<string>());
    }

    [Fact]
    public void Policy_ask_requested_explicitly_still_goes_through_keep_or_discard()
    {
        var host = new Host("unmarked", @"C:\w\PLAN.rvt");
        host.AskDialog!.Answer = AskResult.Discard;
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = false, ["policy"] = "ask" });
        Assert.Equal("ask", r.Result!["policy_applied"]!.GetValue<string>());
        Assert.Equal(1, host.AskDialog.Asked);
        Assert.Equal("user_discarded", r.Result["reason"]!.GetValue<string>());
    }

    [Fact]
    public void Policy_ask_without_a_dialog_is_refused_before_the_guard()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt", canAsk: false);
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["dry_run"] = false, ["policy"] = "ask" });
        Assert.Equal(ErrorCodes.BadRequest, r.Error!.Code);
        Assert.Equal(0, host.Guard.Armed);
    }

    [Fact]
    public void A_dry_run_never_asks_even_when_ask_is_requested()
    {
        var host = new Host("unsaved", null);
        ResponseEnvelope r = Modify(Router(host).Router, ThreeChanges, new JsonObject { ["policy"] = "ask" });
        Assert.Equal("dry_run", r.Result!["reason"]!.GetValue<string>());
        Assert.Equal(0, host.AskDialog!.Asked);
    }

    // ── (g) (h) (i) failures roll everything back ────────────────────────────────────────────

    [Fact]
    public void A_script_error_rolls_back_and_says_so()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "doc.Add(1, 'Views')\nraise ValueError('boom')\n", new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.ScriptError, r.Error!.Code);
        Assert.Contains("rolled back", r.Error.Message, StringComparison.Ordinal);
        Assert.Equal("error", r.Result!["outcome"]!.GetValue<string>());
        Assert.False(host.Guard.KeepAsked);
        Assert.Equal(1, r.Result["changes"]!["added"]!.GetValue<int>());
    }

    [Fact]
    public void A_timeout_rolls_back()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "doc.Add(1, 'Views')\nwhile True:\n    pass\n", new JsonObject { ["dry_run"] = false }, timeoutS: 1);
        Assert.Equal(ErrorCodes.Timeout, r.Error!.Code);
        Assert.False(host.Guard.KeepAsked);
    }

    [Fact]
    public void A_revit_failure_condemns_the_run_even_without_dry_run()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "doc.Add(1, 'Views')\ndoc.Fail()\nresult = 1\n", new JsonObject { ["dry_run"] = false });
        Assert.Equal("ok", r.Status);
        Assert.Equal("rolled_back", r.Result!["outcome"]!.GetValue<string>());
        Assert.Equal("revit_failure", r.Result["reason"]!.GetValue<string>());
        Assert.True(r.Result["failures"]!.GetValue<bool>());
        Assert.False(host.Guard.KeepAsked);
        // What Revit said is in the result (and so in the run's journal), not only that it failed.
        JsonArray messages = r.Result["failure_messages"]!.AsArray();
        Assert.Equal(2, messages.Count);
        Assert.Equal("warning", (string?)messages[0]!["severity"]);
        Assert.Equal("Highlighted walls overlap.", (string?)messages[0]!["text"]);
        Assert.Equal("walls-overlap-definition", (string?)messages[0]!["definition_id"]);
        Assert.Equal(2, messages[0]!["element_ids"]!.AsArray().Count);
        Assert.Equal("error", (string?)messages[1]!["severity"]);
        Assert.Null(messages[1]!["element_ids"]);
    }

    [Fact]
    public void A_run_without_failure_carries_no_failure_messages()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        ResponseEnvelope r = Modify(Router(host).Router, "doc.Add(1, 'Views')\nresult = 1\n", new JsonObject { ["dry_run"] = true });
        Assert.Null(r.Result!["failure_messages"]);
    }

    // ── history ──────────────────────────────────────────────────────────────────────────────

    [Fact]
    public void History_lists_the_receipts_newest_first_and_record_attaches_a_reason()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        RequestRouter router = Router(host).Router;
        Assert.Equal(ErrorCodes.BadRequest, Tool(router, "history.record", new JsonObject { ["reason"] = "x" }).Error!.Code);

        string first = Modify(router, ThreeChanges).Result!["history_id"]!.GetValue<string>();
        string second = Modify(router, ThreeChanges, new JsonObject { ["dry_run"] = false }).Result!["history_id"]!.GetValue<string>();

        ResponseEnvelope list = Tool(router, "history.list");
        Assert.Equal("ok", list.Status);
        string[] ids = list.Result!["records"]!.AsArray().Select(n => n!["history_id"]!.GetValue<string>()).ToArray();
        Assert.Equal(new[] { second, first }, ids);

        ResponseEnvelope rec = Tool(router, "history.record", new JsonObject { ["reason"] = "user asked to rename someone's templates" });
        Assert.Equal("ok", rec.Status);
        Assert.Equal(second, rec.Result!["record"]!["history_id"]!.GetValue<string>());
        Assert.Equal("user asked to rename <USER>'s templates", rec.Result["record"]!["reason_given"]!.GetValue<string>());

        ResponseEnvelope recFirst = Tool(router, "history.record", new JsonObject { ["reason"] = "trial", ["history_id"] = first });
        Assert.Equal(first, recFirst.Result!["record"]!["history_id"]!.GetValue<string>());
        JsonArray records = Tool(router, "history.list", new JsonObject { ["limit"] = 1 }).Result!["records"]!.AsArray();
        Assert.Single(records);
        Assert.Contains("<USER>", records[0]!["reason_given"]!.GetValue<string>(), StringComparison.Ordinal);

        Assert.Equal(ErrorCodes.BadRequest, Tool(router, "history.record", new JsonObject { ["reason"] = "x", ["history_id"] = "nope" }).Error!.Code);
        Assert.Equal(ErrorCodes.BadRequest, Tool(router, "history.record").Error!.Code);
        Assert.Equal(ErrorCodes.BadRequest, Tool(router, "history.nope").Error!.Code);
    }

    [Fact]
    public void The_history_key_never_shows_the_path()
    {
        string key = RunJournal.HistoryKey(@"D:\projects\someone\PLAN_SANDBOX.rvt");
        Assert.Matches("^[0-9a-f]{16}$", key);
        Assert.Equal(key, RunJournal.HistoryKey(@"d:\PROJECTS\SOMEONE\plan_sandbox.RVT"));
    }

    // ── job cancellation ─────────────────────────────────────────────────────────────────────

    [Fact]
    public void Cancelling_a_running_modify_rolls_it_back_with_cancelled()
    {
        var host = new Host("sandbox", @"C:\w\PLAN_SANDBOX.rvt");
        RequestRouter router = Router(host, wait: TimeSpan.FromMilliseconds(500)).Router;
        ResponseEnvelope accepted = Modify(router, "doc.Add(1, 'Views')\nwhile True:\n    pass\n", new JsonObject { ["dry_run"] = false }, timeoutS: 60, waitS: 1);
        Assert.Equal("accepted", accepted.Status);
        string jobId = accepted.Result!["job_id"]!.GetValue<string>();

        ResponseEnvelope cancel = Job(router, new JsonObject { ["job_id"] = jobId, ["cancel"] = true });
        Assert.Equal("ok", cancel.Status);
        Assert.Equal("requested", cancel.Result!["cancel"]!.GetValue<string>());

        ResponseEnvelope done = Job(router, new JsonObject { ["job_id"] = jobId, ["wait_s"] = 20 });
        Assert.Equal(ErrorCodes.Cancelled, done.Error!.Code);
        Assert.Equal("cancelled", done.Result!["reason"]!.GetValue<string>());
        Assert.Equal("rolled_back", done.Result["outcome"]!.GetValue<string>());
        Assert.False(host.Guard.KeepAsked);

        ResponseEnvelope again = Job(router, new JsonObject { ["job_id"] = jobId, ["cancel"] = true });
        Assert.Equal("finished", again.Result!["cancel"]!.GetValue<string>());
    }

    [Fact]
    public void Cancelling_a_queued_job_ends_it_without_running()
    {
        var jobs = new JobTable(TimeSpan.FromMinutes(1));
        int ran = 0;
        Job job = jobs.Create("run", (_, _) =>
        {
            ran++;
            return null;
        });
        Assert.Equal(CancelOutcome.Cancelled, JobTable.TryCancel(job, new ErrorInfo(ErrorCodes.Cancelled)));
        Assert.False(JobTable.MarkStarted(job));
        Assert.Equal(0, ran);
        Assert.Equal(ErrorCodes.Cancelled, job.Error!.Code);
    }

    private static ResponseEnvelope Job(RequestRouter router, JsonObject args)
    {
        var body = new JsonObject { ["v"] = "2.0", ["id"] = "j", ["op"] = "job", ["timeout_s"] = 30, ["args"] = args };
        return router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    public void Dispose()
    {
        try
        {
            if (Directory.Exists(_dir))
            {
                Directory.Delete(_dir, recursive: true);
            }
        }
        catch (IOException)
        {
        }
    }
}
