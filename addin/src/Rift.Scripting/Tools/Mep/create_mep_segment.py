# rift-tool: write
# Create a duct, pipe, cable tray or conduit between two points, or from an open connector whose size and system type it
# follows (rvt-mcp's create_duct, create_pipe, create_cable_tray, create_conduit). inputs: kind, from_mm | from_connector
# {element_id, index?}, to_mm, type, system_type, level, diameter_mm | width_mm + height_mm, connect=true
from Autodesk.Revit.DB.Mechanical import Duct, DuctType, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import Pipe, PipeType, PipingSystemType
from Autodesk.Revit.DB.Electrical import CableTray, CableTrayType, Conduit, ConduitType

KINDS = {"duct": (DuctType, MechanicalSystemType, "DomainHvac"), "pipe": (PipeType, PipingSystemType, "DomainPiping"),
         "cable_tray": (CableTrayType, None, "DomainCableTrayConduit"),
         "conduit": (ConduitType, None, "DomainCableTrayConduit")}
TOLERANCE_MM = 1.0


def index_of(c):
    owner = safe(lambda: c.Owner)
    for i, x in enumerate(connectors_of(owner) if owner is not None else []):
        if safe(lambda: x.Id) == safe(lambda: c.Id):
            return i
    return None


def ref_of(c):
    """(owner id, connector id, index) of a connector, read while it is valid; None for None."""
    if c is None:
        return None
    return (iid(c.Owner.Id), c.Id, index_of(c))


def connector_by(ref):
    """The connector of ref found again on its owner (a Connector object does not survive a regeneration)."""
    owner = doc.GetElement(to_id(ref[0]))
    for c in connectors_of(owner) if owner is not None else []:
        if safe(lambda: c.Id) == ref[1]:
            return c
    return None


def first_of(cls, what):
    items = sorted(collect(cls), key=lambda t: iid(t.Id))
    if not items:
        raise ValueError("the document has no %s: load or create one in Revit" % what)
    return items[0]


def open_at(point, domain, exclude_id):
    """The open end connector of another element at `point` (within 1 mm), same domain, or None."""
    d = 0.05
    box = Outline(XYZ(point.X - d, point.Y - d, point.Z - d), XYZ(point.X + d, point.Y + d, point.Z + d))
    best = None
    for el in FilteredElementCollector(doc).WhereElementIsNotElementType().WherePasses(BoundingBoxIntersectsFilter(box)):
        if iid(el.Id) == exclude_id:
            continue
        for c in connectors_of(el):
            if not is_open_end(c) or safe(lambda: str(c.Domain)) != domain:
                continue
            gap = safe(lambda: c.Origin.DistanceTo(point) * MM, 1e9)
            if gap <= TOLERANCE_MM and (best is None or gap < best[0]):
                best = (gap, c)
    return best[1] if best is not None else None


def overlap_mm(a0, a1, b0, b1):
    """Length (mm) shared by segments a0-a1 and b0-b1 when they lie on one line (within 1 mm), else 0. M8 acceptance:
    connecting a segment drawn over an existing one made Revit drop the new segment ('referenced object is not
    valid'); such an end is now left unconnected with a warning."""
    ax = a1 - a0
    la = ax.GetLength()
    if la * MM < TOLERANCE_MM:
        return 0.0
    u = ax.Normalize()

    def off(p):
        v = p - a0
        return (v - u.Multiply(v.DotProduct(u))).GetLength() * MM

    if off(b0) > TOLERANCE_MM or off(b1) > TOLERANCE_MM:
        return 0.0
    t0, t1 = sorted(((b0 - a0).DotProduct(u), (b1 - a0).DotProduct(u)))
    return max(0.0, min(la, t1) - max(0.0, t0)) * MM


def overlapped_by(ref, a0, a1):
    """Id of ref's owner when it is a straight MEP curve the new segment a0-a1 runs along, else None."""
    if ref is None:
        return None
    owner = doc.GetElement(to_id(ref[0]))
    line = safe(lambda: owner.Location.Curve)
    if line is None or not isinstance(line, Line):
        return None
    return ref[0] if overlap_mm(a0, a1, line.GetEndPoint(0), line.GetEndPoint(1)) > TOLERANCE_MM else None


def positive(key):
    v = arg(key)
    if v is None:
        return None
    v = float(v)
    if v <= 0:
        raise ValueError("%s must be more than 0" % key)
    return v


kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be duct, pipe, cable_tray or conduit, not '%s'" % kind)
type_cls, sys_cls, domain = KINDS[kind]
from_pt, from_conn = arg("from_mm"), arg("from_connector")
if from_pt is not None and from_conn is not None:
    raise ValueError("pass from_mm or from_connector, not both")
if from_pt is None and from_conn is None:
    raise bad_argument("from_mm or from_connector is required")
end = pt(arg("to_mm", required=True))
diameter, width, height = positive("diameter_mm"), positive("width_mm"), positive("height_mm")
want_connect = bool(arg("connect", True))
warnings = []

seg_type = type_of(arg("type"), cls=type_cls, what="%s type" % kind) if arg("type") else first_of(type_cls, "%s type" % kind)

start_conn = None
if from_conn is not None:
    get = getattr(from_conn, "get", None)
    if get is None or get("element_id") is None:
        raise ValueError("from_connector must be {element_id, index?}")
    host = element(get("element_id"), "from_connector element")
    conns = connectors_of(host)
    if not conns:
        raise ValueError("element %d (%s) has no MEP connector" % (iid(host.Id), cat_name(host)))
    idx = get("index")
    if idx is None:
        cands = [(i, c) for i, c in enumerate(conns) if is_open_end(c) and safe(lambda: str(c.Domain)) == domain]
        if not cands:
            raise ValueError("element %d has no open %s connector: pass index" % (iid(host.Id), kind))
        idx = min(cands, key=lambda ic: ic[1].Origin.DistanceTo(end))[0]
    idx = int(idx)
    if idx < 0 or idx >= len(conns):
        raise ValueError("connector index %d is out of range: element %d has %d connectors (0 to %d)"
                         % (idx, iid(host.Id), len(conns), len(conns) - 1))
    start_conn = conns[idx]
    if not is_open_end(start_conn):
        raise ValueError("connector %d of element %d is not an open end connector" % (idx, iid(host.Id)))
    if safe(lambda: str(start_conn.Domain)) != domain:
        raise ValueError("connector %d of element %d is of domain %s, a %s needs %s"
                         % (idx, iid(host.Id), start_conn.Domain, kind, domain))
    start = start_conn.Origin
else:
    start = pt(from_pt)
if start.DistanceTo(end) * MM < 1.0:
    raise ValueError("the start and end points coincide")

# Size: the arguments win; otherwise a size taken from the start connector (a warning, not an error, if Revit refuses it).
inherited = False
if start_conn is not None and diameter is None and width is None and height is None:
    shape = safe(lambda: str(start_conn.Shape))
    if shape == "Round":
        diameter = safe(lambda: 2 * start_conn.Radius * MM)
    elif shape in ("Rectangular", "Oval"):
        width, height = safe(lambda: start_conn.Width * MM), safe(lambda: start_conn.Height * MM)
    inherited = True
# to check in Revit: a pipe connector's radius gives the nominal diameter the pipe size table expects
shape_of_type = safe(lambda: str(seg_type.Shape)) if kind == "duct" else None
if kind == "duct":
    if shape_of_type == "Round" and (width is not None or height is not None):
        if inherited:
            width = height = None
            warnings.append("round duct type: the connector's rectangular size is not used")
        else:
            raise ValueError("duct type '%s' is round: pass diameter_mm, not width_mm/height_mm" % name_of(seg_type))
    if shape_of_type in ("Rectangular", "Oval") and diameter is not None:
        if inherited:
            diameter = None
            warnings.append("%s duct type: the connector's diameter is not used" % shape_of_type.lower())
        else:
            raise ValueError("duct type '%s' is %s: pass width_mm and height_mm" % (name_of(seg_type), shape_of_type.lower()))
elif kind in ("pipe", "conduit"):
    if (width is not None or height is not None) and not inherited:
        raise ValueError("a %s takes diameter_mm, not width_mm/height_mm" % kind)
    width = height = None
else:
    if diameter is not None and not inherited:
        raise ValueError("a cable tray takes width_mm and height_mm, not diameter_mm")
    diameter = None
SIZE_BIPS = {"duct": ("RBS_CURVE_DIAMETER_PARAM", "RBS_CURVE_WIDTH_PARAM", "RBS_CURVE_HEIGHT_PARAM"),
             "pipe": ("RBS_PIPE_DIAMETER_PARAM", None, None),
             "cable_tray": (None, "RBS_CABLETRAY_WIDTH_PARAM", "RBS_CABLETRAY_HEIGHT_PARAM"),
             "conduit": ("RBS_CONDUIT_DIAMETER_PARAM", None, None)}
sizes = [(b, v) for b, v in zip(SIZE_BIPS[kind], (diameter, width, height)) if b is not None and v is not None]

valid_pipe_sizes = None
if kind == "pipe":
    rule = safe(lambda: seg_type.RoutingPreferenceManager.GetRule(RoutingPreferenceRuleGroupType.Segments, 0))
    segment = safe(lambda: doc.GetElement(rule.MEPPartId))
    valid_pipe_sizes = safe(lambda: sorted(round(s.NominalDiameter * MM, 1) for s in segment.GetSizes()))

# System type (duct, pipe): the argument, else the start connector's, else the first of the domain.
sys_type = None
if sys_cls is None:
    if arg("system_type"):
        raise ValueError("cable trays and conduits have no system type")
elif arg("system_type"):
    sys_type = find_one(collect(sys_cls), arg("system_type"), "%s system type" % kind)
else:
    if start_conn is not None:
        s = safe(lambda: start_conn.MEPSystem)
        t = safe(lambda: doc.GetElement(s.GetTypeId())) if s is not None else None
        if t is None:
            owner = start_conn.Owner
            for bip in ("RBS_DUCT_SYSTEM_TYPE_PARAM", "RBS_PIPING_SYSTEM_TYPE_PARAM"):
                tid = safe(lambda: owner.get_Parameter(getattr(BuiltInParameter, bip)).AsElementId())
                if tid is not None and iid(tid) > 0:
                    t = doc.GetElement(tid)
                    break
        if t is not None and isinstance(t, sys_cls):
            sys_type = t
    if sys_type is None:
        sys_type = first_of(sys_cls, "%s system type" % kind)

lvl = level(arg("level"), z_mm=start.Z * MM)
host_id = iid(start_conn.Owner.Id) if start_conn is not None else -1
end_conn = open_at(end, domain, host_id) if want_connect else None
other_start = open_at(start, domain, -1) if want_connect and start_conn is None else None
start_ref, end_ref = ref_of(start_conn or other_start), ref_of(end_conn)
not_connected = []
for label, ref in (("start", start_ref), ("end", end_ref)):
    over = overlapped_by(ref, start, end)
    if over is not None:
        reason = "the new %s runs along element %d (overlapping segment): its %s end is left unconnected" % (kind, over, label)
        warnings.append(reason)
        not_connected.append({"end": label, "element_id": over, "index": ref[2], "reason": reason})
        if label == "start":
            start_ref = None
        else:
            end_ref = None

with tx("create_mep_segment"):
    try:
        if kind == "duct":
            seg = Duct.Create(doc, sys_type.Id, seg_type.Id, lvl.Id, start, end)
        elif kind == "pipe":
            seg = Pipe.Create(doc, sys_type.Id, seg_type.Id, lvl.Id, start, end)
        elif kind == "cable_tray":
            seg = CableTray.Create(doc, seg_type.Id, start, end, lvl.Id)
        else:
            seg = Conduit.Create(doc, seg_type.Id, start, end, lvl.Id)
    except Exception as e:
        raise ValueError("Revit could not create the %s: %s" % (kind, e))
    for bip, v in sizes:
        p = seg.get_Parameter(getattr(BuiltInParameter, bip))
        ok = p is not None and not p.IsReadOnly and p.Set(v / MM)
        if not ok:
            hint = (" (sizes of this pipe type: %s mm)" % valid_pipe_sizes) if valid_pipe_sizes else ""
            if inherited:
                warnings.append("the connector size %.1f mm is not available for this type: type default kept%s" % (v, hint))
            else:
                raise ValueError("Revit refused %.1f mm for %s: not a size of type '%s'%s"
                                 % (v, bip, name_of(seg_type), hint))
    doc.Regenerate()
    # M8 fix (M7 acceptance, "The referenced object is not valid" when another duct exists): Connector objects read
    # before the creation and the regeneration may no longer be valid, and the old code dereferenced them again in its
    # except branch. Each connector is now found again from its owner's id and its connector id after the
    # regeneration (and after each connection), and only the ids kept beforehand are used in messages.
    # M8 acceptance: a failed connection never makes the creation fail. Each connection runs in a sub-transaction; when
    # Revit refuses it, or when the new segment no longer exists after it, the sub-transaction is rolled back and the
    # end is reported in not_connected with the reason. The segment is always read again by its id.
    seg_id = seg.Id
    connected = []
    targets = [("start", start, start_ref), ("end", end, end_ref)]
    if targets[0][2] is not None and targets[1][2] is not None and targets[0][2][0] == targets[1][2][0]:
        reason = ("both ends meet open connectors of element %d (an overlapping segment?): the end is left"
                  " unconnected" % targets[1][2][0])
        warnings.append(reason)
        not_connected.append({"end": "end", "element_id": targets[1][2][0], "index": targets[1][2][2], "reason": reason})
        targets[1] = ("end", end, None)
    for label, point, ref in targets:
        if ref is None:
            continue
        ends = [c for c in connectors_of(doc.GetElement(seg_id)) if safe(lambda: c.ConnectorType) == ConnectorType.End]
        other = connector_by(ref)
        if other is None or not ends:
            reason = "the open connector of element %d at the %s is no longer available" % (ref[0], label)
            warnings.append(reason)
            not_connected.append({"end": label, "element_id": ref[0], "index": ref[2], "reason": reason})
            continue
        mine = min(ends, key=lambda c: c.Origin.DistanceTo(point))
        sub = SubTransaction(doc)
        sub.Start()
        try:
            mine.ConnectTo(other)
            doc.Regenerate()
            again = doc.GetElement(seg_id)
            if again is None or not again.IsValidObject:
                raise ValueError("Revit removed the new %s when connecting it" % kind)
            sub.Commit()
            connected.append({"end": label, "element_id": ref[0], "index": ref[2]})
        except Exception as e:
            if sub.HasStarted() and not sub.HasEnded():
                sub.RollBack()
            reason = "could not connect the %s end to element %d: %s" % (label, ref[0], getattr(e, "Message", e))
            warnings.append(reason)
            not_connected.append({"end": label, "element_id": ref[0], "index": ref[2], "reason": reason})
    seg = doc.GetElement(seg_id)
    if seg is None or not seg.IsValidObject:
        raise ValueError("Revit did not keep the new %s" % kind)
    size = {}
    for bip, key in zip(SIZE_BIPS[kind], ("diameter_mm", "width_mm", "height_mm")):
        p = seg.get_Parameter(getattr(BuiltInParameter, bip)) if bip is not None else None
        if p is not None and p.HasValue:
            size[key] = round(p.AsDouble() * MM, 1)
result = {"id": iid(seg.Id), "kind": kind, "type": {"id": iid(seg_type.Id), "name": name_of(seg_type)},
          "system_type": {"id": iid(sys_type.Id), "name": name_of(sys_type)} if sys_type is not None else None,
          "level": {"id": iid(lvl.Id), "name": lvl.Name}, "from_mm": pt_mm(start), "to_mm": pt_mm(end),
          "length_mm": round(start.DistanceTo(end) * MM, 1), "size": size, "size_from_connector": inherited,
          "connected": connected, "not_connected": not_connected, "warnings": warnings}
