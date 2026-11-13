// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting;
using Rift.Scripting.AutoCad;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>ADR-044 (M8, domain autocad): AutoCAD's guarded writes, tested without AutoCAD.</summary>
public sealed class AcadWriteTests : IDisposable
{
    private static readonly TypedToolCatalog s_acad = TypedToolCatalog.Load(typeof(TypedToolCatalog).Assembly, HostProfile.AutoCad);

    private readonly IronPythonEngine _engine =
        new(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"), HostProfile.AutoCad);

    public void Dispose() => _engine.Dispose();

    // ── receipt ────────────────────────────────────────────────────────────────────────────────

    [Fact]
    public void Receipt_counts_by_class_and_by_layer_with_handles()
    {
        ChangeReceipt r = AcadReceipt.From(new[]
        {
            new AcadObjectState("2A", "LINE", "A-WALL", IsNew: true, IsErased: false, IsModified: true),
            new AcadObjectState("2B", "LINE", "A-WALL", IsNew: true, IsErased: false, IsModified: true),
            new AcadObjectState("1F", "CIRCLE", "0", IsNew: false, IsErased: false, IsModified: true),
            new AcadObjectState("10", "LAYER", null, IsNew: false, IsErased: true, IsModified: true),
            new AcadObjectState("30", "TEXT", "A", IsNew: true, IsErased: true, IsModified: true),   // created and erased: not counted
            new AcadObjectState("40", "LINE", "A", IsNew: false, IsErased: false, IsModified: false), // only read
            new AcadObjectState("2a", "LINE", "A-WALL", IsNew: true, IsErased: false, IsModified: true), // same handle twice
        }, 1);
        Assert.Equal((2, 1, 1), (r.Added, r.Modified, r.Deleted));
        Assert.Equal(new CategoryChanges(2, 0, 0), r.ByCategory["LINE"]);
        Assert.Equal(new CategoryChanges(0, 0, 1), r.ByCategory["LAYER"]);
        Assert.Equal(new CategoryChanges(2, 0, 0), r.ByLayer!["A-WALL"]);
        Assert.Equal(new CategoryChanges(0, 0, 1), r.ByLayer![AcadReceipt.NoLayer]);
        JsonObject json = r.ToJson();
        Assert.Equal("2A", json["samples"]![0]!["handle"]!.GetValue<string>());
        Assert.Equal(0x2A, json["samples"]![0]!["id"]!.GetValue<long>());
        Assert.Equal("A-WALL", json["samples"]![0]!["layer"]!.GetValue<string>());
        Assert.Equal(1, json["by_layer"]!["0"]!["modified"]!.GetValue<int>());
    }

    [Fact]
    public void Revit_receipts_keep_their_json()
    {
        JsonObject json = ChangeReceipt.From(new[] { (5L, "Walls", (string?)"W") }, Array.Empty<(long, string, string?)>(), Array.Empty<long>(), 1).ToJson();
        Assert.Null(json["by_layer"]);
        Assert.False(json["samples"]![0]!.AsObject().ContainsKey("handle"));
        Assert.Equal(new[] { "added", "modified", "deleted", "transactions", "by_category", "samples" }, json.Select(kv => kv.Key));
    }

    [Fact]
    public void Receipt_samples_are_capped()
    {
        ChangeReceipt r = AcadReceipt.From(Enumerable.Range(1, 50).Select(i => new AcadObjectState(i.ToString("X", System.Globalization.CultureInfo.InvariantCulture), "LINE", "0", true, false, true)), 1);
        Assert.Equal(50, r.Added);
        Assert.Equal(ChangeReceipt.MaxSamples, r.Samples.Count);
    }

    // ── contexts ───────────────────────────────────────────────────────────────────────────────

    [Theory]
    [InlineData(true, "{\"dry_run\": false}", true)]
    [InlineData(true, "{}", true)]
    [InlineData(true, "{\"dry_run\": true}", false)]
    [InlineData(false, "{\"dry_run\": false}", false)]
    public void Only_a_write_that_is_kept_runs_as_a_command(bool mayWrite, string args, bool command) =>
        Assert.Equal(command, AcadRunContext.InCommandContext(mayWrite, JsonNode.Parse(args) as JsonObject));

    // ── arguments of the operations ────────────────────────────────────────────────────────────

    [Theory]
    [InlineData(@"C:\d\plan.dwg", null)]
    [InlineData(@"C:\d\plan.DXF", null)]
    [InlineData(@"C:\d\gabarit.dwt", "template")]
    [InlineData(@"plan.dwg", "absolute")]
    [InlineData(@"\\?\C:\d\plan.dwg", "absolute")]
    [InlineData(@"C:\d\plan.pdf", ".dwg or .dxf")]
    public void Drawings_to_open_are_absolute_dwg_or_dxf(string path, string? refusal)
    {
        if (refusal is null)
        {
            Assert.Equal(path, AcadArgs.DrawingToOpen(path));
            return;
        }
        OperationException ex = Assert.Throws<OperationException>(() => AcadArgs.DrawingToOpen(path));
        Assert.Equal(ErrorCodes.BadRequest, ex.Code);
        Assert.Contains(refusal, ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Plot_formats_name_their_plotter()
    {
        Assert.Equal(("DWG To PDF.pc3", ".pdf"), AcadArgs.PlotFormat(null));
        Assert.Equal(("DWF6 ePlot.pc3", ".dwf"), AcadArgs.PlotFormat("DWF"));
        Assert.Throws<OperationException>(() => AcadArgs.PlotFormat("png"));
    }

    [Theory]
    [InlineData("{\"operation\": \"reload\", \"names\": [\"X\"]}", "reload", null)]
    [InlineData("{\"operation\": \"attach\", \"path\": \"C:\\\\x\\\\b.dwg\"}", "attach", null)]
    [InlineData("{\"operation\": \"attach\", \"path\": \"b.dwg\"}", null, "absolute")]
    [InlineData("{\"operation\": \"detach\"}", null, "needs names")]
    [InlineData("{\"operation\": \"repath\", \"names\": [\"A\", \"B\"], \"path\": \"C:\\\\x\\\\b.dwg\"}", null, "one name")]
    [InlineData("{\"operation\": \"bind\", \"names\": [\"A\"]}", null, "one of")]
    [InlineData("{\"operation\": \"overlay\", \"path\": \"C:\\\\x\\\\b.dwg\", \"name\": \"a|b\"}", null, "character")]
    public void Xref_operations_check_their_arguments(string json, string? op, string? refusal)
    {
        var inputs = (JsonObject)JsonNode.Parse(json)!;
        if (refusal is null)
        {
            Assert.Equal(op, AcadArgs.Xref(inputs));
            return;
        }
        OperationException ex = Assert.Throws<OperationException>(() => AcadArgs.Xref(inputs));
        Assert.Contains(refusal, ex.Message, StringComparison.Ordinal);
    }

    // ── policy ─────────────────────────────────────────────────────────────────────────────────

    [Theory]
    [InlineData("ReloadXrefs", "acad_edit_xrefs")]
    [InlineData("AttachXref", "acad_edit_xrefs")]
    [InlineData("StartOpenCloseTransaction", "outside the run's transaction")]
    [InlineData("WblockCloneObjects", "outside the run's transaction")]
    public void AutoCad_refuses_what_its_transaction_cannot_take_back(string name, string reason) =>
        Assert.Contains(reason, HostProfile.AutoCad.Reason(name), StringComparison.Ordinal);

    [Fact]
    public void Revit_policy_is_unchanged_by_the_AutoCad_additions() =>
        Assert.DoesNotContain("ReloadXrefs", HostProfile.Revit.Refused);

    [Fact]
    public void An_agent_script_reloading_xrefs_is_refused_before_running()
    {
        CompileResult compiled = _engine.Compile("ids = None\ndb.ReloadXrefs(ids)\n", "<agent-script>", ScriptTrust.Agent, RunPurpose.Modify);
        Assert.False(compiled.Ok);
        Assert.Contains("acad_edit_xrefs", compiled.Message, StringComparison.Ordinal);
    }

    // ── the scripts ───────────────────────────────────────────────────────────────────────────

    public static IEnumerable<object[]> Writes() => s_acad.All.Where(t => t.Writes).Select(t => new object[] { t.Name });

    [Fact]
    public void The_catalogue_holds_the_m8_tools()
    {
        string[] writes = { "acad_create_entities", "acad_edit_layers", "acad_edit_layouts", "acad_erase_entities", "acad_insert_block",
            "acad_purge", "acad_replace_text", "acad_set_block_attributes", "acad_set_entity_properties", "acad_transform_entities" };
        Assert.Equal(writes, s_acad.All.Where(t => t.Writes).Select(t => t.Name).OrderBy(n => n, StringComparer.Ordinal));
        Assert.Equal(new[] { "acad_erase_entities", "acad_purge" }, s_acad.All.Where(t => t.Deletes).Select(t => t.Name).OrderBy(n => n, StringComparer.Ordinal));
        foreach (string read in new[] { "acad_find_text", "acad_get_entities", "acad_get_extents", "acad_get_selection", "acad_list_styles" })
        {
            Assert.False(s_acad.Find(read)!.Writes, read);
        }
    }

    [Theory]
    [MemberData(nameof(Writes))]
    public void Each_AutoCad_write_compiles_and_writes_through_the_guards_transaction(string name)
    {
        TypedTool tool = s_acad.Find(name)!;
        CompileResult compiled = _engine.Compile(tool.Source, name + ".py", ScriptTrust.Shipped);
        Assert.True(compiled.Ok, name + ": line " + (compiled.Line - s_acad.Prelude) + " of the tool: " + compiled.Message);
        foreach (Match m in Regex.Matches(tool.Source, @"^\s*(?:import|from)\s+([\w.]+)", RegexOptions.Multiline))
        {
            Assert.Contains(m.Groups[1].Value.Split('.')[0], ImportGuard.AllowedModules);
        }
        string body = tool.Source.Split("# ---- tool body", 2)[1];
        Assert.Contains("result =", body, StringComparison.Ordinal);
        // The guard owns the one transaction: a tool never opens, commits or aborts one, nor reaches the drawing's life cycle.
        Assert.DoesNotMatch(@"StartTransaction|StartOpenCloseTransaction|\.Commit\(|\.Abort\(", body);
        Assert.DoesNotMatch(@"\.(Save|SaveAs|CloseAndSave|CloseAndDiscard|SendStringToExecute|ReloadXrefs|DetachXref|AttachXref)\(|System\.IO|\bopen\(", body);
        Assert.DoesNotMatch(@"raise Exception\(|^\s*raise\s*$", body);
        // Arguments are read and checked before the first object is changed (a refusal changes nothing).
        int firstWrite = FirstIndex(body, @"\.Erase\(|AppendEntity|append\(target|\.TransformBy\(|\.Add\(rec\)|CreateLayout|RenameLayout|\.TextString = |\.Contents = |\.Layer = ");
        int lastArg = LastIndex(body, @"\barg\(|handles_arg\(");
        Assert.True(firstWrite < 0 || lastArg < firstWrite, name + ": an argument is read after the first change");
        // Text written into the drawing is cleaned (ADR-042 §10).
        if (Regex.IsMatch(body, @"TextString = |Contents = "))
        {
            Assert.Contains("clean_text(", body, StringComparison.Ordinal);
        }
    }

    [Fact]
    public void The_prelude_reads_through_the_guards_own_wrapper()
    {
        string prelude = s_acad.Find("acad_list_layers")!.Source.Split("# ---- tool body", 2)[0];
        Assert.Contains("t = rift_tx", prelude, StringComparison.Ordinal);
    }

    private static int FirstIndex(string text, string pattern)
    {
        Match m = Regex.Match(text, pattern);
        return m.Success ? m.Index : -1;
    }

    private static int LastIndex(string text, string pattern)
    {
        MatchCollection ms = Regex.Matches(text, pattern);
        return ms.Count == 0 ? -1 : ms[^1].Index;
    }
}
