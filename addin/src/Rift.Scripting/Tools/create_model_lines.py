# rift-tool: write
# Draw model lines (3D, seen in every view) on a sketch plane (M8 modelling): a polyline, open or closed, or an arc
# through three points, on a level, a reference plane, or the plane of the points themselves; in a line style.
# inputs: points_mm, closed, arc_through_mm, level, reference_plane, line_style
raw = arg("points_mm", required=True)
if len(raw) < 2:
    raise ValueError("points_mm needs at least two points")
if len(raw) > 1000:
    raise ValueError("%d points: at most 1000 per call" % len(raw))
points = pts(raw)
level_ref = arg("level")
rp_ref = arg("reference_plane")
if level_ref and rp_ref:
    raise ValueError("pass level or reference_plane, not both")
datum = None
if level_ref:
    datum = level(level_ref)
    plane = Plane.CreateByNormalAndOrigin(XYZ.BasisZ, XYZ(0.0, 0.0, datum.ProjectElevation))
elif rp_ref:
    datum = find_one(collect(ReferencePlane), rp_ref, "reference plane")
    plane = datum.GetPlane()
else:
    plane = None
    for i in range(1, len(points)):
        for j in range(i + 1, len(points)):
            if (points[i] - points[0]).CrossProduct(points[j] - points[0]).GetLength() > 1e-9:
                plane = Plane.CreateByThreePoints(points[0], points[i], points[j])
                break
        if plane is not None:
            break
    if plane is None:
        plane = Plane.CreateByNormalAndOrigin(XYZ.BasisZ, points[0])
    else:
        for p in points:
            if abs((p - plane.Origin).DotProduct(plane.Normal)) * MM > 0.5:
                raise ValueError("points_mm are not in one plane: pass level or reference_plane to project them")


def on_plane(p):
    n = plane.Normal
    return p - n * ((p - plane.Origin).DotProduct(n))


points = [on_plane(p) for p in points]
closed = bool(arg("closed", False))
through = arg("arc_through_mm")
if through is not None:
    if len(points) != 2 or closed:
        raise ValueError("arc_through_mm needs exactly two points_mm (the arc's ends) and closed false")
    mid = on_plane(pt(through))
    try:
        curves = [Arc.Create(points[0], points[1], mid)]
    except Exception as e:
        raise ValueError("no arc through these three points (%s)" % getattr(e, "Message", str(e)))
else:
    curves = lines(points, closed and len(points) > 2)
style = None
if arg("line_style"):
    lines_cat = Category.GetCategory(doc, BuiltInCategory.OST_Lines)
    style_cat = find_one(list(lines_cat.SubCategories), arg("line_style"), "line style")
    style = style_cat.GetGraphicsStyle(GraphicsStyleType.Projection)
    if style is None:
        raise ValueError("line style '%s' has no projection style" % style_cat.Name)

with tx("create_model_lines"):
    sketch = SketchPlane.Create(doc, datum.Id) if datum is not None else SketchPlane.Create(doc, plane)
    made = []
    for c in curves:
        mc = doc.Create.NewModelCurve(c, sketch)
        if style is not None:
            mc.LineStyle = style
        made.append(mc)

n = plane.Normal
result = {"created": listed(ids_of(made)), "sketch_plane": iid(sketch.Id),
          "on": "level" if level_ref else ("reference plane" if rp_ref else "points"),
          "plane_normal": [round(n.X, 6), round(n.Y, 6), round(n.Z, 6)],
          "line_style": name_of(style) if style is not None else None,
          "length_mm": round(sum(c.Length for c in curves) * MM, 1), "closed": closed and through is None}
