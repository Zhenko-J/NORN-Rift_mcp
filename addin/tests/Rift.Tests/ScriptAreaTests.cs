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
/// The shipped list_areas, list_rooms and get_room_boundaries scripts out of Revit (RIFT-JOR-06 to -08): the boundary
/// loops of an area, the page cut before the parameters are read, the parameter names asked for. The Revit objects are
/// Python stand-ins; <c>page</c> and the boundary helpers are those of <c>_common.py</c>.
/// </summary>
public sealed class ScriptAreaTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptAreaTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
MM = 304.8
SQFT = 0.09290304
class XYZ(object):
    def __init__(self, x, y): self.X = x / MM; self.Y = y / MM; self.Z = 0.0
def pt_mm(p): return [round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1)]
class Kind(object):
    def __init__(self, name): self.Name = name
class Curve(object):
    def __init__(self, a, b): self.a = XYZ(*a); self.b = XYZ(*b)
    def GetEndPoint(self, i): return self.b if i else self.a
    def GetType(self): return Kind(type(self).__name__)
    Length = 1000.0 / MM
class Line(Curve): pass
class Arc(Curve):
    Center = XYZ(0, 0); Radius = 500.0 / MM
    def Tessellate(self): return [self.a] + [XYZ(i, i) for i in range(1, 200)] + [self.b]
    def Evaluate(self, t, normalised): return XYZ(7, 7)
class Category(object):
    def __init__(self, i): self.Id = i
class Boundary(object):
    UniqueId = 'line-uid'; Category = Category(-2000079)
class Wall(object):
    UniqueId = 'wall-uid'; Category = Category(-2000011)
class Segment(object):
    LinkElementId = -1
    def __init__(self, curve, element_id): self.curve = curve; self.ElementId = element_id
    def GetCurve(self): return self.curve
class BuiltInCategory(object):
    OST_Areas = 'areas'; OST_Rooms = 'rooms'; OST_RoomSeparationLines = -2000066; OST_AreaSchemeLines = -2000079
class BuiltInParameter(object):
    ROOM_NAME = 'name'; ROOM_PHASE = 'phase'; ROOM_DEPARTMENT = 'department'
class BuiltInFailures(object): pass
class SpatialElementBoundaryOptions(object): pass
class SpatialElementBoundaryLocation(object):
    Finish = 'Finish'
class Text(object):
    def __init__(self, v): self.v = v
    def AsString(self): return self.v
    def AsElementId(self): return self.v
class Location(object):
    Point = XYZ(500, 500)
class Named(object):
    IsGrossBuildingArea = False
    def __init__(self, i, name): self.Id = i; self.Name = name
class AreaScheme(Named): pass
rentable = AreaScheme(1, 'Rentable'); gross = AreaScheme(2, 'Gross Building')
ground = Named(10, 'Ground')
class Spatial(object):
    LevelId = 10; Perimeter = 4000.0 / MM; Volume = 0.0; UnboundedHeight = 0.0
    def __init__(self, i, m2=12.0, loops=None, placed=True, scheme=rentable):
        self.Id = i; self.UniqueId = 'uid-%d' % i; self.Number = str(i); self.Area = m2 / SQFT
        self.Location = Location() if placed else None; self.AreaScheme = scheme; self.loops = loops
    def get_Parameter(self, bip): return Text(-1 if bip == 'phase' else 'Office')
    def GetBoundarySegments(self, options): return self.loops
class Area(Spatial): pass
class Room(Spatial): pass
items = []
class FilteredElementCollector(object):
    def __init__(self, d): pass
    def OfCategory(self, c): return self
    def WhereElementIsNotElementType(self): return list(items)
class Doc(object):
    def GetWarnings(self): return []
    def GetElement(self, i): return {10: ground, 70: Boundary(), 71: Wall()}.get(i)
doc = Doc()
def iid(i): return i
def is_id(v): return isinstance(v, int)
def to_id(v): return v
def name_of(e): return e.Name
def cat_name(e): return type(e).__name__
def collect(cls): return [rentable, gross]
def find_one(things, ref, what): return [t for t in things if t.Name == ref][0]
def level(ref): return ground
def arg(key, default=None, required=False): return inputs.get(key, default)
read = []
def parameters(e):
    read.append(e.Id)
    return [{'name': 'Daylight', 'value': 'a'}, {'name': 'Comments', 'value': 'b'}]
def square(a, b, element_id=70):
    corners = [(a, a), (b, a), (b, b), (a, b)]
    return [Segment(Line(corners[i], corners[(i + 1) % 4]), element_id) for i in range(4)]
";

    private static string Resource(string file)
    {
        using Stream s = typeof(TypedToolCatalog).Assembly.GetManifestResourceStream(TypedToolCatalog.ResourcePrefix + file)!;
        return new StreamReader(s).ReadToEnd().Replace("\r\n", "\n", StringComparison.Ordinal);
    }

    private static string Shared()
    {
        string common = Resource("_common.py");
        int a = common.IndexOf("def page(", StringComparison.Ordinal);
        int b = common.IndexOf("class Budget(object)", a, StringComparison.Ordinal);
        Assert.True(a >= 0 && b > a, "page and the boundary helpers not found in _common.py");
        return common[a..b];
    }

    /// <summary>Runs a tool over <paramref name="items"/>; the answer carries <c>read</c>, the ids whose parameters were read.</summary>
    private JsonNode Tool(string name, string items, string inputs)
    {
        string code = Fakes + Shared() + "items.extend(" + items + ")\ninputs = " + inputs + "\n"
            + Resource(name + ".py").Replace("from Autodesk.Revit.DB.Architecture import Room\n", "", StringComparison.Ordinal)
            + "\nresult['read'] = read\n";
        CompileResult c = _engine.Compile(code, "<test>", ScriptTrust.Shipped, RunPurpose.Query);
        Assert.True(c.Ok, c.Message);
        var context = new ScriptContext(new object(), new object(), null, null, new JsonObject(), (_, _) => { }, TextWriter.Null, TextWriter.Null);
        RunResult r = _engine.Run(c.Script!, context, TimeSpan.FromSeconds(30), CancellationToken.None);
        Assert.Null(r.Error);
        return r.Value!;
    }

    private static string Json(JsonNode? node) => node!.ToJsonString();

    // ── RIFT-JOR-06: the boundary of an area ───────────────────────────────────────────────────

    [Fact]
    public void Without_include_boundaries_an_area_answers_as_before()
    {
        JsonNode v = Tool("list_areas", "[Area(5, loops=[square(0, 4000)])]", "{}");
        JsonObject row = v["areas"]![0]!.AsObject();
        Assert.False(row.ContainsKey("loops"));
        Assert.False(row.ContainsKey("parameters"));
        Assert.Equal("Rentable", row["scheme"]!.GetValue<string>());
        Assert.Equal(12.0, row["area_m2"]!.GetValue<double>());
        Assert.Equal("placed", row["status"]!.GetValue<string>());
    }

    [Fact]
    public void The_loops_of_an_area_are_those_get_room_boundaries_gives_for_the_same_shape()
    {
        const string Loops = "loops=[square(0, 4000), square(1000, 2000, 71)]";
        JsonNode area = Tool("list_areas", "[Area(5, " + Loops + ")]", "{'include_boundaries': True}")["areas"]![0]!;
        JsonNode room = Tool("get_room_boundaries", "[Room(5, " + Loops + ")]", "{'rooms': ['5']}")["rooms"]![0]!;
        Assert.Equal(Json(room["loops"]), Json(area["loops"]));

        JsonArray loops = area["loops"]!.AsArray();
        Assert.Equal(new[] { true, false }, loops.Select(l => l!["outer"]!.GetValue<bool>()));
        JsonNode first = loops[0]!["segments"]![0]!;
        Assert.Equal("[0,0,0]", Json(first["start_mm"]).Replace(".0", "", StringComparison.Ordinal));
        Assert.Equal("[4000,0,0]", Json(first["end_mm"]).Replace(".0", "", StringComparison.Ordinal));
        Assert.Equal("Line", first["curve"]!.GetValue<string>());
        Assert.False(first.AsObject().ContainsKey("points_mm"));
        // an area boundary line separates, as a room separation line does
        Assert.Equal("separator", first["kind"]!.GetValue<string>());
        Assert.Equal("wall", loops[1]!["segments"]![0]!["kind"]!.GetValue<string>());
    }

    [Fact]
    public void A_curved_segment_of_an_area_carries_its_points()
    {
        const string Loops = "loops=[[Segment(Arc((0, 0), (4000, 0)), 70), Segment(Line((4000, 0), (0, 0)), 70)]]";
        JsonNode v = Tool("list_areas", "[Area(5, " + Loops + ")]", "{'include_boundaries': True}");
        JsonNode arc = v["areas"]![0]!["loops"]![0]!["segments"]![0]!;
        JsonArray points = arc["points_mm"]!.AsArray();
        Assert.Equal(64, points.Count);
        Assert.Equal(Json(arc["start_mm"]), Json(points[0]));
        Assert.Equal(Json(arc["end_mm"]), Json(points[^1]));
        Assert.Equal(500.0, arc["radius_mm"]!.GetValue<double>());
    }

    [Fact]
    public void An_area_that_is_not_placed_or_not_enclosed_has_no_loop()
    {
        JsonNode v = Tool("list_areas", "[Area(5, 0.0, placed=False), Area(6, 0.0)]", "{'include_boundaries': True}");
        Assert.Equal(new[] { "unplaced", "not_enclosed" }, v["areas"]!.AsArray().Select(a => a!["status"]!.GetValue<string>()));
        Assert.All(v["areas"]!.AsArray(), a => Assert.Empty(a!["loops"]!.AsArray()));
    }

    [Fact]
    public void The_scheme_filter_still_applies()
    {
        JsonNode v = Tool("list_areas", "[Area(5), Area(6, scheme=gross), Area(7, scheme=None)]", "{'scheme': 'Rentable'}");
        Assert.Equal(1, v["total"]!.GetValue<long>());
        Assert.Equal(5, v["areas"]![0]!["id"]!.GetValue<long>());
    }

    // ── RIFT-JOR-07: the page is cut before the parameters are read ────────────────────────────

    [Theory]
    [InlineData("list_areas", "Area", "areas")]
    [InlineData("list_rooms", "Room", "rooms")]
    public void Only_the_elements_of_the_page_are_read_in_full(string tool, string cls, string list)
    {
        JsonNode v = Tool(tool, "[" + cls + "(i) for i in (9, 3, 7, 1, 5)]", "{'include_parameters': True, 'limit': 2, 'offset': 1}");
        Assert.Equal(new[] { 3L, 5L }, v[list]!.AsArray().Select(a => a!["id"]!.GetValue<long>()));
        Assert.Equal("[3,5]", Json(v["read"]));
        Assert.Equal(5, v["total"]!.GetValue<long>());
        Assert.Equal(2, v["returned"]!.GetValue<long>());
        Assert.Equal(3, v["next_offset"]!.GetValue<long>());
        Assert.Equal("id", v["order"]!.GetValue<string>());
    }

    [Fact]
    public void The_status_filter_of_list_rooms_counts_before_the_page()
    {
        JsonNode v = Tool("list_rooms", "[Room(1), Room(2, 0.0, placed=False), Room(3), Room(4, 0.0)]", "{'status': 'placed', 'limit': 1}");
        Assert.Equal(2, v["total"]!.GetValue<long>());
        Assert.Equal("placed", v["rooms"]![0]!["status"]!.GetValue<string>());
    }

    // ── RIFT-JOR-08: the parameters asked for, by name ─────────────────────────────────────────

    [Theory]
    [InlineData("list_areas", "Area", "areas")]
    [InlineData("list_rooms", "Room", "rooms")]
    public void Names_keeps_only_the_parameters_asked_for(string tool, string cls, string list)
    {
        JsonNode v = Tool(tool, "[" + cls + "(1)]", "{'include_parameters': True, 'names': ['Daylight']}");
        JsonArray kept = v[list]![0]!["parameters"]!.AsArray();
        Assert.Equal("Daylight", Assert.Single(kept)!["name"]!.GetValue<string>());
        JsonNode all = Tool(tool, "[" + cls + "(1)]", "{'include_parameters': True}");
        Assert.Equal(2, all[list]![0]!["parameters"]!.AsArray().Count);
    }
}
