# rift-tool: write
# Create a beam system inside a closed boundary on a level, beams parallel to one boundary edge (BeamSystem.Create),
# with an optional beam type and elevation (M8). inputs: boundary_mm, level, direction_edge=0, beam_type, elevation_mm

lvl = level(arg("level", required=True))
corners = pts(arg("boundary_mm", required=True), lvl.ProjectElevation * MM)
if len(corners) > 3 and corners[0].DistanceTo(corners[-1]) < 1e-6:
    corners = corners[:-1]
if len(corners) < 3:
    raise ValueError("a beam system boundary needs at least three points")
corners = [XYZ(c.X, c.Y, lvl.ProjectElevation) for c in corners]
edges = lines(corners, True)
edge = int(arg("direction_edge", 0) or 0)
if edge < 0 or edge >= len(edges):
    raise ValueError("direction_edge must be between 0 and %d" % (len(edges) - 1))
beam_type = None
if arg("beam_type"):
    beam_type = type_of(arg("beam_type"), cat=BuiltInCategory.OST_StructuralFraming, cls=FamilySymbol,
                        what="structural framing type")
elevation = arg("elevation_mm")
profile = List[Curve]()
for c in edges:
    profile.Add(c)
with tx("create_beam_system"):
    try:
        bs = BeamSystem.Create(doc, profile, lvl, edge, False)
    except Exception as e:
        raise ValueError("Revit could not create the beam system: %s" % getattr(e, "Message", e))
    if beam_type is not None:
        activate(beam_type)
        bs.BeamType = beam_type
    if elevation is not None:
        bs.Elevation = float(elevation) / MM
    doc.Regenerate()
    beams = sorted(iid(i) for i in bs.GetBeamIds())
    bt = bs.BeamType
result = {"id": iid(bs.Id), "level": {"id": iid(lvl.Id), "name": lvl.Name}, "direction_edge": edge,
          "boundary_mm": [pt_mm(c) for c in corners], "beam_type": name_of(bt) if bt is not None else None,
          "beams": listed(beams)}
