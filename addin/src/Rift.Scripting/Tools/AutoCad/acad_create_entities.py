# rift-tool: write
# Draws objects from points in drawing units, in model space or in the paper space of a layout: line, polyline (closed
# or not, optional bulges), circle, arc (angles in degrees, counter-clockwise), text, mtext, hatch (a closed boundary of
# points, a predefined pattern, SOLID by default) and dimension (aligned, or rotated with an angle). Optional layer,
# colour, text style, dimension style. Every item is checked before anything is drawn; one undo entry when kept.
# inputs: items[{kind, ...}], space, layout
from Autodesk.AutoCAD.Geometry import Point2dCollection, DoubleCollection
KINDS = ("line", "polyline", "circle", "arc", "text", "mtext", "hatch", "dimension")
items = list(arg("items", required=True))
if len(items) > 1000:
    raise ValueError("at most 1000 objects at a time")
space = arg("space", "model")
layout = arg("layout")


def build(item, i):
    """The entity of one item, not yet in the drawing (ValueError on a bad argument)."""
    kind = str(item.get("kind") or "").lower()
    where = "items[%d]" % i
    if kind == "line":
        a, b = pts(item.get("points"), where + ".points", 2)[:2]
        return Line(a, b)
    if kind == "polyline":
        points = pts(item.get("points"), where + ".points", 2)
        bulges = list(item.get("bulges") or [])
        pl = Polyline(len(points))
        for j, p in enumerate(points):
            bulge = num(bulges[j], where + ".bulges[%d]" % j) if j < len(bulges) else 0.0
            pl.AddVertexAt(j, Point2d(p.X, p.Y), bulge, 0.0, 0.0)
        pl.Closed = bool(item.get("closed", False))
        pl.Elevation = points[0].Z
        return pl
    if kind == "circle":
        return Circle(pt(item.get("center"), where + ".center"), Vector3d.ZAxis, num(item.get("radius"), where + ".radius", True))
    if kind == "arc":
        return Arc(pt(item.get("center"), where + ".center"), num(item.get("radius"), where + ".radius", True),
                   radians(item.get("start_angle"), where + ".start_angle"), radians(item.get("end_angle"), where + ".end_angle"))
    if kind == "text":
        t = DBText()
        t.Position = pt(item.get("point"), where + ".point")
        t.TextString = clean_text(item.get("text") or "", 2000)
        if not t.TextString:
            raise ValueError(where + ".text is empty")
        t.Height = num(item.get("height", 2.5), where + ".height", True)
        t.Rotation = radians(item.get("rotation", 0), where + ".rotation")
        t.TextStyleId = text_style_id(item.get("style"))
        return t
    if kind == "mtext":
        m = MText()
        m.Location = pt(item.get("point"), where + ".point")
        m.Contents = clean_text(item.get("text") or "", 2000)
        if not m.Contents:
            raise ValueError(where + ".text is empty")
        m.TextHeight = num(item.get("height", 2.5), where + ".height", True)
        if item.get("width") is not None:
            m.Width = num(item.get("width"), where + ".width", True)
        m.Rotation = radians(item.get("rotation", 0), where + ".rotation")
        m.TextStyleId = text_style_id(item.get("style"))
        return m
    if kind == "hatch":
        points = pts(item.get("points"), where + ".points", 3)
        return ("hatch", points, str(item.get("pattern") or "SOLID").upper(), num(item.get("scale", 1.0), where + ".scale", True))
    if kind == "dimension":
        a, b = pts(item.get("points"), where + ".points", 2)[:2]
        line_at = pt(item.get("line_point"), where + ".line_point")
        style = dim_style_id(item.get("style"))
        if item.get("rotation") is None:
            return AlignedDimension(a, b, line_at, "", style)
        return RotatedDimension(radians(item.get("rotation"), where + ".rotation"), a, b, line_at, "", style)
    raise ValueError("%s.kind must be one of %s" % (where, ", ".join(KINDS)))


built = []
for i, item in enumerate(items):
    ent = build(item, i)
    layer = item.get("layer")
    if layer:
        rec = layer_rec(layer)
        if rec.IsLocked:
            raise ValueError("layer %s is locked: unlock it first (acad_edit_layers)" % rec.Name)
    color = color_from(item["color"], "items[%d].color" % i) if item.get("color") is not None else None
    built.append((ent, layer, color))

target = space_record(space, layout)
created = []
for ent, layer, color in built:
    if isinstance(ent, tuple):
        _, points, pattern, scale = ent
        ent = Hatch()
        append(target, ent, layer)
        ent.SetHatchPattern(HatchPatternType.PreDefined, pattern)
        if pattern != "SOLID":
            ent.PatternScale = scale
            ent.SetHatchPattern(HatchPatternType.PreDefined, pattern)
        vertices = Point2dCollection()
        bulges = DoubleCollection()
        for p in points + [points[0]]:
            vertices.Add(Point2d(p.X, p.Y))
            bulges.Add(0.0)
        ent.AppendLoop(HatchLoopTypes.Default, vertices, bulges)
        ent.EvaluateHatch(True)
        if color is not None:
            ent.Color = color
        created.append(hexh(ent))
        continue
    if color is not None:
        ent.Color = color
    created.append(append(target, ent, layer))
result = {"created": capped(created), "space": space, "layout": layout}
