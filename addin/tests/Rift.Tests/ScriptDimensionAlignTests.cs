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
/// The shipped create_dimension and align_elements scripts out of Revit (R14, R15, R16). The Revit objects are Python
/// stand-ins: a wall whose view geometry holds no line (as in Revit), side faces, family instances whose origin may sit
/// off their centre plane, and a NewAlignment that refuses what Revit refuses.
/// </summary>
public sealed class ScriptDimensionAlignTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptDimensionAlignTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
MM = 304.8
class XYZ(object):
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.X = float(x); self.Y = float(y); self.Z = float(z)
    def Subtract(self, o): return XYZ(self.X - o.X, self.Y - o.Y, self.Z - o.Z)
    def Add(self, o): return XYZ(self.X + o.X, self.Y + o.Y, self.Z + o.Z)
    def Multiply(self, k): return XYZ(self.X * k, self.Y * k, self.Z * k)
    def DotProduct(self, o): return self.X * o.X + self.Y * o.Y + self.Z * o.Z
    def CrossProduct(self, o): return XYZ(self.Y * o.Z - self.Z * o.Y, self.Z * o.X - self.X * o.Z, self.X * o.Y - self.Y * o.X)
    def GetLength(self): return (self.X ** 2 + self.Y ** 2 + self.Z ** 2) ** 0.5
    def Normalize(self):
        l = self.GetLength()
        return XYZ(self.X / l, self.Y / l, self.Z / l)
    def DistanceTo(self, o): return self.Subtract(o).GetLength()
XYZ.BasisZ = XYZ(0, 0, 1)
def pt(v): return XYZ(v[0] / MM, v[1] / MM, (v[2] / MM) if len(v) > 2 else 0.0)
def pt_mm(p): return [round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1)]
class Line(object):
    def __init__(self, a, b):
        self.a = a; self.b = b; self.Reference = None
        self.Direction = b.Subtract(a).Normalize()
    @staticmethod
    def CreateBound(a, b): return Line(a, b)
    def GetEndPoint(self, i): return self.a if i == 0 else self.b
    def Evaluate(self, t, norm): return self.a.Add(self.b.Subtract(self.a).Multiply(t))
class LocationCurve(object):
    def __init__(self, c): self.Curve = c
class LocationPoint(object):
    def __init__(self, p): self.Point = p
class Options(object):
    pass
class Reference(object):
    def __init__(self, tag): self.tag = tag
class ReferenceArray(object):
    def __init__(self): self.items = []
    def Append(self, r): self.items.append(r)
    @property
    def Size(self): return len(self.items)
class Refs(list):
    @property
    def Count(self): return len(self)
class ShellLayerType(object):
    Exterior = 'Exterior'
    Interior = 'Interior'
class HostObjectUtils(object):
    @staticmethod
    def GetSideFaces(w, side): return Refs([Reference(w.name + ':' + side)])
class PlanarFace(object):
    def __init__(self, origin, normal): self.Origin = origin; self.FaceNormal = normal
class Element(object):
    Pinned = False
    def __init__(self, i, name):
        self.Id = i; self.name = name; self.Name = name
    def get_BoundingBox(self, v): return None
class Wall(Element):
    def __init__(self, i, a, b, thick_mm=200.0):
        Element.__init__(self, i, 'wall%d' % i)
        self.Location = LocationCurve(Line.CreateBound(pt(a), pt(b)))
        d = self.Location.Curve.Direction
        self.Orientation = XYZ(-d.Y, d.X, 0.0)
        self.half = thick_mm / 2.0 / MM
    def get_Geometry(self, o): return []  # solids only: no referenceable centreline
    def GetGeometryObjectFromReference(self, r):
        sign = 1.0 if r.tag.endswith('Exterior') else -1.0
        c = self.Location.Curve.GetEndPoint(0)
        return PlanarFace(c.Add(self.Orientation.Multiply(sign * self.half)), self.Orientation.Multiply(sign))
class FamilyInstanceReferenceType(object):
    CenterLeftRight = 'CLR'
    CenterFrontBack = 'CFB'
    Left = 'L'; Right = 'R'; Front = 'F'; Back = 'B'
class FamilyInstance(Element):
    def __init__(self, i, p_mm):
        Element.__init__(self, i, 'fi%d' % i)
        self.Location = LocationPoint(pt(p_mm))
        self.HandOrientation = XYZ(1, 0, 0)
        self.FacingOrientation = XYZ(0, 1, 0)
    def GetReferences(self, kind): return Refs([Reference(self.name + ':' + kind)])
class Grid(Element): pass
class Level(Element): pass
class ReferencePlane(Element): pass
class CurveElement(Element): pass
class ViewType(object):
    DraftingView = 'Drafting'; Legend = 'Legend'; ProjectBrowser = 'Browser'; FloorPlan = 'FloorPlan'
class ViewSchedule(object): pass
class ViewSheet(object): pass
class View3D(object): pass
class ViewPlan(object):
    Name = 'L1'; ViewType = 'FloorPlan'; IsTemplate = False
    ViewDirection = XYZ(0, 0, 1); Origin = XYZ(0, 0, 0); RightDirection = XYZ(1, 0, 0); UpDirection = XYZ(0, 1, 0)
class DimensionStyleType(object):
    Linear = 'Linear'; LinearFixed = 'LinearFixed'
class DimensionType(object): pass
class ElementTypeGroup(object):
    AlignedDimensionType = 'a'; LinearDimensionType = 'l'
by_id = {}
def element(i, what=None): return by_id[i]
def elements_of(ids): return [by_id[i] for i in ids]
def collect(cls): return []
def iid(i): return i
def cat_name(e): return type(e).__name__
def name_of(e): return e.Name
def find_one(items, ref, what): raise ValueError('none')
def listed(ids, limit=None): return {'count': len(ids), 'ids': list(ids), 'truncated': False}
def arg(key, default=None, required=False): return inputs.get(key, default)
the_view = ViewPlan()
def require_document_view(v=None): return the_view
v = the_view
class tx(object):
    def __init__(self, name): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
class SubTransaction(object):
    def __init__(self, d): self.s = 0
    def Start(self): self.s = 1
    def Commit(self): self.s = 2
    def RollBack(self): self.s = 3
    def HasStarted(self): return self.s >= 1
    def HasEnded(self): return self.s >= 2
class Dim(object):
    Id = 9000; NumberOfSegments = 1; Value = 3.0
class Creator(object):
    def __init__(self): self.alignments = []; self.refuse = False; self.dims = []; self.keep = None
    def NewDimension(self, view, line, refs, *t):
        self.dims.append(refs)
        d = Dim()
        if self.keep is not None:  # like Revit: references it cannot dimension are dropped without an error
            d.References = ReferenceArray()
            for r in refs.items[:self.keep]: d.References.Append(r)
        return d
    def NewAlignment(self, view, r1, r2):
        if self.refuse: raise Exception('The references are not parallel or not on the same plane')
        self.alignments.append((r1, r2)); return Element(700 + len(self.alignments), 'alignment')
class Doc(object):
    def __init__(self): self.Create = Creator()
    def Regenerate(self): pass
    def GetDefaultElementTypeId(self, g): return None
doc = Doc()
moved = []
class ElementTransformUtils(object):
    @staticmethod
    def MoveElement(d, i, vec): moved.append([i, round(vec.X * MM, 1), round(vec.Y * MM, 1)])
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

    private RunResult Dimension(string inputs) =>
        Run(Fakes + "by_id[1] = Wall(1, [0, 0], [5000, 0])\nby_id[2] = Wall(2, [0, 3000], [5000, 3000])\n"
            + "by_id[3] = FamilyInstance(3, [1000, 0])\ninputs = " + inputs + "\n" + Resource("create_dimension.py")
            + "\nresult['refs'] = [[r.tag for r in a.items] for a in doc.Create.dims]\n");

    private RunResult Align(string inputs, string extra = "") =>
        Run(Fakes + "by_id[1] = Wall(1, [0, 0], [5000, 0])\nby_id[2] = Wall(2, [0, 3000], [5000, 3000])\n"
            + "by_id[3] = FamilyInstance(3, [1000, 400])\nby_id[4] = FamilyInstance(4, [2000, 400])\n" + extra
            + "inputs = " + inputs + "\n" + Resource("align_elements.py")
            + "\nresult['moves'] = moved\nresult['alignments'] = len(doc.Create.alignments)\n");

    // ── R14: the default reference of a wall dimension ─────────────────────────────────────────

    [Fact]
    public void Dimension_of_walls_by_default_uses_the_wall_faces_and_says_so()
    {
        RunResult r = Dimension("{'element_ids': [1, 2]}");
        Assert.Null(r.Error);
        Assert.Equal("auto", r.Value!["reference"]!.GetValue<string>());
        Assert.Equal("faces", r.Value!["elements"]![0]!["reference"]!.GetValue<string>());
        Assert.Equal(4L, r.Value!["references"]!.GetValue<long>());
    }

    [Fact]
    public void Dimension_of_walls_by_one_face_and_a_wall_with_an_instance_by_centre()
    {
        RunResult r = Dimension("{'element_ids': [1, 2], 'reference': 'exterior'}");
        Assert.Null(r.Error);
        Assert.Equal("[[\"wall1:Exterior\",\"wall2:Exterior\"]]", r.Value!["refs"]!.ToJsonString());
    }

    [Fact]
    public void Dimension_of_a_wall_and_an_instance_in_auto_takes_the_wall_faces_and_the_instance_centre()
    {
        RunResult r = Dimension("{'element_ids': [1, 3]}");
        Assert.Null(r.Error);
        Assert.Equal("[[\"wall1:Exterior\",\"wall1:Interior\",\"fi3:CFB\"]]", r.Value!["refs"]!.ToJsonString());
        Assert.Equal("center", r.Value!["elements"]![1]!["reference"]!.GetValue<string>());
    }

    [Fact]
    public void An_instance_with_exterior_falls_back_to_its_centre()
    {
        RunResult r = Dimension("{'element_ids': [1, 3], 'reference': 'exterior'}");
        Assert.Null(r.Error);
        Assert.Equal("[[\"wall1:Exterior\",\"fi3:CFB\"]]", r.Value!["refs"]!.ToJsonString());
        Assert.Equal("center", r.Value!["elements"]![1]!["reference"]!.GetValue<string>());
    }

    [Fact]
    public void Explicit_references_default_to_auto_and_the_receipt_reference_is_null()
    {
        RunResult r = Dimension("{'references': [{'id': 1}, {'id': 2}]}");
        Assert.Null(r.Error);
        Assert.Equal("faces", r.Value!["elements"]![0]!["reference"]!.GetValue<string>());
        Assert.Equal(4L, r.Value!["references"]!.GetValue<long>());
        Assert.Null(r.Value!["reference"]);
    }

    [Fact]
    public void Dimension_of_walls_by_centre_explains_the_missing_centreline_instead_of_failing_by_default()
    {
        RunResult r = Dimension("{'element_ids': [1, 2], 'reference': 'center'}");
        Assert.NotNull(r.Error);
        Assert.Contains("'auto'", r.Error!.ToString(), StringComparison.Ordinal);
    }

    // ── T-9: references Revit drops, stacked walls ─────────────────────────────────────────────

    [Fact]
    public void A_dimension_Revit_builds_with_fewer_references_than_given_is_refused()
    {
        RunResult r = Run(Fakes + "by_id[1] = Wall(1, [0, 0], [5000, 0])\nby_id[2] = Wall(2, [0, 3000], [5000, 3000])\n"
            + "doc.Create.keep = 2\ninputs = {'element_ids': [1, 2]}\n" + Resource("create_dimension.py"));
        Assert.NotNull(r.Error);
        Assert.Contains("kept 2 of the 4 references", r.Error!.ToString(), StringComparison.Ordinal);
    }

    [Fact]
    public void A_dimension_that_keeps_every_reference_is_reported_as_before()
    {
        RunResult r = Run(Fakes + "by_id[1] = Wall(1, [0, 0], [5000, 0])\nby_id[2] = Wall(2, [0, 3000], [5000, 3000])\n"
            + "doc.Create.keep = 4\ninputs = {'element_ids': [1, 2]}\n" + Resource("create_dimension.py"));
        Assert.Null(r.Error);
        Assert.Equal(4L, r.Value!["references"]!.GetValue<long>());
    }

    [Fact]
    public void A_stacked_wall_by_its_faces_is_refused_with_the_way_out()
    {
        RunResult r = Run(Fakes + "by_id[1] = Wall(1, [0, 0], [5000, 0])\nby_id[2] = Wall(2, [0, 3000], [5000, 3000])\n"
            + "by_id[2].IsStackedWall = True\ninputs = {'element_ids': [1, 2]}\n" + Resource("create_dimension.py"));
        Assert.NotNull(r.Error);
        Assert.Contains("stacked wall", r.Error!.ToString(), StringComparison.Ordinal);
        Assert.Contains("list_stacked_walls", r.Error!.ToString(), StringComparison.Ordinal);
    }

    // ── R15: lock on walls ─────────────────────────────────────────────────────────────────────

    [Fact]
    public void Lock_to_a_wall_centreline_that_has_no_reference_moves_without_lock_and_warns()
    {
        RunResult r = Align("{'element_ids': [3], 'reference': 1, 'lock': True}");
        Assert.Null(r.Error);
        Assert.Equal(0L, r.Value!["alignments"]!.GetValue<long>());
        Assert.Equal(-400.0, r.Value!["elements"]![0]!["moved_mm"]!.GetValue<double>());
        Assert.Contains("without a lock", r.Value!["warnings"]!.ToJsonString(), StringComparison.Ordinal);
    }

    [Fact]
    public void Lock_to_a_wall_face_makes_the_alignment()
    {
        RunResult r = Align("{'element_ids': [3], 'reference': 1, 'reference_face': 'exterior', 'lock': True}");
        Assert.Null(r.Error);
        Assert.Equal(1L, r.Value!["alignments"]!.GetValue<long>());
        Assert.Empty(r.Value!["warnings"]!.AsArray());
    }

    [Fact]
    public void A_wall_aligned_by_its_centre_with_lock_is_moved_and_warned_not_refused()
    {
        RunResult r = Align("{'element_ids': [2], 'reference': 1, 'reference_face': 'exterior', 'lock': True}");
        Assert.Null(r.Error);
        Assert.Equal(0L, r.Value!["alignments"]!.GetValue<long>());
        Assert.Contains("wall_face", r.Value!["warnings"]!.ToJsonString(), StringComparison.Ordinal);
    }

    // ── R16: centre of a family instance ───────────────────────────────────────────────────────

    [Fact]
    public void Centre_alignment_moves_a_family_by_its_location_point_not_its_box()
    {
        // the reference is wall 1's exterior face (y = +100 mm); the instance sits at y = 400 mm with a box far off its origin
        RunResult r = Align("{'element_ids': [3], 'reference': 1, 'reference_face': 'exterior'}",
            "by_id[3].get_BoundingBox = lambda v: type('B', (), {'Min': XYZ(0, 1000 / MM, 0), 'Max': XYZ(9000 / MM, 3000 / MM, 0)})()\n");
        Assert.Null(r.Error);
        Assert.Equal(-300.0, r.Value!["moves"]![0]![2]!.GetValue<double>());
    }

    [Fact]
    public void A_lock_that_revit_refuses_leaves_the_family_moved_and_a_warning()
    {
        RunResult r = Align("{'element_ids': [3, 4], 'reference': 1, 'reference_face': 'exterior', 'lock': True}",
            "doc.Create.refuse = True\n");
        Assert.Null(r.Error);
        Assert.Equal(2, r.Value!["moves"]!.AsArray().Count);
        Assert.Equal(0L, r.Value!["locked"]!["count"]!.GetValue<long>());
        Assert.Equal(2, r.Value!["warnings"]!.AsArray().Count);
    }
}
