# rift-tool: write
# Set the size of ducts, pipes, cable trays and conduits, and the slope of pipes (M8). Revit's Duct/Pipe Sizing tool
# has no API: the size is given, not computed. A slope moves the end point of the pipe (its start stays), so connected
# elements may follow or disconnect: the answer says which ends are connected before and after.
# inputs: element_ids, diameter_mm, width_mm, height_mm, slope_pct, slope_down=true
from Autodesk.Revit.DB.Mechanical import Duct
from Autodesk.Revit.DB.Plumbing import Pipe
from Autodesk.Revit.DB.Electrical import CableTray, Conduit

BIPS = {"duct": ("RBS_CURVE_DIAMETER_PARAM", "RBS_CURVE_WIDTH_PARAM", "RBS_CURVE_HEIGHT_PARAM"),
        "pipe": ("RBS_PIPE_DIAMETER_PARAM", None, None),
        "cable_tray": (None, "RBS_CABLETRAY_WIDTH_PARAM", "RBS_CABLETRAY_HEIGHT_PARAM"),
        "conduit": ("RBS_CONDUIT_DIAMETER_PARAM", None, None)}


def kind_of(el):
    for cls, k in ((Duct, "duct"), (Pipe, "pipe"), (CableTray, "cable_tray"), (Conduit, "conduit")):
        if isinstance(el, cls):
            return k
    return None


def positive(key):
    v = arg(key)
    if v is None:
        return None
    if float(v) <= 0:
        raise ValueError("%s must be more than 0" % key)
    return float(v)


def pipe_sizes(el):
    """Nominal diameters (mm) of the pipe's segment (PipeSegment.GetSizes), or None when Revit does not give them."""
    seg = safe(lambda: el.PipeSegment)
    if seg is None:
        sid = safe(lambda: el.get_Parameter(BuiltInParameter.RBS_PIPE_SEGMENT_PARAM).AsElementId())
        seg = safe(lambda: doc.GetElement(sid)) if sid is not None else None
    return safe(lambda: sorted(round(s.NominalDiameter * MM, 1) for s in seg.GetSizes())) if seg is not None else None


def state(el, k):
    d = {"id": iid(el.Id), "kind": k}
    for bip, key in zip(BIPS[k], ("diameter_mm", "width_mm", "height_mm")):
        p = el.get_Parameter(getattr(BuiltInParameter, bip)) if bip else None
        if p is not None and p.HasValue:
            d[key] = round(p.AsDouble() * MM, 1)
    c = safe(lambda: el.Location.Curve)
    if c is not None:
        a, b = c.GetEndPoint(0), c.GetEndPoint(1)
        run = math.hypot(b.X - a.X, b.Y - a.Y)
        d["from_mm"], d["to_mm"] = pt_mm(a), pt_mm(b)
        d["slope_pct"] = round((b.Z - a.Z) / run * 100.0, 3) if run > 1e-9 else None
    cm = safe(lambda: el.ConnectorManager)
    d["connected_ends"] = sum(1 for x in (cm.Connectors if cm is not None else [])
                              if safe(lambda: x.ConnectorType) == ConnectorType.End and safe(lambda: x.IsConnected, False))
    return d


diameter, width, height = positive("diameter_mm"), positive("width_mm"), positive("height_mm")
slope = arg("slope_pct")
if slope is not None:
    slope = float(slope)
    if slope < 0 or slope > 100:
        raise ValueError("slope_pct is between 0 and 100")
down = bool(arg("slope_down", True))
if diameter is None and width is None and height is None and slope is None:
    raise ValueError("nothing to change: pass diameter_mm, width_mm, height_mm or slope_pct")
elements = []
for ref in arg("element_ids", required=True):
    el = element(ref, "MEP segment")
    k = kind_of(el)
    if k is None:
        raise ValueError("element %d (%s) is not a duct, pipe, cable tray or conduit" % (iid(el.Id), cat_name(el)))
    if all(iid(e.Id) != iid(el.Id) for e, _ in elements):
        elements.append((el, k))
if len(elements) > 2000:
    raise ValueError("%d segments: 2000 at most per call" % len(elements))
plan = []
for el, k in elements:
    sets = []
    for bip, v, key in zip(BIPS[k], (diameter, width, height), ("diameter_mm", "width_mm", "height_mm")):
        if v is None:
            continue
        if bip is None:
            raise ValueError("element %d is a %s: it takes no %s" % (iid(el.Id), k, key))
        p = el.get_Parameter(getattr(BuiltInParameter, bip))
        if p is None or p.IsReadOnly:
            raise ValueError("element %d has no editable %s (a round duct has no width, a rectangular one no diameter)"
                             % (iid(el.Id), key))
        if k == "pipe" and key == "diameter_mm":
            # M8 acceptance: a diameter outside the pipe segment's size table (47 mm on a copper segment) was kept.
            sizes = pipe_sizes(el)
            if sizes and all(abs(s - v) > 0.05 for s in sizes):
                raise ValueError("%.1f mm is not a size of the segment of pipe %d: sizes %s mm" % (v, iid(el.Id), sizes))
        sets.append((p, v, key))
    curve = None
    if slope is not None:
        if k != "pipe":
            raise ValueError("element %d is a %s: slope_pct is for pipes" % (iid(el.Id), k))
        c = el.Location.Curve
        a, b = c.GetEndPoint(0), c.GetEndPoint(1)
        run = math.hypot(b.X - a.X, b.Y - a.Y)
        if run < 1e-6:
            raise ValueError("pipe %d is vertical: no slope" % iid(el.Id))
        z = a.Z + (-1.0 if down else 1.0) * run * slope / 100.0
        curve = Line.CreateBound(a, XYZ(b.X, b.Y, z))
    plan.append((el, k, sets, curve))
before = [state(el, k) for el, k in elements[:200]]
with tx("set_mep_size"):
    for el, k, sets, curve in plan:
        for p, v, key in sets:
            if not p.Set(v / MM):
                raise ValueError("Revit refused %s %.1f mm on element %d (not a size of its type)" % (key, v, iid(el.Id)))
        if curve is not None:
            el.Location.Curve = curve
    doc.Regenerate()
    after = [state(el, k) for el, k in elements[:200]]
    disconnected = [a["id"] for a, b in zip(after, before) if a.get("connected_ends", 0) < b.get("connected_ends", 0)]
result = {"changed": listed([iid(el.Id) for el, k in elements]), "before": before, "after": after,
          "disconnected": disconnected}
