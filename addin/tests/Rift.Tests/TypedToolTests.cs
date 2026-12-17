// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

using Xunit;

using Rift.Core.Jobs;
using Rift.Core.Journal;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>
/// M3 plan tests (ADR-032): the typed tool catalogue loads every embedded script, each compiles under IronPython 3.4 and
/// imports only allowed modules, reads never open a transaction and writes always do; routing through <c>op: tool</c> sends
/// reads through the query path and writes and batches through the modify path, with the tool's arguments as <c>inputs</c>.
/// </summary>
public sealed class TypedToolTests : IClassFixture<EngineFixture>, IDisposable
{
    /// <summary>
    /// The typed tools the registry ships (ADR-042: read from the generated <c>docs/pamphlet/tools.json</c>, no list kept by
    /// hand): every implemented Revit tool whose remote operation is <c>tool:&lt;its name&gt;</c>, except result_ref (served by
    /// the server alone) and batch (served by TypedToolOp).
    /// </summary>
    public static readonly string[] Expected = ShippedTypedTools().Select(t => t.Name).ToArray();

    /// <summary>The typed tools of the registry that change the model (<c>never_auto</c>).</summary>
    public static readonly string[] ExpectedWrites = ShippedTypedTools().Where(t => t.Risk == "never_auto").Select(t => t.Name).ToArray();

    /// <summary>Tools whose remote operation looks typed but that the server serves itself (session, logs, files).</summary>
    private static HashSet<string> ServedByTheServer => new(StringComparer.Ordinal)
    {
        "switch_target", "choose_mode", "confirm_change", "export_logs", "export_schedule_csv", "launch_revit",
    };

    internal static IReadOnlyList<(string Name, string Risk, string Wave)> ShippedTypedTools()
    {
        string path = Path.Combine(AppContext.BaseDirectory, "docs", "tools.json");
        JsonNode doc = JsonNode.Parse(File.ReadAllText(path))!;
        return doc["tools"]!.AsArray()
            .Select(t => (Name: t!["name"]!.GetValue<string>(), Risk: t["risk"]!.GetValue<string>(), Wave: t["wave"]!.GetValue<string>(),
                Op: t["remote_op"]!.GetValue<string>(), Status: t["status"]!.GetValue<string>()))
            .Where(t => t.Status == "implemented" && t.Op == "tool:" + t.Name && !t.Name.StartsWith("acad_", StringComparison.Ordinal)
                && t.Name is not "result_ref" and not "batch" && !ServedByTheServer.Contains(t.Name))
            .Select(t => (t.Name, t.Risk, t.Wave))
            .ToArray();
    }

    private readonly EngineFixture _fixture;
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "rift-typed-" + Guid.NewGuid().ToString("N"));

    public TypedToolTests(EngineFixture fixture)
    {
        _fixture = fixture;
    }

    // ── catalogue ────────────────────────────────────────────────────────────────────────────

    [Fact]
    public void The_catalogue_holds_exactly_the_shipped_typed_tools()
    {
        Assert.Equal(Expected.OrderBy(n => n, StringComparer.Ordinal), TypedToolCatalog.Default.Names);
        Assert.True(TypedToolCatalog.PreludeLines > 50);
    }

    public static IEnumerable<object[]> Tools() => TypedToolCatalog.Default.All.Select(t => new object[] { t.Name });

    [Theory]
    [MemberData(nameof(Tools))]
    public void Each_tool_compiles_and_imports_only_allowed_modules(string name)
    {
        TypedTool tool = TypedToolCatalog.Default.Find(name)!;
        CompileResult compiled = _fixture.Engine.Compile(tool.Source, name + ".py", ScriptTrust.Shipped);
        Assert.True(compiled.Ok, name + ": line " + (compiled.Line - TypedToolCatalog.PreludeLines) + " of the tool: " + compiled.Message);
        foreach (Match m in Regex.Matches(tool.Source, @"^\s*(?:import|from)\s+([\w.]+)", RegexOptions.Multiline))
        {
            string top = m.Groups[1].Value.Split('.')[0];
            Assert.Contains(top, ImportGuard.AllowedModules);
            // System.Runtime.CompilerServices alone is let through: a shipped tool needs StrongBox to pass an out or ref
            // argument of the Revit API (NewFootPrintRoof, GetRefGridLines). Interop and Loader stay refused.
            Assert.DoesNotMatch(@"^System\.(Diagnostics|Net|Reflection|Threading|Runtime(?!\.CompilerServices$))", m.Groups[1].Value);
        }
        Assert.DoesNotMatch(@"\.(Save|SaveAs|Close|SynchronizeWithCentral)\(", tool.Source);
        Assert.DoesNotContain("OpenAndActivateDocument", tool.Source, StringComparison.Ordinal);
    }

    [Theory]
    [MemberData(nameof(Tools))]
    public void Reads_never_open_a_transaction_and_writes_always_do(string name)
    {
        TypedTool tool = TypedToolCatalog.Default.Find(name)!;
        string body = tool.Source.Split("# ---- tool body", 2)[1];
        Assert.Contains("result =", body, StringComparison.Ordinal);
        if (tool.Writes)
        {
            // A write either changes the model in one named transaction, or (create_shared_parameter) writes outside the
            // model and must then honour the dry run itself.
            Assert.True(body.Contains("with tx(\"" + name + "\")", StringComparison.Ordinal) || body.Contains("if rift_dry_run", StringComparison.Ordinal), name);
        }
        else
        {
            Assert.DoesNotContain("tx(", body, StringComparison.Ordinal);
            Assert.DoesNotContain("Transaction(", body, StringComparison.Ordinal);
        }
    }

    [Fact]
    public void Acceptance_findings_of_2026_10_16_stay_fixed()
    {
        static string Body(string name) => TypedToolCatalog.Default.Find(name)!.Source.Split("# ---- tool body", 2)[1];

        // Revit refuses {}[]|;<>?`~ in a sheet number: the temporary number of a swap must avoid them.
        Match temp = Regex.Match(Body("renumber_sheets"), "SheetNumber = \"([^\"]*)\"");
        Assert.True(temp.Success);
        Assert.DoesNotMatch(@"[{}\[\]|;<>?`~]", temp.Groups[1].Value);
        // Viewport.Create returns None for an empty view even when CanAddViewToSheet says yes.
        Assert.Contains("if placed is None", Body("place_view_on_sheet"), StringComparison.Ordinal);
        // ReInsert of an existing binding keeps its categories and is refused when schedules lose columns.
        string bind = Body("bind_shared_parameter");
        Assert.Contains("existing.Categories", bind, StringComparison.Ordinal);
        Assert.Contains("schedule_fields()", bind, StringComparison.Ordinal);
        // A material set through the type is reported as a type change.
        Assert.Contains("\"types_changed\"", Body("assign_material_to_element"), StringComparison.Ordinal);
    }

    [Fact]
    public void Writes_and_reads_are_the_ones_the_registry_expects()
    {
        string[] writes = TypedToolCatalog.Default.All.Where(t => t.Writes).Select(t => t.Name).OrderBy(n => n, StringComparer.Ordinal).ToArray();
        Assert.Equal(ExpectedWrites.OrderBy(n => n, StringComparer.Ordinal), writes);
        // The M3 writes accepted in Revit stay writes (a guard against a registry that would quietly downgrade one).
        Assert.Subset(new HashSet<string>(writes, StringComparer.Ordinal), new HashSet<string>(StringComparer.Ordinal)
        {
            "create_sheet", "delete_elements", "set_element_parameters", "create_family", "set_type_layers", "unload_family",
        });
    }

    [Theory]
    [InlineData("create_family")]
    [InlineData("edit_family")]
    public void The_family_tools_run_their_body_with_the_assistants_trust_through_rift_family(string name)
    {
        TypedTool tool = TypedToolCatalog.Default.Find(name)!;
        string body = tool.Source.Split("# ---- tool body", 2)[1];
        // ADR-041: the body written by the assistant is exec'd under the assistant's trust (policy and façade in Heimdall).
        Assert.True(tool.RunsAsAgent);
        Assert.Contains("import rift_family as F", body, StringComparison.Ordinal);
        Assert.Contains("exec(str(body), ns)", body, StringComparison.Ordinal);
        // The family document is created or opened through the prelude, flexed, saved only through save_as (declared path), loaded.
        Assert.Contains("F.flex(fdoc)", body, StringComparison.Ordinal);
        Assert.Contains("F.save_as(fdoc", body, StringComparison.Ordinal);
        Assert.Contains("F.load(fdoc, doc", body, StringComparison.Ordinal);
        // A family already in the model is never reloaded over without overwrite.
        Assert.Contains("already in the model", body, StringComparison.Ordinal);
        // Compiles under the assistant's trust for a modify run (no refused name in the tool itself).
        CompileResult agent = _fixture.Engine.Compile(tool.Source, name + ".py", ScriptTrust.Agent, RunPurpose.Modify);
        Assert.True(agent.Ok, agent.Message);
    }

    [Fact]
    public void Only_the_family_tools_run_as_the_assistant()
    {
        Assert.Equal(new[] { "create_family", "edit_family" },
            TypedToolCatalog.Default.All.Where(t => t.RunsAsAgent).Select(t => t.Name).OrderBy(n => n, StringComparer.Ordinal));
    }

    [Fact]
    public void Set_type_layers_validates_before_the_transaction_and_checks_the_structure()
    {
        string body = TypedToolCatalog.Default.Find("set_type_layers")!.Source.Split("# ---- tool body", 2)[1];
        Assert.True(body.IndexOf("thickness_mm must be positive", StringComparison.Ordinal) < body.IndexOf("with tx(", StringComparison.Ordinal));
        Assert.Contains("cs.IsValid(doc", body, StringComparison.Ordinal);
        Assert.Contains("SetNumberOfShellLayers", body, StringComparison.Ordinal);
    }

    [Fact]
    public void The_prelude_is_a_module_not_a_tool()
    {
        Assert.Null(TypedToolCatalog.Default.Find("_family"));
        Assert.Contains("def box(", FamilyPrelude.Source, StringComparison.Ordinal);
        Assert.Contains("def label_dim(", FamilyPrelude.Source, StringComparison.Ordinal);
        Assert.Contains("def save_as(", FamilyPrelude.Source, StringComparison.Ordinal);
    }

    [Fact]
    public void Only_two_writes_are_marked_as_deleting()
    {
        // ADR-043: an M8 fragment declares its deleting writes itself (Fragment.deletes, checked by test_fragments.py); the
        // pre-M8 list stays fixed here.
        var m8 = ShippedTypedTools().Where(t => t.Wave == "M8").Select(t => t.Name).ToHashSet(StringComparer.Ordinal);
        string[] deletes = TypedToolCatalog.Default.All.Where(t => t.Deletes && !m8.Contains(t.Name)).Select(t => t.Name).OrderBy(n => n, StringComparer.Ordinal).ToArray();
        Assert.Equal(new[] { "remove_parameter_binding", "unload_family" }, deletes);
        Assert.All(TypedToolCatalog.Default.All.Where(t => t.Deletes), t => Assert.True(t.Writes, t.Name));
    }

    [Fact]
    public void The_deleting_tools_count_what_they_touch_before_deleting()
    {
        static string Body(string name) => TypedToolCatalog.Default.Find(name)!.Source.Split("# ---- tool body", 2)[1];

        string binding = Body("remove_parameter_binding");
        Assert.Contains("\"elements_with_value\"", binding, StringComparison.Ordinal);
        Assert.True(binding.IndexOf("elements[c.Name]", StringComparison.Ordinal) < binding.IndexOf("with tx(", StringComparison.Ordinal));
        // Revit 2026: a rebinding drops schedule columns, so a partial removal compares the schedules and refuses.
        Assert.Contains("unexpected", binding, StringComparison.Ordinal);
        string family = Body("unload_family");
        Assert.Contains("IsInPlace", family, StringComparison.Ordinal);
        Assert.Contains("expected_instances", family, StringComparison.Ordinal);
        Assert.Contains("SubTransaction", family, StringComparison.Ordinal);
        Assert.Contains("\"deleted_by_category\"", family, StringComparison.Ordinal);
    }

    [Fact]
    public void A_script_without_its_header_is_a_build_error()
    {
        var bad = new TypedToolCatalog(new[] { new TypedTool("x", false, "result = 1\n") });
        Assert.NotNull(bad.Find("x"));
        Assert.Throws<InvalidOperationException>(() => TypedToolCatalog.Load(typeof(TypedToolTests).Assembly));
    }

    // ── routing ──────────────────────────────────────────────────────────────────────────────

    private sealed class Host : IRunHost
    {
        public Host()
        {
            Doc = new RunModifyOpTests.FakeDocument(Write);
            Target = new RunTarget(new object(), new object(), null, Doc, "PLAN_SANDBOX", @"C:\w\PLAN_SANDBOX.rvt", "sandbox");
        }

        public RunQueryOpTests.FakeGuard Read { get; } = new();

        public RunModifyOpTests.FakeWriteGuard Write { get; } = new();

        public RunModifyOpTests.FakeDocument Doc { get; }

        public RunTarget Target { get; }

        public IReadOnlyDictionary<string, object?> Extras { get; } = new Dictionary<string, object?>();

        public ForeignConverter? Converter => null;

        public IRunGuard CreateGuard() => Read;

        public IWriteGuard CreateWriteGuard() => Write;

        public Asker AskDialog { get; } = new();

        public IAskDialog? Ask => AskDialog;
    }

    private sealed class Asker : IAskDialog
    {
        public int Asked { get; private set; }

        public AskResult Ask(string title, ChangeReceipt changes)
        {
            Asked++;
            return AskResult.Keep;
        }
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

    private static readonly TypedToolCatalog s_inline = new(new[]
    {
        new TypedTool("echo", false, "# rift-tool: read\nresult = {'got': inputs.get('x'), 'title': doc.Title}\n"),
        new TypedTool("touch", true, "# rift-tool: write\ndoc.Change(int(inputs['id']), 'Views')\nresult = {'touched': inputs['id']}\n"),
        new TypedTool("make", true, "# rift-tool: write\ndoc.Add(int(inputs['id']), 'Sheets')\nresult = {'made': inputs['id']}\n"),
        new TypedTool("boom", true, "# rift-tool: write\ndoc.Add(1, 'Views')\nraise ValueError('template not found')\n"),
        // A typed refusal, as refusal() of _common.py raises it: a ValueError that carries rift_refusal.
        new TypedTool("picky", true, "# rift-tool: write\ne = ValueError(\"view 'Level 1' is ambiguous\")\n"
            + "e.rift_refusal = {'kind': 'ambiguous', 'candidates': [{'id': 101, 'name': 'Level 1', 'type': 'FloorPlan'}, {'id': 102, 'name': 'Level 1'}]}\nraise e\n"),
        new TypedTool("peek", false, "# rift-tool: read\ne = ValueError(\"argument 'view' is required\")\ne.rift_refusal = {'kind': 'bad_argument', 'argument': 'view'}\nraise e\n"),
        new TypedTool("drop", true, "# rift-tool: write deletes\ndoc.Change(int(inputs['id']), 'Views')\nresult = {'dropped': inputs['id']}\n", Deletes: true),
        new TypedTool("fam", true, "# rift-tool: write agent\ndoc.Add(int(inputs['id']), 'Sheets')\nexec(str(inputs['body']), {})\nresult = {'ran': True}\n", RunsAsAgent: true),
    });

    private RequestRouter Router(Host host)
    {
        IScriptEngine e = _fixture.Engine;
        var jobs = new JobTable(TimeSpan.FromMinutes(1));
        var journal = new RunJournal(Path.Combine(_dir, "runs"), new RedactionContext("someone", "somehost"), TimeSpan.FromDays(14), FileLog.Null);
        var run = new RunQueryOp(() => e, () => host, journal, FileLog.Null);
        return new RequestRouter(new IOperationHandler[] { run, new ToolOp(new IToolHandler[] { new TypedToolOp(s_inline, run) }) },
            jobs, new Runner(), () => new TargetInfo(1, 1, null), FileLog.Null, TimeSpan.FromSeconds(10), TimeSpan.FromSeconds(60));
    }

    private static ResponseEnvelope Tool(RequestRouter router, string name, JsonObject inputs, JsonObject? write = null, bool expected = true)
    {
        var args = new JsonObject { ["name"] = name, ["inputs"] = inputs };
        foreach (KeyValuePair<string, JsonNode?> kv in write ?? new JsonObject())
        {
            args[kv.Key] = kv.Value?.DeepClone();
        }
        var body = new JsonObject
        {
            ["v"] = "2.0", ["id"] = "t", ["op"] = "tool", ["timeout_s"] = 60, ["args"] = args,
            ["expected_document"] = expected ? new JsonObject { ["title"] = "PLAN_SANDBOX" } : null,
            ["client"] = new JsonObject { ["mode"] = "heimdall" },
        };
        return router.Handle(Encoding.UTF8.GetBytes(body.ToJsonString()), CancellationToken.None);
    }

    [Fact]
    public void A_read_tool_runs_under_the_read_guard_with_its_arguments()
    {
        var host = new Host();
        ResponseEnvelope r = Tool(Router(host), "echo", new JsonObject { ["x"] = 7 });
        Assert.Equal("ok", r.Status);
        Assert.False(r.Result!["writes"]!.GetValue<bool>());
        Assert.Equal(7L, r.Result["result"]!["got"]!.GetValue<long>());
        Assert.Equal("PLAN_SANDBOX", r.Result["result"]!["title"]!.GetValue<string>());
        Assert.Equal("ok", r.Result["run"]!["outcome"]!.GetValue<string>());
        Assert.Equal((1, 1), (host.Read.Armed, host.Read.Disarmed));
        Assert.Equal(0, host.Write.Armed);
    }

    [Fact]
    public void A_write_tool_is_a_dry_run_by_default_and_needs_the_expected_document()
    {
        var host = new Host();
        RequestRouter router = Router(host);
        ResponseEnvelope refused = Tool(router, "touch", new JsonObject { ["id"] = 5 }, expected: false);
        Assert.Equal(ErrorCodes.ExpectedDocumentRequired, refused.Error!.Code);

        ResponseEnvelope dry = Tool(router, "touch", new JsonObject { ["id"] = 5 });
        Assert.Equal("ok", dry.Status);
        Assert.True(dry.Result!["writes"]!.GetValue<bool>());
        Assert.Equal("rolled_back", dry.Result["run"]!["outcome"]!.GetValue<string>());
        Assert.Equal("dry_run", dry.Result["run"]!["reason"]!.GetValue<string>());
        Assert.Equal(1, dry.Result["run"]!["changes"]!["modified"]!.GetValue<int>());
        Assert.Equal(5L, dry.Result["result"]!["touched"]!.GetValue<long>());
        Assert.Equal("touch", host.Write.ArmedTitle);

        ResponseEnvelope kept = Tool(router, "touch", new JsonObject { ["id"] = 6 }, new JsonObject { ["dry_run"] = false });
        Assert.Equal("committed", kept.Result!["run"]!["outcome"]!.GetValue<string>());
        Assert.True(host.Write.KeepAsked);
    }

    [Theory]
    [InlineData("drop")]
    [InlineData("batch")]
    public void A_tool_that_deletes_keeps_the_requested_policy_and_shows_nothing_in_revit(string name)
    {
        var host = new Host();
        JsonObject inputs = name == "batch"
            ? new JsonObject
            {
                ["items"] = new JsonArray
                {
                    new JsonObject { ["tool"] = "touch", ["inputs"] = new JsonObject { ["id"] = 1 } },
                    new JsonObject { ["tool"] = "drop", ["inputs"] = new JsonObject { ["id"] = 2 } },
                },
            }
            : new JsonObject { ["id"] = 2 };
        RequestRouter router = Router(host);
        ResponseEnvelope dry = Tool(router, name, (JsonObject)inputs.DeepClone(), new JsonObject { ["policy"] = "auto" });
        Assert.Equal("rolled_back", dry.Result!["run"]!["outcome"]!.GetValue<string>());
        Assert.Equal(0, host.AskDialog.Asked);

        ResponseEnvelope kept = Tool(router, name, inputs, new JsonObject { ["dry_run"] = false, ["policy"] = "auto" });
        // ADR-037: the agreement before deleting is asked in the chat by the server (Heimdall); the add-in runs it as requested.
        Assert.Equal("auto", kept.Result!["run"]!["policy_applied"]!.GetValue<string>());
        Assert.Equal("auto", kept.Result["run"]!["policy_requested"]!.GetValue<string>());
        Assert.Equal(0, host.AskDialog.Asked);
        Assert.Equal("committed", kept.Result["run"]!["outcome"]!.GetValue<string>());
    }

    [Fact]
    public void A_write_tool_that_does_not_delete_keeps_the_requested_policy()
    {
        var host = new Host();
        ResponseEnvelope kept = Tool(Router(host), "touch", new JsonObject { ["id"] = 3 }, new JsonObject { ["dry_run"] = false });
        Assert.Equal("auto", kept.Result!["run"]!["policy_applied"]!.GetValue<string>());
        Assert.Equal(0, host.AskDialog.Asked);
    }

    [Fact]
    public void A_failing_write_tool_rolls_back_with_its_message_in_the_details()
    {
        var host = new Host();
        ResponseEnvelope r = Tool(Router(host), "boom", new JsonObject(), new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.ScriptError, r.Error!.Code);
        Assert.Contains("template not found", r.Result!["error"]!["message"]!.GetValue<string>(), StringComparison.Ordinal);
        Assert.False(host.Write.KeepAsked);
        // A real failure: no kind in the details.
        Assert.Null(r.Result["kind"]);
        Assert.Null(r.Result["candidates"]);
    }

    [Fact]
    public void A_tool_that_refuses_says_why_in_the_details_of_script_error()
    {
        var host = new Host();
        RequestRouter router = Router(host);
        ResponseEnvelope write = Tool(router, "picky", new JsonObject(), new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.ScriptError, write.Error!.Code);
        Assert.Equal("error", write.Result!["outcome"]!.GetValue<string>());
        Assert.Equal("ValueError", write.Result["error"]!["type"]!.GetValue<string>());
        Assert.Equal("ambiguous", write.Result["kind"]!.GetValue<string>());
        Assert.Equal("[{\"id\":101,\"name\":\"Level 1\",\"type\":\"FloorPlan\"},{\"id\":102,\"name\":\"Level 1\"}]", write.Result["candidates"]!.ToJsonString());
        Assert.False(host.Write.KeepAsked);

        ResponseEnvelope read = Tool(router, "peek", new JsonObject());
        Assert.Equal(ErrorCodes.ScriptError, read.Error!.Code);
        Assert.Equal("bad_argument", read.Result!["kind"]!.GetValue<string>());
        Assert.Equal("view", read.Result["argument"]!.GetValue<string>());
        Assert.Null(read.Result["candidates"]);
    }

    [Fact]
    public void A_refusal_inside_a_batch_keeps_its_kind()
    {
        var host = new Host();
        var items = new JsonArray
        {
            new JsonObject { ["tool"] = "touch", ["inputs"] = new JsonObject { ["id"] = 1 } },
            new JsonObject { ["tool"] = "picky", ["inputs"] = new JsonObject() },
        };
        ResponseEnvelope r = Tool(Router(host), "batch", new JsonObject { ["items"] = items }, new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.ScriptError, r.Error!.Code);
        Assert.Equal("ambiguous", r.Result!["kind"]!.GetValue<string>());
        Assert.Equal(2, r.Result["candidates"]!.AsArray().Count);
        Assert.False(host.Write.KeepAsked);
    }

    [Fact]
    public void A_batch_chains_write_tools_in_one_modify_run()
    {
        var host = new Host();
        var items = new JsonArray
        {
            new JsonObject { ["tool"] = "touch", ["inputs"] = new JsonObject { ["id"] = 1 } },
            new JsonObject { ["tool"] = "make", ["inputs"] = new JsonObject { ["id"] = 2 } },
            new JsonObject { ["tool"] = "touch", ["inputs"] = new JsonObject { ["id"] = 3 } },
        };
        ResponseEnvelope r = Tool(Router(host), "batch", new JsonObject { ["items"] = items }, new JsonObject { ["dry_run"] = false });
        Assert.Equal("ok", r.Status);
        Assert.Equal("committed", r.Result!["run"]!["outcome"]!.GetValue<string>());
        JsonArray results = r.Result["result"]!["items"]!.AsArray();
        Assert.Equal(new[] { "touch", "make", "touch" }, results.Select(x => x!["tool"]!.GetValue<string>()));
        Assert.Equal(2, r.Result["run"]!["changes"]!["modified"]!.GetValue<int>());
        Assert.Equal(1, r.Result["run"]!["changes"]!["added"]!.GetValue<int>());
        Assert.Equal(1, host.Write.Armed);
        Assert.StartsWith("batch: touch, make", host.Write.ArmedTitle, StringComparison.Ordinal);
    }

    [Fact]
    public void A_batch_with_a_failing_item_keeps_nothing()
    {
        var host = new Host();
        var items = new JsonArray
        {
            new JsonObject { ["tool"] = "touch", ["inputs"] = new JsonObject { ["id"] = 1 } },
            new JsonObject { ["tool"] = "boom", ["inputs"] = new JsonObject() },
        };
        ResponseEnvelope r = Tool(Router(host), "batch", new JsonObject { ["items"] = items }, new JsonObject { ["dry_run"] = false });
        Assert.Equal(ErrorCodes.ScriptError, r.Error!.Code);
        Assert.False(host.Write.KeepAsked);
    }

    [Theory]
    [InlineData("echo")]
    [InlineData("nope")]
    public void A_batch_accepts_only_typed_write_tools(string tool)
    {
        var host = new Host();
        var items = new JsonArray { new JsonObject { ["tool"] = tool, ["inputs"] = new JsonObject() } };
        ResponseEnvelope r = Tool(Router(host), "batch", new JsonObject { ["items"] = items });
        Assert.Equal("refused", r.Status);
        Assert.Equal(ErrorCodes.BadRequest, r.Error!.Code);
        Assert.Equal(0, host.Write.Armed);
    }

    [Fact]
    public void R1_batch_refuses_a_tool_that_runs_the_assistants_code()
    {
        // Field-delivery audit R1: batch runs its items with the shipped trust, so a body written by the assistant
        // (create_family, edit_family) would escape the Heimdall policy there. Such an item is refused before anything runs.
        var host = new Host();
        var items = new JsonArray
        {
            new JsonObject { ["tool"] = "touch", ["inputs"] = new JsonObject { ["id"] = 1 } },
            new JsonObject { ["tool"] = "fam", ["inputs"] = new JsonObject { ["id"] = 2, ["body"] = "x = (1).__class__.__mro__" } },
        };
        ResponseEnvelope r = Tool(Router(host), "batch", new JsonObject { ["items"] = items }, new JsonObject { ["dry_run"] = false });
        Assert.Equal("refused", r.Status);
        Assert.Equal(ErrorCodes.BadRequest, r.Error!.Code);
        Assert.Contains("create_family and edit_family cannot run inside batch; call them on their own", r.Error.Message, StringComparison.Ordinal);
        Assert.Contains("'fam'", r.Error.Message, StringComparison.Ordinal);
        Assert.Equal(0, host.Write.Armed);
    }

    [Fact]
    public void An_unknown_typed_tool_is_refused_with_the_list()
    {
        ResponseEnvelope r = Tool(Router(new Host()), "nope", new JsonObject());
        Assert.Equal("refused", r.Status);
        Assert.Contains("echo", r.Error!.Message, StringComparison.Ordinal);
        Assert.Contains("batch", r.Error.Message, StringComparison.Ordinal);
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
