# rift-tool: write
# Create a straight grid, or a curved one through a third point (rvt-mcp's create_grid).
# inputs: from_mm, to_mm, name, arc_through_mm, type
start = pt(arg("from_mm", required=True))
end = pt(arg("to_mm", required=True))
through = arg("arc_through_mm")
mid = pt(through) if through else None
name = clean_text(arg("name"), 200) if arg("name") else None
type_ref = arg("type")
warnings = []

# A grid is drawn in a horizontal plane: every point is brought to the height of the start point.
z = start.Z
if abs(end.Z - z) > 1e-6 or (mid is not None and abs(mid.Z - z) > 1e-6):
    warnings.append("the points were not at one height: the grid is drawn at the height of from_mm")
end = XYZ(end.X, end.Y, z)
if mid is not None:
    mid = XYZ(mid.X, mid.Y, z)
if start.DistanceTo(end) < 1e-6:
    raise ValueError("from_mm and to_mm coincide")
if mid is not None:
    if mid.DistanceTo(start) < 1e-6 or mid.DistanceTo(end) < 1e-6:
        raise ValueError("arc_through_mm coincides with an end point")
    if (end - start).CrossProduct(mid - start).GetLength() < 1e-9:
        raise ValueError("arc_through_mm is on the line from_mm - to_mm: omit it for a straight grid")
    curve = Arc.Create(start, end, mid)
else:
    curve = Line.CreateBound(start, end)

if name is not None and any(name_of(g) == name for g in collect(Grid)):
    raise ValueError("a grid named '%s' already exists" % name)
grid_type = type_of(type_ref, cls=GridType, what="grid type") if type_ref else None

with tx("create_grid"):
    g = Grid.Create(doc, curve)
    if name:
        g.Name = name
    if grid_type is not None and iid(g.GetTypeId()) != iid(grid_type.Id):
        g.ChangeTypeId(grid_type.Id)

gt = doc.GetElement(g.GetTypeId())
result = {"id": iid(g.Id), "name": g.Name, "type": name_of(gt) if gt is not None else None,
          "type_id": iid(g.GetTypeId()), "curved": mid is not None,
          "from_mm": pt_mm(g.Curve.GetEndPoint(0)), "to_mm": pt_mm(g.Curve.GetEndPoint(1)),
          "length_mm": round(g.Curve.Length * MM, 1), "warnings": warnings}
