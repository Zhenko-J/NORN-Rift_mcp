# rift-tool: write
# Create a railing along a sketched path on a level, or on a stairs or ramp host (its treads or stringers) (M8 modelling).
# inputs: path_mm, closed, level, host, type, position, base_offset_mm
from Autodesk.Revit.DB.Architecture import Railing, RailingType, RailingPlacementPosition

path = arg("path_mm")
host_ref = arg("host")
if (path is None) == (host_ref is None or host_ref == ""):
    raise ValueError("pass path_mm (with level) or host (a stairs or ramp id), one of them")
type_ref = arg("type")
if type_ref:
    rtype = type_of(type_ref, cls=RailingType, what="railing type")
else:
    rtype = None
    for group in ("RailingsTypeForStairs", "StairsRailingType", "RailingsTypeForRamps"):
        tid = doc.GetDefaultElementTypeId(getattr(ElementTypeGroup, group))
        if tid is not None and iid(tid) > 0:
            rtype = doc.GetElement(tid)
            break
    if rtype is None:
        found = list(collect(RailingType))
        if not found:
            raise ValueError("the document has no railing type: load one first")
        rtype = found[0]
offset = arg("base_offset_mm")
pos_name = str(arg("position", "treads") or "treads")
if pos_name not in ("treads", "stringer"):
    raise ValueError("position must be treads or stringer, not '%s'" % pos_name)
position = RailingPlacementPosition.Treads if pos_name == "treads" else RailingPlacementPosition.Stringer

host = None
lv = None
loop = None
if host_ref is not None and host_ref != "":
    host = element(host_ref, "host")
    if not Railing.IsValidHostForNewRailing(doc, host.Id):
        raise ValueError("element %d (%s) cannot host a new railing: pass stairs or a ramp" % (iid(host.Id), cat_name(host)))
else:
    lv = level(arg("level", required=True))
    if len(path) < 2:
        raise ValueError("path_mm needs at least two points [x, y] mm")
    if len(path) > 500:
        raise ValueError("%d points: at most 500 per railing" % len(path))
    z = lv.ProjectElevation
    points = [XYZ(p.X, p.Y, z) for p in pts(path)]
    closed = bool(arg("closed", False)) and len(points) > 2
    loop = CurveLoop()
    for c in lines(points, closed):
        loop.Append(c)
    if not Railing.IsValidPathForRailing(loop):
        raise ValueError("path_mm is not a valid railing path (continuous, not crossing itself, in one plane)")

with tx("create_railing"):
    if host is not None:
        made = [doc.GetElement(i) for i in Railing.Create(doc, host.Id, rtype.Id, position)]
    else:
        made = [Railing.Create(doc, loop, rtype.Id, lv.Id)]
    if offset is not None:
        for r in made:
            p = r.get_Parameter(BuiltInParameter.STAIRS_RAILING_HEIGHT_OFFSET)
            if p is not None and not p.IsReadOnly:
                p.Set(float(offset) / MM)
    doc.Regenerate()

rows = []
for r in made:
    length = sum(c.Length for c in r.GetPath())
    rows.append({"id": iid(r.Id), "host": iid(r.HostId) if r.HasHost else None, "length_mm": round(length * MM, 1)})
result = {"type": name_of(rtype), "type_id": iid(rtype.Id), "placed_on": "host" if host is not None else "path",
          "level": name_of(lv) if lv is not None else None, "position": pos_name if host is not None else None,
          "created": listed(ids_of(made)), "railings": rows[:50]}
