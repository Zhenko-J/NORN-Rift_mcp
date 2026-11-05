# rift-tool: write
# Create a floor from a closed boundary on a level, with openings as inner loops (rvt-mcp's
# create_surface_based_element, floors). inputs: boundary_mm, level, type, offset_mm, structural, openings_mm


def flat_loop(points_mm, z, what):
    if not points_mm or len(points_mm) < 3:
        raise ValueError("%s needs at least three points [x, y] mm" % what)
    return curve_loop([XYZ(p.X, p.Y, z) for p in pts(points_mm)])


lv = level(arg("level", required=True))
z = lv.ProjectElevation
loops = List[CurveLoop]()
loops.Add(flat_loop(arg("boundary_mm", required=True), z, "boundary_mm"))
openings = arg("openings_mm") or []
n = 0
for o in openings:
    n += 1
    loops.Add(flat_loop(o, z, "opening %d" % n))
if not BoundaryValidation.IsValidHorizontalBoundary(loops):
    raise ValueError("the boundary and openings do not form a valid floor outline (closed, not crossing, openings inside)")
type_ref = arg("type")
floor_type = type_of(type_ref, cls=FloorType, what="floor type") if type_ref else default_type("FloorType")
offset = float(arg("offset_mm", 0.0) or 0.0)
structural = bool(arg("structural", False))

with tx("create_floor"):
    f = Floor.Create(doc, loops, floor_type.Id, lv.Id, structural, None, 0.0)
    if offset != 0.0:
        f.get_Parameter(BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM).Set(offset / MM)
    doc.Regenerate()

area = f.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)
result = {"id": iid(f.Id), "type": name_of(floor_type), "type_id": iid(floor_type.Id), "level": name_of(lv),
          "offset_mm": offset, "structural": structural, "openings": len(openings),
          "area_m2": round(area.AsDouble() * 0.09290304, 3) if area is not None else None,
          "thickness_mm": round(floor_type.GetCompoundStructure().GetWidth() * MM, 1)
          if floor_type.GetCompoundStructure() is not None else None}
