// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>
/// The shipped create_assembly script out of Revit (T6 acceptance T-7). The Revit objects are Python stand-ins: an
/// assembly instance whose type only exists once the creating transaction is committed, as in Revit, and whose type
/// name Revit may refuse to set before that.
/// </summary>
public sealed class ScriptAssemblyTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptAssemblyTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
class Id(object):
    def __init__(self, v): self.Value = v
InvalidId = Id(-1)
class ElementId(object):
    InvalidElementId = InvalidId
class XYZ(object):
    X = 0.0; Y = 0.0; Z = 0.0
class Cat(object):
    Id = Id(-2000011); Name = 'Walls'
class Member(object):
    def __init__(self, i): self.Id = Id(i); self.Category = Cat()
class AssemblyType(object): pass
committed = [False]
class Assembly(object):
    Id = Id(500)
    # the type exists once the creating transaction is committed; before, Revit answers the invalid id
    def GetTypeId(self): return Id(3191) if committed[0] else InvalidId
    def GetMemberIds(self): return [Id(1), Id(2)]
    def GetCenter(self): return XYZ()
    @property
    def AssemblyTypeName(self): return 'Assembly 1'
    @AssemblyTypeName.setter
    def AssemblyTypeName(self, v):
        if refuse_name[0]: raise Exception('No valid type for the assembly instance.')
refuse_name = [True]
no_type_after = [False]
class AssemblyInstance(object):
    @staticmethod
    def AreElementsValidForAssembly(d, ids, c): return True
    @staticmethod
    def IsValidNamingCategory(d, c, ids): return True
    @staticmethod
    def Create(d, ids, c): return Assembly()
class tx(object):
    def __init__(self, name): pass
    def __enter__(self): return self
    def __exit__(self, *a):
        committed[0] = not no_type_after[0]
        return False
class Doc(object):
    def Regenerate(self): pass
doc = Doc()
def arg(key, default=None, required=False): return inputs.get(key, default)
def element(r): return Member(r)
def id_list(values): return list(values)
def iid(x): return int(x.Value)
def category(r): return Cat()
def collect(cls): return []
def name_of(e): return e.Name
def clean_text(v, limit=200): return v
def listed(ids, limit=None): return {'count': len(ids), 'ids': list(ids), 'truncated': False}
def pt_mm(p): return [0.0, 0.0, 0.0]
";

    private static string Resource(string file)
    {
        using Stream s = typeof(TypedToolCatalog).Assembly.GetManifestResourceStream(TypedToolCatalog.ResourcePrefix + file)!;
        return new StreamReader(s).ReadToEnd().Replace("\r\n", "\n", StringComparison.Ordinal);
    }

    private RunResult Run(string code)
    {
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Shipped, RunPurpose.Modify);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null);
        return _engine.Run(c.Script!, context, TimeSpan.FromSeconds(30), CancellationToken.None);
    }

    private RunResult CreateAssembly(string extra = "") =>
        Run(Fakes + extra + "inputs = {'elements': [1, 2], 'name': 'Bench'}\n" + Resource("create_assembly.py"));

    // ── T-7: the warning names the type the result names ───────────────────────────────────────

    [Fact]
    public void A_refused_name_warning_cites_the_type_id_the_result_gives_not_minus_one()
    {
        RunResult r = CreateAssembly();
        Assert.Null(r.Error);
        Assert.Equal(3191L, r.Value!["type_id"]!.GetValue<long>());
        string warnings = r.Value!["warnings"]!.ToJsonString();
        Assert.Contains("type 3191", warnings, StringComparison.Ordinal);
        Assert.Contains("No valid type for the assembly instance.", warnings, StringComparison.Ordinal);
        Assert.DoesNotContain("-1", warnings, StringComparison.Ordinal);
    }

    [Fact]
    public void A_refused_name_with_no_type_at_all_says_there_is_none()
    {
        RunResult r = CreateAssembly("no_type_after[0] = True\n");
        Assert.Null(r.Error);
        string warnings = r.Value!["warnings"]!.ToJsonString();
        Assert.DoesNotContain("-1", warnings, StringComparison.Ordinal);
        Assert.Contains("no assembly type", warnings, StringComparison.Ordinal);
    }

    [Fact]
    public void An_accepted_name_gives_no_warning()
    {
        RunResult r = CreateAssembly("refuse_name[0] = False\n");
        Assert.Null(r.Error);
        Assert.Empty(r.Value!["warnings"]!.AsArray());
    }
}
