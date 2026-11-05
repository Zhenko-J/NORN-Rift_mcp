# rift-tool: write
# Create a footprint roof, flat or with sloped edges (no rvt-mcp counterpart). Edge i of the footprint runs from point i
# to point i + 1 (the last one back to point 0). inputs: boundary_mm, level, type, offset_mm, slope_deg, slope_edges,
# overhang_mm


def plan_area(curves):
    a = 0.0
    for c in curves:
        p, q = c.GetEndPoint(0), c.GetEndPoint(1)
        a += p.X * q.Y - q.X * p.Y
    return abs(a) / 2.0


lv = level(arg("level", required=True))
z = lv.ProjectElevation
boundary = arg("boundary_mm", required=True)
if len(boundary) < 3:
    raise ValueError("boundary_mm needs at least three points [x, y] mm")
outline = curve_loop([XYZ(p.X, p.Y, z) for p in pts(boundary)])
edges = list(outline)
type_ref = arg("type")
roof_type = type_of(type_ref, cls=RoofType, what="roof type") if type_ref else default_type("RoofType")
offset = float(arg("offset_mm", 0.0) or 0.0)
overhang = float(arg("overhang_mm", 0.0) or 0.0)
slope_deg = arg("slope_deg")
slope_edges = arg("slope_edges")
if slope_edges is not None and slope_deg is None:
    raise ValueError("slope_edges needs slope_deg")
if slope_deg is not None:
    slope_deg = float(slope_deg)
    if slope_deg <= 0 or slope_deg >= 90:
        raise ValueError("slope_deg must be between 0 and 90 degrees, not %s" % slope_deg)
    wanted = list(range(len(edges))) if slope_edges is None else [int(i) for i in slope_edges]
    bad = [i for i in wanted if i < 0 or i >= len(edges)]
    if bad:
        raise ValueError("slope_edges %s are not edges of the footprint (0 to %d)" % (bad, len(edges) - 1))
else:
    wanted = []

footprint_curves = edges
if overhang < 0:
    raise ValueError("overhang_mm must be 0 or more")
if overhang > 0:
    # The footprint is offset outwards: the side that gives the larger outline.
    try:
        a = list(CurveLoop.CreateViaOffset(outline, overhang / MM, XYZ.BasisZ))
        b = list(CurveLoop.CreateViaOffset(outline, -overhang / MM, XYZ.BasisZ))
    except Exception as e:
        raise ValueError("overhang_mm %s cannot be applied to this footprint: %s" % (overhang, e))
    footprint_curves = a if plan_area(a) > plan_area(b) else b
footprint = CurveArray()
for c in footprint_curves:
    footprint.Append(c)


def edge_index(curve):
    """The footprint edge (index in boundary_mm) a sketch curve of the roof comes from: parallel and nearest."""
    d = curve.GetEndPoint(1) - curve.GetEndPoint(0)
    m = curve.Evaluate(0.5, True)
    best, best_d = None, None
    for i in range(len(edges)):
        e = edges[i]
        if d.Normalize().CrossProduct((e.GetEndPoint(1) - e.GetEndPoint(0)).Normalize()).GetLength() > 1e-6:
            continue
        dist = e.Distance(m)
        if best_d is None or dist < best_d:
            best, best_d = i, dist
    return best


slope_value = math.tan(math.radians(slope_deg)) if slope_deg is not None else None

with tx("create_roof"):
    made = doc.Create.NewFootPrintRoof(footprint, lv, roof_type)
    # to check in Revit: NewFootPrintRoof returns (roof, ModelCurveArray) in IronPython; GetProfiles is the fallback
    if isinstance(made, tuple):
        roof, mapping = made[0], made[1]
    else:
        roof, mapping = made, None
    sketch = []
    if mapping is not None:
        sketch = [mc for mc in mapping]
    else:
        sketch = [mc for profile in roof.GetProfiles() for mc in profile]
    if offset != 0.0:
        roof.get_Parameter(BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM).Set(offset / MM)
    sloped = []
    if slope_value is not None:
        for mc in sketch:
            i = edge_index(mc.GeometryCurve)
            if i in wanted:
                roof.set_DefinesSlope(mc, True)
                # to check in Revit: SlopeAngle takes the slope as rise over run (tangent), not an angle
                roof.set_SlopeAngle(mc, slope_value)
                sloped.append(i)
    doc.Regenerate()

missing = sorted(set(wanted) - set(sloped))
read_back = [roof.get_SlopeAngle(mc) for mc in sketch if roof.get_DefinesSlope(mc)]
area = roof.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)
result = {"id": iid(roof.Id), "type": name_of(roof_type), "type_id": iid(roof_type.Id), "level": name_of(lv),
          "offset_mm": offset, "overhang_mm": overhang, "edges": len(edges), "sketch_lines": len(sketch),
          "sloped_edges": sorted(sloped), "slope_deg": slope_deg,
          "slopes_read_back_deg": sorted(set(round(math.degrees(math.atan(v)), 2) for v in read_back)),
          "edges_not_sloped": missing,
          "area_m2": round(area.AsDouble() * 0.09290304, 3) if area is not None else None}
