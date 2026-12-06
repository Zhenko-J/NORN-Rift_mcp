# rift-tool: write
# Create a ceiling from a closed boundary at a height above a level, with openings as inner loops (rvt-mcp's
# create_surface_based_element, ceilings). inputs: boundary_mm, level, type, height_offset_mm=2600, openings_mm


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
    raise ValueError("the boundary and openings do not form a valid ceiling outline (closed, not crossing, openings inside)")
type_ref = arg("type")
ceiling_type = type_of(type_ref, cls=CeilingType, what="ceiling type") if type_ref else default_type("CeilingType")
height = arg("height_offset_mm", 2600.0)
height = 2600.0 if height is None else float(height)

with tx("create_ceiling"):
    # to check in Revit: Ceiling.Create takes the openings as inner loops of the same list, as Floor.Create does
    c = Ceiling.Create(doc, loops, ceiling_type.Id, lv.Id)
    c.get_Parameter(BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM).Set(height / MM)
    doc.Regenerate()

area = c.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)
result = {"id": iid(c.Id), "type": name_of(ceiling_type), "type_id": iid(ceiling_type.Id), "level": name_of(lv),
          "height_offset_mm": round(c.get_Parameter(BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM).AsDouble() * MM, 1),
          "openings": len(openings),
          "area_m2": round(area.AsDouble() * 0.09290304, 3) if area is not None else None}
