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
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>M6 test 8 (ADR-038): AutoCAD's typed tools live in their own catalogue, apart from Revit's.</summary>
public sealed class AcadToolTests : IDisposable
{
    private static readonly string[] s_tranche3 =
    {
        "acad_describe_drawing", "acad_find_entities", "acad_list_blocks", "acad_list_layers", "acad_list_layouts", "acad_list_xrefs",
    };

    private static readonly TypedToolCatalog s_acad = TypedToolCatalog.Load(typeof(TypedToolCatalog).Assembly, HostProfile.AutoCad);

    private readonly IronPythonEngine _engine =
        new(Array.Empty<System.Reflection.Assembly>(), Path.Combine(AppContext.BaseDirectory, "lib"), HostProfile.AutoCad);

    public void Dispose() => _engine.Dispose();

    [Fact]
    public void AutoCad_catalogue_holds_the_acad_tools_and_Revit_none_of_them()
    {
        // M8 (ADR-044) adds AutoCAD writes and reads: the six reads of M6 are still there.
        Assert.Subset(new HashSet<string>(s_acad.Names), new HashSet<string>(s_tranche3));
        Assert.All(s_acad.Names, n => Assert.StartsWith("acad_", n, StringComparison.Ordinal));
        Assert.DoesNotContain(TypedToolCatalog.Default.Names, n => n.StartsWith("acad_", StringComparison.Ordinal));
        Assert.DoesNotContain(s_acad.Names, n => TypedToolCatalog.Default.Find(n) is not null);
        Assert.True(s_acad.Prelude > 20);
        Assert.NotEqual(s_acad.Prelude, TypedToolCatalog.Default.Prelude);
        Assert.Equal(TypedToolCatalog.Default.Prelude, TypedToolCatalog.PreludeLines);
    }

    public static IEnumerable<object[]> Tools() => s_acad.All.Where(t => !t.Writes).Select(t => new object[] { t.Name });

    [Theory]
    [MemberData(nameof(Tools))]
    public void Each_AutoCad_tool_compiles_reads_through_the_guard_and_imports_only_allowed_modules(string name)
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
        Assert.False(tool.Writes, name + " is a read");
        // A read never opens its own transaction, never commits, never opens anything for write, never touches the drawing's life cycle.
        Assert.DoesNotContain("StartTransaction", body, StringComparison.Ordinal);
        Assert.DoesNotContain("Commit", body, StringComparison.Ordinal);
        Assert.DoesNotContain("WRITE", body, StringComparison.Ordinal);
        Assert.DoesNotMatch(@"\.(Save|SaveAs|CloseAndSave|CloseAndDiscard|SendStringToExecute)\(", tool.Source);
    }

    [Fact]
    public void Read_tools_say_they_do_not_write()
    {
        var op = new TypedToolOp(s_acad, null!);
        var request = new RequestEnvelope("2.1", "t", "tool", 30, null, null, new JsonObject { ["name"] = "acad_list_layers" });
        Assert.All(s_tranche3, n => Assert.False(op.MayWrite(n, request)));
        Assert.True(op.MayWrite(TypedToolOp.BatchName, request));
        Assert.True(op.MayWrite("acad_unknown", request));
    }
}
