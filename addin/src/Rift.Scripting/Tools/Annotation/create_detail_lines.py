# rift-tool: write
# Draw detail lines in a view: a polyline (open or closed) or an arc through three points, in a line style (rvt-mcp's
# create_detail_line). inputs: view, points_mm, closed=false, line_style, arc_through_mm
v = require_document_view(arg("view", required=True))
if isinstance(v, ViewSchedule) or isinstance(v, View3D) or v.ViewType == ViewType.ProjectBrowser:
    raise ValueError("view '%s' is a %s: detail lines go in a plan, section, elevation, drafting view, legend or sheet" % (v.Name, v.ViewType))


def view_point(value, what):
    """[x, y] in the view's plane (model x, y for a plan, drafting view or sheet; right, up from the view origin for a
    section or elevation), brought onto the view's plane; [x, y, z] model mm is projected onto it too."""
    value = list(value)
    if len(value) == 3:
        p = pt(value)
    elif len(value) == 2:
        if abs(v.ViewDirection.Z) > 0.999:
            p = XYZ(float(value[0]) / MM, float(value[1]) / MM, v.Origin.Z)
        else:
            p = v.Origin.Add(v.RightDirection.Multiply(float(value[0]) / MM)).Add(v.UpDirection.Multiply(float(value[1]) / MM))
    else:
        raise ValueError("%s is [x, y] or [x, y, z] in mm, not %r" % (what, value))
    # a curve off the view's plane is refused by Revit: project it
    d = v.ViewDirection.Normalize()
    return p.Subtract(d.Multiply(p.Subtract(v.Origin).DotProduct(d)))


raw = arg("points_mm", required=True)
if len(raw) < 2:
    raise ValueError("points_mm needs at least two points")
if len(raw) > 1000:
    raise ValueError("%d points: at most 1000 per call" % len(raw))
points = [view_point(p, "point %d" % (i + 1)) for i, p in enumerate(raw)]
closed = bool(arg("closed", False))
through = arg("arc_through_mm")
if through is not None:
    if len(points) != 2:
        raise ValueError("arc_through_mm needs exactly two points_mm (the arc's ends)")
    if closed:
        raise ValueError("an arc cannot be closed")
    mid = view_point(through, "arc_through_mm")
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
with tx("create_detail_lines"):
    made = []
    for c in curves:
        dc = doc.Create.NewDetailCurve(v, c)
        if style is not None:
            dc.LineStyle = style
        made.append(dc)
result = {"view": v.Name, "created": listed(ids_of(made)), "line_style": name_of(style) if style is not None else None,
          "length_mm": round(sum(c.Length for c in curves) * MM, 1), "closed": closed and through is None}
