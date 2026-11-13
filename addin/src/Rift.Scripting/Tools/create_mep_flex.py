# rift-tool: write
# Create a flex duct or a flex pipe through points (FlexDuct.Create, FlexPipe.Create), connected to the open connectors
# found at its two ends, whose size and system type it follows (M8). inputs: kind, points_mm, type, system_type, level,
# diameter_mm, connect=true
from Autodesk.Revit.DB.Mechanical import FlexDuct, FlexDuctType, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import FlexPipe, FlexPipeType, PipingSystemType

KINDS = {"flex_duct": (FlexDuctType, MechanicalSystemType, "DomainHvac", "RBS_CURVE_DIAMETER_PARAM"),
         "flex_pipe": (FlexPipeType, PipingSystemType, "DomainPiping", "RBS_PIPE_DIAMETER_PARAM")}
TOLERANCE_MM = 1.0


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def connectors_of(el):
    cm = safe(lambda: el.ConnectorManager)
    if cm is None:
        mm = safe(lambda: el.MEPModel)
        cm = safe(lambda: mm.ConnectorManager) if mm is not None else None
    return [c for c in cm.Connectors] if cm is not None else []


def is_open_end(c):
    return safe(lambda: c.ConnectorType) == ConnectorType.End and not safe(lambda: c.IsConnected, True)


def open_at(point, domain):
    """(owner id, connector id) of an open end connector of another element within 1 mm of point, or None."""
    d = 0.05
    box = Outline(XYZ(point.X - d, point.Y - d, point.Z - d), XYZ(point.X + d, point.Y + d, point.Z + d))
    best = None
    for el in FilteredElementCollector(doc).WhereElementIsNotElementType().WherePasses(BoundingBoxIntersectsFilter(box)):
        for c in connectors_of(el):
            if not is_open_end(c) or safe(lambda: str(c.Domain)) != domain:
                continue
            gap = safe(lambda: c.Origin.DistanceTo(point) * MM, 1e9)
            if gap <= TOLERANCE_MM and (best is None or gap < best[0]):
                best = (gap, c)
    if best is None:
        return None
    c = best[1]
    return {"owner": iid(c.Owner.Id), "cid": c.Id, "radius_mm": safe(lambda: c.Radius * MM),
            "system_type": safe(lambda: c.MEPSystem.GetTypeId())}


def connector_by(ref):
    owner = doc.GetElement(to_id(ref["owner"]))
    for c in connectors_of(owner) if owner is not None else []:
        if safe(lambda: c.Id) == ref["cid"]:
            return c
    return None


kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be flex_duct or flex_pipe")
type_cls, sys_cls, domain, diameter_bip = KINDS[kind]
points = pts(arg("points_mm", required=True))
if len(points) < 2:
    raise ValueError("a flex segment needs at least 2 points")
if len(points) > 200:
    raise ValueError("%d points: 200 at most" % len(points))
for i in range(len(points) - 1):
    if points[i].DistanceTo(points[i + 1]) * MM < 1.0:
        raise ValueError("points %d and %d coincide" % (i + 1, i + 2))
want_connect = bool(arg("connect", True))
start_ref = open_at(points[0], domain) if want_connect else None
end_ref = open_at(points[-1], domain) if want_connect else None
if arg("type"):
    seg_type = find_one(collect(type_cls), arg("type"), "%s type" % kind)
else:
    types = sorted(collect(type_cls), key=lambda t: iid(t.Id))
    if not types:
        raise ValueError("the document has no %s type: load one in Revit" % kind)
    seg_type = types[0]
if arg("system_type"):
    sys_type = find_one(collect(sys_cls), arg("system_type"), "system type")
else:
    sys_type = None
    for ref in (start_ref, end_ref):
        tid = ref["system_type"] if ref is not None else None
        if tid is not None and iid(tid) > 0 and isinstance(doc.GetElement(tid), sys_cls):
            sys_type = doc.GetElement(tid)
            break
    if sys_type is None:
        systems = sorted(collect(sys_cls), key=lambda t: iid(t.Id))
        if not systems:
            raise ValueError("the document has no system type for a %s" % kind)
        sys_type = systems[0]
diameter = arg("diameter_mm")
if diameter is not None and float(diameter) <= 0:
    raise ValueError("diameter_mm must be more than 0")
if diameter is None:
    for ref in (start_ref, end_ref):
        if ref is not None and ref["radius_mm"]:
            diameter = 2 * ref["radius_mm"]
            break
lvl = level(arg("level"), z_mm=min(p.Z for p in points) * MM)
xyz = List[XYZ]()
for p in points:
    xyz.Add(p)
warnings = []
with tx("create_mep_flex"):
    try:
        if kind == "flex_duct":
            seg = FlexDuct.Create(doc, sys_type.Id, seg_type.Id, lvl.Id, xyz)
        else:
            seg = FlexPipe.Create(doc, sys_type.Id, seg_type.Id, lvl.Id, xyz)
    except Exception as e:
        raise ValueError("Revit could not create the %s: %s" % (kind, getattr(e, "Message", e)))
    if diameter is not None:
        p = seg.get_Parameter(getattr(BuiltInParameter, diameter_bip))
        if p is None or p.IsReadOnly or not p.Set(float(diameter) / MM):
            warnings.append("Revit refused a diameter of %.1f mm: type default kept" % float(diameter))
    doc.Regenerate()
    connected = []
    for label, point, ref in (("start", points[0], start_ref), ("end", points[-1], end_ref)):
        if ref is None:
            continue
        other = connector_by(ref)
        ends = [c for c in connectors_of(doc.GetElement(seg.Id)) if safe(lambda: c.ConnectorType) == ConnectorType.End]
        if other is None or not ends:
            continue
        mine = min(ends, key=lambda c: c.Origin.DistanceTo(point))
        try:
            mine.ConnectTo(other)
            connected.append({"end": label, "element_id": ref["owner"]})
        except Exception as e:
            warnings.append("could not connect the %s to element %d: %s" % (label, ref["owner"], e))
    p = seg.get_Parameter(getattr(BuiltInParameter, diameter_bip))
    size = round(p.AsDouble() * MM, 1) if p is not None and p.HasValue else None
result = {"id": iid(seg.Id), "kind": kind, "type": {"id": iid(seg_type.Id), "name": name_of(seg_type)},
          "system_type": {"id": iid(sys_type.Id), "name": name_of(sys_type)}, "level": {"id": iid(lvl.Id), "name": lvl.Name},
          "points_mm": [pt_mm(p) for p in points], "diameter_mm": size, "connected": connected, "warnings": warnings}
