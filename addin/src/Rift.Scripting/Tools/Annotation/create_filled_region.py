# rift-tool: write
# Create a filled region from one or more closed loops in a view (rvt-mcp's create_filled_region).
# inputs: view, boundary_mm [[[x, y], ...], ...], type, line_style
SQM = 0.09290304
v = require_document_view(arg("view", required=True))
if isinstance(v, ViewSheet):
    raise ValueError("Revit's API places no filled region on a sheet: draw it in a legend view and place the legend")
if isinstance(v, ViewSchedule) or isinstance(v, View3D) or v.ViewType == ViewType.ProjectBrowser:
    raise ValueError("view '%s' is a %s: filled regions go in a plan, section, elevation, drafting view or legend" % (v.Name, v.ViewType))


def view_point(value, what):
    """[x, y] in the view's plane (model x, y for a plan or drafting view; right, up from the view origin for a section
    or elevation), or [x, y, z] model mm, projected onto the view's plane."""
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
    d = v.ViewDirection.Normalize()
    return p.Subtract(d.Multiply(p.Subtract(v.Origin).DotProduct(d)))


raw = arg("boundary_mm", required=True)
if not raw:
    raise ValueError("boundary_mm needs at least one closed loop")
if raw and raw[0] and not isinstance(raw[0][0], (list, tuple)):
    raw = [raw]  # a single loop given without the outer list
if len(raw) > 200:
    raise ValueError("%d loops: at most 200 per region" % len(raw))
loops = List[CurveLoop]()
for i, loop in enumerate(raw):
    if len(loop) > 2000:
        raise ValueError("loop %d has %d points: at most 2000" % (i + 1, len(loop)))
    loops.Add(curve_loop([view_point(p, "loop %d point %d" % (i + 1, j + 1)) for j, p in enumerate(loop)]))
types = sorted(collect(FilledRegionType), key=lambda t: iid(t.Id))
if not types:
    raise ValueError("the document has no filled region type")
if arg("type"):
    region_type = find_one(types, arg("type"), "filled region type")
else:
    region_type = None
    try:
        tid = doc.GetDefaultElementTypeId(ElementTypeGroup.FilledRegionType)
        region_type = doc.GetElement(tid) if tid is not None and iid(tid) > 0 else None
    except Exception:
        region_type = None
    if region_type is None:
        region_type = types[0]
style = None
if arg("line_style"):
    lines_cat = Category.GetCategory(doc, BuiltInCategory.OST_Lines)
    style_cat = find_one(list(lines_cat.SubCategories), arg("line_style"), "line style")
    style = style_cat.GetGraphicsStyle(GraphicsStyleType.Projection)
    if style is None:
        raise ValueError("line style '%s' has no projection style" % style_cat.Name)
if not FilledRegion.IsValidFilledRegionTypeId(doc, region_type.Id):
    raise ValueError("type '%s' is not a filled region type" % name_of(region_type))
with tx("create_filled_region"):
    try:
        region = FilledRegion.Create(doc, region_type.Id, v.Id, loops)
    except Exception as e:
        raise ValueError("Revit refused the boundary (loops must be closed, planar and must not cross): %s" % getattr(e, "Message", str(e)))
    if style is not None:
        region.SetLineStyleId(style.Id)
    doc.Regenerate()
    area = 0.0
    try:
        p = region.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)
        area = p.AsDouble() if p is not None else 0.0
    except Exception:
        pass
result = {"id": iid(region.Id), "view": v.Name, "type": name_of(region_type), "loops": loops.Count,
          "line_style": name_of(style) if style is not None else None, "area_m2": round(area * SQM, 3),
          "masking": bool(region.IsMasking), "perimeter_mm": round(sum(c.Length for lp in loops for c in lp) * MM, 1)}
