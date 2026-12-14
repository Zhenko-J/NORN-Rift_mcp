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
/// The shipped set_view_crop_shape script out of Revit (T6 acceptance T-10). The Revit objects are Python stand-ins: a
/// floor plan whose crop region manager says <c>CanHaveShape</c> only while the view's crop is active, as Revit 2026
/// does, and a view that cannot have a shape at all.
/// </summary>
public sealed class ScriptCropShapeTests : IClassFixture<PythonEngineFixture>
{
    private readonly IronPythonEngine _engine;

    public ScriptCropShapeTests(PythonEngineFixture fixture) => _engine = fixture.Engine;

    private const string Fakes = @"
MM = 304.8
class XYZ(object):
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.X = float(x); self.Y = float(y); self.Z = float(z)
def pt(v): return XYZ(v[0] / MM, v[1] / MM, (v[2] / MM) if len(v) > 2 else 0.0)
def pt_mm(p): return [round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1)]
class Curve(object):
    def __init__(self, p): self.p = p
    def GetEndPoint(self, i): return self.p
class Loops(list):
    @property
    def Count(self): return len(self)
class ViewType(object):
    FloorPlan = 'FloorPlan'; Legend = 'Legend'
class ViewSheet(object): pass
class ViewSchedule(object): pass
class ViewDrafting(object): pass
class ElementId(object):
    InvalidElementId = -1
class BuiltInParameter(object):
    VIEWER_CROP_REGION = 1; VIEWER_VOLUME_OF_INTEREST_CROP = 2; VIEWER_ANNOTATION_CROP_ACTIVE = 3
class Param(object):
    IsReadOnly = False
    def __init__(self, v): self.v = v
    def AsInteger(self): return self.v
    def AsElementId(self): return -1
    def Set(self, v): self.v = v
class Manager(object):
    can_without_crop = False   # Revit 2026: an inactive crop cannot take a shape
    never = False              # a view that cannot take a shape at all
    ShapeSet = False
    CanHaveAnnotationCrop = False
    LeftAnnotationCropOffset = RightAnnotationCropOffset = TopAnnotationCropOffset = BottomAnnotationCropOffset = 0.0
    def __init__(self, view): self.view = view; self.shape = None
    @property
    def CanHaveShape(self):
        if Manager.never: return False
        return self.view.CropBoxActive or Manager.can_without_crop
    def GetCropShape(self): return Loops([[Curve(XYZ(0, 0, 3.0))]])
    def IsCropRegionShapeValid(self, loop): return True
    def SetCropShape(self, loop):
        assert self.CanHaveShape
        self.shape = loop; Manager.ShapeSet = True
class Transform(object):
    def OfPoint(self, p): return p
class Box(object):
    Transform = Transform(); Max = XYZ(0, 0, 3.0)
class ViewPlan(object):
    Name = 'Level 1'; ViewType = 'FloorPlan'; IsTemplate = False; Id = 77
    ViewDirection = XYZ(0, 0, 1)
    CropBox = Box()
    def __init__(self):
        self.CropBoxActive = False
        self.mgr = Manager(self)
        self.params = {3: Param(0), 2: Param(None)}
    def GetCropRegionShapeManager(self): return self.mgr
    def get_Parameter(self, p): return self.params.get(p)
the_view = ViewPlan()
def view(ref): return the_view
def governing_template(v): return None
def template_controls(t, p): return False
def curve_loop(points): return ('loop', len(points))
def arg(key, default=None, required=False): return inputs.get(key, default)
def iid(i): return i
def name_of(e): return str(e)
log = []
class tx(object):
    def __init__(self, name): pass
    def __enter__(self): self.was = the_view.CropBoxActive; return self
    def __exit__(self, et, ev, tb):
        if et is not None: the_view.CropBoxActive = self.was  # rolled back
        return False
class Doc(object):
    def Regenerate(self): log.append('regenerate')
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

    private RunResult Crop(string setup, string inputs = "{'view': 1, 'shape_mm': [[0, 0], [4000, 0], [4000, 3000], [0, 3000]]}") =>
        Run(Fakes + setup + "inputs = " + inputs + "\n" + Resource("set_view_crop_shape.py"));

    // ── T-10: an inactive crop is activated, not blamed on the view type ───────────────────────

    [Fact]
    public void A_shape_on_a_plan_with_an_inactive_crop_activates_the_crop_and_says_so()
    {
        RunResult r = Crop("");
        Assert.Null(r.Error);
        Assert.True(r.Value!["crop_activated"]!.GetValue<bool>());
        Assert.False(r.Value!["before"]!["crop_active"]!.GetValue<bool>());
        Assert.True(r.Value!["after"]!["crop_active"]!.GetValue<bool>());
        Assert.True(r.Value!["after"]!["shape_set"]!.GetValue<bool>());
    }

    [Fact]
    public void A_shape_on_a_plan_whose_crop_is_already_active_does_not_report_an_activation()
    {
        RunResult r = Crop("the_view.CropBoxActive = True\n");
        Assert.Null(r.Error);
        Assert.False(r.Value!["crop_activated"]!.GetValue<bool>());
    }

    [Fact]
    public void A_view_that_still_cannot_have_a_shape_after_activation_gets_a_true_message()
    {
        RunResult r = Crop("Manager.never = True\n", "{'view': 1, 'shape_mm': [[0, 0], [4000, 0], [4000, 3000]]}"
            + "\n");
        Assert.NotNull(r.Error);
        string error = r.Error!.ToString();
        Assert.Contains("cannot have a non-rectangular crop", error, StringComparison.Ordinal);
        Assert.Contains("even with its crop active", error, StringComparison.Ordinal);
    }

    [Fact]
    public void A_change_without_a_shape_does_not_touch_the_crop()
    {
        RunResult r = Crop("Manager.CanHaveAnnotationCrop = True\n", "{'view': 1, 'annotation_crop': {'enabled': True}}");
        Assert.Null(r.Error);
        Assert.False(r.Value!["crop_activated"]!.GetValue<bool>());
        Assert.False(r.Value!["after"]!["crop_active"]!.GetValue<bool>());
    }
}
