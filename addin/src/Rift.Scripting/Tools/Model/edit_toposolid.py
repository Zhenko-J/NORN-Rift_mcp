# rift-tool: write
# Edit a toposolid (M8 modelling): add a sub-division from a boundary (a path, a lawn), or let an element (a floor used as
# a building pad, a foundation) excavate it, or remove that excavation. Points and shape: edit_slab_shape. inputs:
# toposolid, operation, boundary_mm, type, element
OPERATIONS = ("subdivide", "excavate", "remove_excavation")
topo = element(arg("toposolid", required=True), "toposolid")
if not isinstance(topo, Toposolid):
    raise ValueError("element %d is a %s, not a toposolid" % (iid(topo.Id), cat_name(topo)))
operation = str(arg("operation", required=True))
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s, not '%s'" % (", ".join(OPERATIONS), operation))
profiles = List[CurveLoop]()
ttype = None
cutter = None
if operation == "subdivide":
    if iid(topo.HostTopoId) > 0:
        raise ValueError("toposolid %d is itself a sub-division: subdivide its host %d" % (iid(topo.Id), iid(topo.HostTopoId)))
    boundary = arg("boundary_mm", required=True)
    if len(boundary) < 3:
        raise ValueError("boundary_mm needs at least three points [x, y] mm")
    lv = doc.GetElement(topo.LevelId)
    z = lv.ProjectElevation if lv is not None else 0.0
    profiles.Add(curve_loop([XYZ(p.X, p.Y, z) for p in pts(boundary)]))
    type_ref = arg("type")
    ttype = type_of(type_ref, cls=ToposolidType, what="toposolid type") if type_ref else None
else:
    cutter = element(arg("element", required=True), "element")
    if operation == "excavate" and not topo.CanBeExcavatedBy(cutter.Id):
        raise ValueError("element %d (%s) cannot excavate toposolid %d" % (iid(cutter.Id), cat_name(cutter), iid(topo.Id)))

made = None
with tx("edit_toposolid"):
    if operation == "subdivide":
        made = topo.CreateSubDivision(doc, ttype.Id, profiles) if ttype is not None else topo.CreateSubDivision(doc, profiles)
    elif operation == "excavate":
        topo.ExcavateBy(cutter.Id)
    else:
        topo.RemoveExcavationBy(cutter.Id)
    doc.Regenerate()

result = {"toposolid": iid(topo.Id), "operation": operation,
          "sub_division": iid(made.Id) if made is not None else None,
          "sub_divisions": [iid(i) for i in topo.GetSubDivisionIds()][:200],
          "element": iid(cutter.Id) if cutter is not None else None}
