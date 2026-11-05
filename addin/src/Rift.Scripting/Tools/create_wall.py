# rift-tool: write
# Create a straight wall, or a curved one through a third point, on a level (rvt-mcp's create_line_based_element and
# create_structural_wall). inputs: from_mm, to_mm, level, type, height_mm, top_level, base_offset_mm, structural,
# location_line, flip, arc_through_mm
LOCATION_LINES = {"wall_centerline": 0, "core_centerline": 1, "finish_exterior": 2, "finish_interior": 3,
                  "core_exterior": 4, "core_interior": 5}

base = level(arg("level", required=True))
z = base.ProjectElevation
p0 = pt(arg("from_mm", required=True))
p1 = pt(arg("to_mm", required=True))
through = arg("arc_through_mm")
start = XYZ(p0.X, p0.Y, z)
end = XYZ(p1.X, p1.Y, z)
mid = None
if through:
    p2 = pt(through)
    mid = XYZ(p2.X, p2.Y, z)
if start.DistanceTo(end) < 1e-6:
    raise ValueError("from_mm and to_mm coincide in plan")
if mid is not None:
    if mid.DistanceTo(start) < 1e-6 or mid.DistanceTo(end) < 1e-6:
        raise ValueError("arc_through_mm coincides with an end point")
    if (end - start).CrossProduct(mid - start).GetLength() < 1e-9:
        raise ValueError("arc_through_mm is on the line from_mm - to_mm: omit it for a straight wall")
    curve = Arc.Create(start, end, mid)
else:
    curve = Line.CreateBound(start, end)

type_ref = arg("type")
wall_type = type_of(type_ref, cls=WallType, what="wall type") if type_ref else default_type("WallType")
top_ref = arg("top_level")
top = level(top_ref) if top_ref else None
base_offset = float(arg("base_offset_mm", 0.0) or 0.0)
if top is not None:
    if iid(top.Id) == iid(base.Id) or top.ProjectElevation <= base.ProjectElevation:
        raise ValueError("top_level '%s' must be above the base level '%s'" % (name_of(top), name_of(base)))
    height = (top.ProjectElevation - base.ProjectElevation) * MM - base_offset
    if height <= 0:
        raise ValueError("base_offset_mm puts the base of the wall above top_level '%s'" % name_of(top))
else:
    height = float(arg("height_mm", 3000.0) or 3000.0)
    if height <= 0:
        raise ValueError("height_mm must be more than 0, not %s" % height)
structural = bool(arg("structural", False))
flip = bool(arg("flip", False))
location = str(arg("location_line", "wall_centerline") or "wall_centerline")
if location not in LOCATION_LINES:
    raise ValueError("location_line must be one of %s, not '%s'" % (", ".join(sorted(LOCATION_LINES)), location))

with tx("create_wall"):
    w = Wall.Create(doc, curve, wall_type.Id, base.Id, height / MM, base_offset / MM, flip, structural)
    if top is not None:
        w.get_Parameter(BuiltInParameter.WALL_HEIGHT_TYPE).Set(top.Id)
        w.get_Parameter(BuiltInParameter.WALL_TOP_OFFSET).Set(0.0)
    if LOCATION_LINES[location] != 0:
        # to check in Revit: changing the location line keeps the wall in place, so the curve is set again on the points
        w.get_Parameter(BuiltInParameter.WALL_KEY_REF_PARAM).Set(LOCATION_LINES[location])
        doc.Regenerate()
        w.Location.Curve = curve
    doc.Regenerate()

loc = w.Location.Curve
unconnected = w.get_Parameter(BuiltInParameter.WALL_USER_HEIGHT_PARAM)
result = {"id": iid(w.Id), "type": name_of(wall_type), "type_id": iid(wall_type.Id), "level": name_of(base),
          "top_level": name_of(top) if top is not None else None,
          "height_mm": round(unconnected.AsDouble() * MM, 1) if unconnected is not None else round(height, 1),
          "base_offset_mm": base_offset, "location_line": location, "structural": structural,
          "flipped": w.Flipped, "curved": mid is not None, "from_mm": pt_mm(loc.GetEndPoint(0)),
          "to_mm": pt_mm(loc.GetEndPoint(1)), "length_mm": round(loc.Length * MM, 1),
          "width_mm": round(w.Width * MM, 1)}
