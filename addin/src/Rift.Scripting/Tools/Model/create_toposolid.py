# rift-tool: write
# Create a toposolid (Revit 2024 and later replace topography surfaces with it) from a boundary, from survey points, or
# both (M8 modelling). inputs: level, boundary_mm, points_mm (z above the level), type
lv = level(arg("level", required=True))
z0 = lv.ProjectElevation
boundary = arg("boundary_mm")
raw_points = arg("points_mm") or []
if not boundary and not raw_points:
    raise ValueError("pass boundary_mm, points_mm or both")
if len(raw_points) > 10000:
    raise ValueError("%d points: at most 10000 per call" % len(raw_points))
profiles = List[CurveLoop]()
if boundary:
    if len(boundary) < 3:
        raise ValueError("boundary_mm needs at least three points [x, y] mm")
    profiles.Add(curve_loop([XYZ(p.X, p.Y, z0) for p in pts(boundary)]))
points = List[XYZ]()
for i, v in enumerate(raw_points):
    if len(v) != 3:
        raise ValueError("point %d is [x, y, z] mm (z above the level), not %r" % (i + 1, v))
    p = pt(v)
    points.Add(XYZ(p.X, p.Y, z0 + p.Z))
if not boundary and points.Count < 3:
    raise ValueError("a toposolid from points alone needs at least three points")
type_ref = arg("type")
if type_ref:
    ttype = type_of(type_ref, cls=ToposolidType, what="toposolid type")
else:
    found = list(collect(ToposolidType))
    if not found:
        raise ValueError("the document has no toposolid type")
    ttype = found[0]

with tx("create_toposolid"):
    if boundary and points.Count:
        topo = Toposolid.Create(doc, profiles, points, ttype.Id, lv.Id)
    elif boundary:
        topo = Toposolid.Create(doc, profiles, ttype.Id, lv.Id)
    else:
        topo = Toposolid.Create(doc, points, ttype.Id, lv.Id)
    doc.Regenerate()

bb = topo.get_BoundingBox(None)
editor = topo.GetSlabShapeEditor()
result = {"id": iid(topo.Id), "type": name_of(ttype), "type_id": iid(ttype.Id), "level": name_of(lv),
          "from": "boundary and points" if boundary and points.Count else ("boundary" if boundary else "points"),
          "points_given": points.Count, "vertices": editor.SlabShapeVertices.Size if editor is not None else None,
          "min_mm": pt_mm(bb.Min) if bb is not None else None, "max_mm": pt_mm(bb.Max) if bb is not None else None}
