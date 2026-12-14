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
/// The shipped place_view_on_sheet script out of Revit (T6 acceptance T-11). The Revit objects are Python stand-ins: a
/// sheet, a plan and a schedule, and the two creators that take the point differently (a viewport by its centre, a
/// schedule instance by its top-left corner).
/// </summary>
public sealed class ScriptPlaceViewTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptPlaceViewTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
MM = 304.8
class XYZ(object):
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.X = float(x); self.Y = float(y); self.Z = float(z)
class Id(object):
    def __init__(self, v): self.Value = v
class View(object):
    IsTemplate = False
    def __init__(self, i, name): self.Id = Id(i); self.Name = name
class ViewSheet(View):
    SheetNumber = 'A101'
class ViewPlan(View): pass
class ViewSchedule(View): pass
class Placed(object):
    def __init__(self, i): self.Id = Id(i)
points = []
class Viewport(object):
    @staticmethod
    def CanAddViewToSheet(d, s, v): return True
    @staticmethod
    def Create(d, s, v, p):
        points.append(('viewport', p.X * MM, p.Y * MM)); return Placed(900)
class ScheduleSheetInstance(object):
    @staticmethod
    def Create(d, s, v, p):
        points.append(('schedule', p.X * MM, p.Y * MM)); return Placed(901)
sheet = ViewSheet(5, 'Plans')
plan = ViewPlan(6, 'Level 1')
schedule = ViewSchedule(7, 'Doors')
def collect(cls):
    return {'ViewSheet': [sheet], 'View': [sheet, plan, schedule]}[cls.__name__]
def find_one(items, ref, what):
    for i in items:
        if i.Name == ref or str(i.Id.Value) == str(ref): return i
    raise ValueError('none')
def arg(key, default=None, required=False): return inputs.get(key, default)
def iid(i): return i.Value
class tx(object):
    def __init__(self, name): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
doc = object()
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

    private RunResult Place(string view) =>
        Run(Fakes + "inputs = {'view': '" + view + "', 'sheet': 'A101', 'x_mm': 400, 'y_mm': 300}\n" + Resource("place_view_on_sheet.py"));

    // ── T-11: what the point means depends on the kind of view ─────────────────────────────────

    [Fact]
    public void A_view_is_placed_by_its_centre_and_the_receipt_says_so()
    {
        RunResult r = Place("Level 1");
        Assert.Null(r.Error);
        Assert.Equal("center", r.Value!["anchor"]!.GetValue<string>());
        Assert.Equal(400.0, r.Value!["x_mm"]!.GetValue<double>());
        Assert.Equal(300.0, r.Value!["y_mm"]!.GetValue<double>());
    }

    [Fact]
    public void A_schedule_is_placed_by_its_top_left_corner_and_the_receipt_says_so()
    {
        RunResult r = Place("Doors");
        Assert.Null(r.Error);
        Assert.Equal("top_left", r.Value!["anchor"]!.GetValue<string>());
        Assert.Equal(400.0, r.Value!["x_mm"]!.GetValue<double>());
        Assert.Equal(300.0, r.Value!["y_mm"]!.GetValue<double>());
    }
}
