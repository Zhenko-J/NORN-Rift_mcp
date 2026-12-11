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
/// Level elevations and view templates of the shipped scripts out of Revit (R9, R10). The Revit objects are Python
/// stand-ins; the levels sit in a project whose Elevation Base makes <c>Level.Elevation</c> differ from
/// <c>Level.ProjectElevation</c> by a fixed 1000 mm.
/// </summary>
public sealed class ScriptLevelTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptLevelTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
MM = 304.8
OFFSET = 1000.0 / MM
created_at = []
class Level(object):
    all = []
    def __init__(self, name, internal_mm):
        self.Name = name
        self.ProjectElevation = internal_mm / MM
        self.Elevation = self.ProjectElevation - OFFSET
        self.Id = 100 + len(Level.all)
        Level.all.append(self)
    @staticmethod
    def Create(d, e):
        created_at.append(e)
        return Level('New', e * MM)
class ViewFamily(object):
    FloorPlan = 'FloorPlan'
    CeilingPlan = 'CeilingPlan'
class ViewFamilyType(object):
    def __init__(self, fam, i):
        self.ViewFamily = fam
        self.Id = i
class Template(object):
    def __init__(self, name, fam, i):
        self.Name = name
        self.fam = fam
        self.Id = i
class ViewPlan(object):
    def __init__(self, fam, n):
        self.fam = fam
        self.Name = fam + ' ' + str(n)
        self.ViewType = fam
        self.Id = 500 + n
        self._tid = -1
    @staticmethod
    def Create(d, tid, lid):
        plans_made.append(tid)
        return ViewPlan('CeilingPlan' if tid == 2 else 'FloorPlan', len(plans_made))
    def IsValidViewTemplate(self, tid):
        return any(t.Id == tid and t.fam == self.fam for t in templates)
    @property
    def ViewTemplateId(self):
        return self._tid
    @ViewTemplateId.setter
    def ViewTemplateId(self, tid):
        if not self.IsValidViewTemplate(tid):
            raise Exception('The view template is not valid for this view')
        self._tid = tid
plans_made = []
templates = [Template('Floor T', 'FloorPlan', 900), Template('Ceiling T', 'CeilingPlan', 901)]
types = [ViewFamilyType('FloorPlan', 1), ViewFamilyType('CeilingPlan', 2)]
def collect(cls):
    return list(Level.all) if cls is Level else list(types)
def name_of(e):
    return e.Name
def clean_text(v, n=2000):
    return v
def iid(i):
    return i
def arg(key, default=None, required=False):
    return inputs.get(key, default)
def template(ref):
    return [t for t in templates if t.Name == ref][0]
class tx(object):
    def __init__(self, name):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
doc = object()
Level('Ground', 0.0)
Level('One', 5000.0)
";

    private static string Resource(string file)
    {
        using Stream s = typeof(TypedToolCatalog).Assembly.GetManifestResourceStream(TypedToolCatalog.ResourcePrefix + file)!;
        return new StreamReader(s).ReadToEnd().Replace("\r\n", "\n", StringComparison.Ordinal);
    }

    private static string CommonPart(string from, string to)
    {
        string common = Resource("_common.py");
        int a = common.IndexOf(from, StringComparison.Ordinal);
        int b = common.IndexOf(to, a, StringComparison.Ordinal);
        Assert.True(a >= 0 && b > a, "part of _common.py not found: " + from);
        return common[a..b];
    }

    private RunResult Run(string code)
    {
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Shipped, RunPurpose.Modify);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null);
        return _engine.Run(c.Script!, context, TimeSpan.FromSeconds(30), CancellationToken.None);
    }

    private RunResult RunCreateLevel(string inputs) =>
        Run(Fakes + "inputs = " + inputs + "\n" + Resource("create_level.py"));

    // ── R9: one elevation reference, the project coordinates ───────────────────────────────────

    [Fact]
    public void Create_level_compares_and_reports_project_elevations_not_the_elevation_base_ones()
    {
        RunResult r = RunCreateLevel("{'elevation_mm': 5000.0, 'name': 'Two', 'view_plans': False}\n");
        Assert.Null(r.Error);
        JsonNode v = r.Value!;
        Assert.Equal("level 'One' is already at 5000.0 mm", v["warnings"]![0]!.GetValue<string>());
        // elevation_mm keeps the value Revit shows; internal_elevation_mm is the one the input and the points use
        Assert.Equal(4000.0, v["elevation_mm"]!.GetValue<double>());
        Assert.Equal(5000.0, v["internal_elevation_mm"]!.GetValue<double>());
        Assert.Null(v["level_elevation_mm"]);
    }

    [Fact]
    public void List_levels_keeps_the_shown_elevation_and_adds_the_internal_one()
    {
        RunResult r = Run(Fakes + "class ViewPlan(object):\n    pass\nUniq = None\n"
            + "for l in Level.all:\n    l.UniqueId = 'u'\n"
            + "collect_orig = collect\ndef collect(cls):\n    return [] if cls is ViewPlan else collect_orig(cls)\n"
            + Resource("list_levels.py"));
        Assert.Null(r.Error);
        JsonNode one = r.Value![1]!;
        Assert.Equal(4000.0, one["elevation_mm"]!.GetValue<double>());
        Assert.Equal(5000.0, one["internal_elevation_mm"]!.GetValue<double>());
        Assert.Null(one["level_elevation_mm"]);
    }

    [Fact]
    public void The_level_below_a_height_is_found_in_project_coordinates()
    {
        // 4500 mm is under level One (project 5000, shown 4000 here): the level below is Ground.
        RunResult r = Run(Fakes + CommonPart("def levels_by_elevation(", "\n\ndef phase(") + "\nresult = [level(None, 4500).Name, level(None, 5200).Name]\n");
        Assert.Null(r.Error);
        Assert.Equal("[\"Ground\",\"One\"]", r.Value!.ToJsonString());
    }

    // ── R10: a view template only goes to a view it is valid for ───────────────────────────────

    [Fact]
    public void A_floor_plan_template_is_not_forced_on_the_ceiling_plan()
    {
        RunResult r = RunCreateLevel("{'elevation_mm': 8000.0, 'plan_template': 'Floor T'}\n");
        Assert.Null(r.Error);
        string warnings = r.Value!["warnings"]!.ToJsonString();
        Assert.Contains("ceiling_template", warnings, StringComparison.Ordinal);
        Assert.Equal(2, r.Value!["views"]!.AsArray().Count);
    }

    [Fact]
    public void A_ceiling_template_goes_to_the_ceiling_plan_and_a_wrong_one_is_reported()
    {
        RunResult ok = RunCreateLevel("{'elevation_mm': 8000.0, 'plan_template': 'Floor T', 'ceiling_template': 'Ceiling T'}\n");
        Assert.Null(ok.Error);
        Assert.Empty(ok.Value!["warnings"]!.AsArray());

        RunResult wrong = RunCreateLevel("{'elevation_mm': 8000.0, 'plan_template': 'Ceiling T'}\n");
        Assert.Null(wrong.Error);
        Assert.Contains("not valid for the floor plan", wrong.Value!["warnings"]!.ToJsonString(), StringComparison.Ordinal);
    }
}
