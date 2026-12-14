// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Xunit;

using Rift.Scripting;
using Rift.Scripting.Python;
using Rift.Scripting.Runs;
using Rift.Scripting.Tools;

namespace Rift.Tests;

/// <summary>
/// The shipped reshape_elements script out of Revit (T6 acceptance T-8). The Revit objects are Python stand-ins: walls
/// driven by a straight location curve, and a joined wall end that Revit puts back on the join when the curve is set.
/// </summary>
public sealed class ScriptReshapeTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptReshapeTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
MM = 304.8
class XYZ(object):
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.X = float(x); self.Y = float(y); self.Z = float(z)
    def Subtract(self, o): return XYZ(self.X - o.X, self.Y - o.Y, self.Z - o.Z)
    def Add(self, o): return XYZ(self.X + o.X, self.Y + o.Y, self.Z + o.Z)
    def Multiply(self, k): return XYZ(self.X * k, self.Y * k, self.Z * k)
    def GetLength(self): return (self.X ** 2 + self.Y ** 2 + self.Z ** 2) ** 0.5
    def DistanceTo(self, o): return self.Subtract(o).GetLength()
def pt(v): return XYZ(v[0] / MM, v[1] / MM, (v[2] / MM) if len(v) > 2 else 0.0)
def pt_mm(p): return [round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1)]
class Line(object):
    IsBound = True
    def __init__(self, a, b): self.a = a; self.b = b
    @staticmethod
    def CreateBound(a, b): return Line(a, b)
    def GetEndPoint(self, i): return self.a if i == 0 else self.b
    @property
    def Length(self): return self.a.DistanceTo(self.b)
class LocationCurve(object):
    def __init__(self, owner, c): self.owner = owner; self._c = c
    @property
    def Curve(self): return self._c
    @Curve.setter
    def Curve(self, c):
        # Revit puts an end that is joined to another wall back on the join
        if self.owner.joined_end is not None:
            e = self.owner.joined_end
            c = Line.CreateBound(self._c.GetEndPoint(0), c.GetEndPoint(1)) if e == 0 else Line.CreateBound(c.GetEndPoint(0), self._c.GetEndPoint(1))
        self._c = c
    def get_ElementsAtJoin(self, i):
        return [self.owner.neighbour] if i == self.owner.joined_end and self.owner.neighbour is not None else []
class Element(object):
    Pinned = False
    GroupId = -1
    def __init__(self, i): self.Id = i
class Wall(Element):
    def __init__(self, i, a, b):
        Element.__init__(self, i)
        self.joined_end = None; self.neighbour = None
        self.Location = LocationCurve(self, Line.CreateBound(pt(a), pt(b)))
class CurveElement(Element): pass
class ImageInstance(Element): pass
class Grid(Element): pass
class ReferencePlane(Element): pass
class Duct(Element): pass
class Pipe(Element): pass
class MechanicalUtils(object): pass
class PlumbingUtils(object): pass
class WallUtils(object): pass
class ElementTransformUtils(object): pass
class Transform(object): pass
by_id = {}
def elements_of(ids): return [by_id[i] for i in ids]
def element(i, what=None): return by_id[i]
def iid(i): return i
def cat_name(e): return type(e).__name__
def listed(ids, limit=None): return {'count': len(ids), 'ids': list(ids), 'truncated': False}
def arg(key, default=None, required=False): return inputs.get(key, default)
class tx(object):
    def __init__(self, name): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
class Doc(object):
    def Regenerate(self): pass
    def GetElement(self, i): return None
doc = Doc()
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

    // The script imports the Mechanical and Plumbing namespaces of Revit: the stand-ins above replace them.
    private static string Script() => string.Join('\n',
        Resource("reshape_elements.py").Split('\n').Where(l => !l.StartsWith("from Autodesk.", StringComparison.Ordinal)));

    private RunResult Extend(string setup, string inputs) =>
        Run(Fakes + "by_id[1] = Wall(1, [0, 0], [3000, 0])\nby_id[9] = Wall(9, [5000, -500], [5000, 500])\n" + setup
            + "inputs = " + inputs + "\n" + Script());

    // ── T-8: an end Revit keeps on its join ────────────────────────────────────────────────────

    [Fact]
    public void Extending_a_free_end_to_a_boundary_moves_it_without_warning()
    {
        RunResult r = Extend("", "{'operation': 'extend_to', 'element_ids': [1], 'boundary': 9}");
        Assert.Null(r.Error);
        Assert.Equal(5000.0, r.Value!["changes"]![0]!["after"]!["to_mm"]![0]!.GetValue<double>());
        Assert.Empty(r.Value!["warnings"]!.AsArray());
    }

    [Fact]
    public void An_end_joined_to_another_wall_that_Revit_keeps_on_the_join_is_not_reported_as_a_silent_success()
    {
        RunResult r = Extend("by_id[1].joined_end = 1\nby_id[1].neighbour = Wall(7, [3000, 0], [3000, 2000])\nby_id[7] = by_id[1].neighbour\n",
            "{'operation': 'extend_to', 'element_ids': [1], 'boundary': 9}");
        Assert.Null(r.Error);
        JsonNode change = r.Value!["changes"]![0]!;
        Assert.Equal(change["before"]!["to_mm"]!.ToJsonString(), change["after"]!["to_mm"]!.ToJsonString());
        string warnings = r.Value!["warnings"]!.ToJsonString();
        Assert.Contains("end joined to wall 7", warnings, StringComparison.Ordinal);
        Assert.Contains("disallow the join or extend the other end", warnings, StringComparison.Ordinal);
    }

    [Fact]
    public void An_end_that_did_not_move_without_a_join_still_says_so()
    {
        RunResult r = Extend("by_id[1].joined_end = 1\n", "{'operation': 'extend_to', 'element_ids': [1], 'boundary': 9}");
        Assert.Null(r.Error);
        string warnings = r.Value!["warnings"]!.ToJsonString();
        Assert.Contains("element 1 not extended", warnings, StringComparison.Ordinal);
        Assert.DoesNotContain("joined to wall", warnings, StringComparison.Ordinal);
    }
}
