# rift-tool: write
# Insert an elbow, tee, cross, union or transition between open MEP connectors; the fitting comes from the routing
# preferences of the segment type (rvt-mcp's create_mep_fitting). inputs: kind, connectors [{element_id, index?}]
# (2 for elbow/union/transition, 3 for tee: main, main, branch; 4 for cross); a missing index takes the open end
# connector nearest to the other connectors
DOMAINS = {"DomainHvac": "mechanical", "DomainPiping": "piping", "DomainElectrical": "electrical",
           "DomainCableTrayConduit": "cable_tray_conduit", "DomainUndefined": "undefined"}
COUNTS = {"elbow": 2, "union": 2, "transition": 2, "tee": 3, "cross": 4}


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
    if cm is None:
        return []
    return [c for c in cm.Connectors]


def domain_of(c):
    d = safe(lambda: str(c.Domain))
    return DOMAINS.get(d, d)


def is_open_end(c):
    return safe(lambda: c.ConnectorType) == ConnectorType.End and not safe(lambda: c.IsConnected, True)


def curve_of(el):
    lc = safe(lambda: el.Location)
    c = safe(lambda: lc.Curve)
    return [pt_mm(c.GetEndPoint(0)), pt_mm(c.GetEndPoint(1))] if c is not None else None


kind = arg("kind", required=True)
if kind not in COUNTS:
    raise ValueError("kind must be elbow, tee, union, cross or transition, not '%s'" % kind)
specs = list(arg("connectors", required=True))
if len(specs) != COUNTS[kind]:
    raise ValueError("a %s joins %d connectors, %d given" % (kind, COUNTS[kind], len(specs)))
resolved = []
for n, s in enumerate(specs):
    get = getattr(s, "get", None)
    if get is None or get("element_id") is None:
        raise ValueError("connectors[%d] must be {element_id, index?}" % n)
    el = element(get("element_id"), "connectors[%d] element" % n)
    conns = connectors_of(el)
    if not conns:
        raise ValueError("element %d (%s) has no MEP connector" % (iid(el.Id), cat_name(el)))
    idx = get("index")
    if idx is not None:
        idx = int(idx)
        if idx < 0 or idx >= len(conns):
            raise ValueError("connector index %d is out of range: element %d has %d connectors (0 to %d)"
                             % (idx, iid(el.Id), len(conns), len(conns) - 1))
    resolved.append([el, conns, idx])
ids = [iid(r[0].Id) for r in resolved]
if len(set(ids)) != len(ids):
    raise ValueError("each connector of a fitting must be on a different element (got %s)" % ids)
# A missing index: the open end nearest to the connectors already designated, else to the other elements' open ends.
fixed = [r[1][r[2]].Origin for r in resolved if r[2] is not None]
for r in resolved:
    if r[2] is not None:
        continue
    cands = [(i, c) for i, c in enumerate(r[1]) if is_open_end(c)]
    if not cands:
        raise ValueError("element %d has no open end connector: pass index" % iid(r[0].Id))
    targets = fixed or [c.Origin for o in resolved if o is not r for c in o[1] if is_open_end(c)]
    if targets:
        r[2] = min(cands, key=lambda ic: min(ic[1].Origin.DistanceTo(t) for t in targets))[0]
    else:
        r[2] = cands[0][0]
chosen = [r[1][r[2]] for r in resolved]
for r, c in zip(resolved, chosen):
    if not is_open_end(c):
        raise ValueError("connector %d of element %d is not an open end connector (connected or not an end)"
                         % (r[2], iid(r[0].Id)))
doms = set(domain_of(c) for c in chosen)
if len(doms) != 1:
    raise ValueError("the connectors are of different domains (%s)" % ", ".join(sorted(str(d) for d in doms)))
if list(doms)[0] == "electrical":
    raise ValueError("electrical connectors take no fitting: use connect_mep_elements or a circuit")
warnings = []
spread = max(a.Origin.DistanceTo(b.Origin) for a in chosen for b in chosen) * MM
if kind in ("union", "transition") and spread > 1.0:
    warnings.append("the connectors are %.1f mm apart; a %s expects them to meet" % (spread, kind))
# to check in Revit: whether NewElbowFitting/NewTeeFitting accept segments whose ends do not meet (trim/extend)
before = [{"element_id": iid(r[0].Id), "index": r[2], "origin_mm": pt_mm(c.Origin), "curve_mm": curve_of(r[0])}
          for r, c in zip(resolved, chosen)]
with tx("create_mep_fitting"):
    try:
        if kind == "elbow":
            fit = doc.Create.NewElbowFitting(chosen[0], chosen[1])
        elif kind == "union":
            fit = doc.Create.NewUnionFitting(chosen[0], chosen[1])
        elif kind == "transition":
            fit = doc.Create.NewTransitionFitting(chosen[0], chosen[1])
        elif kind == "tee":
            fit = doc.Create.NewTeeFitting(chosen[0], chosen[1], chosen[2])
        else:
            fit = doc.Create.NewCrossFitting(chosen[0], chosen[1], chosen[2], chosen[3])
    except Exception as e:
        raise ValueError("Revit could not insert the %s: %s (check that the type's routing preferences define a %s"
                         " and that the geometry allows it)" % (kind, e, kind))
    if fit is None:
        raise ValueError("Revit inserted no %s: check the routing preferences of the segment type" % kind)
    doc.Regenerate()
    after = []
    for r in resolved:
        c = connectors_of(r[0])[r[2]]
        after.append({"element_id": iid(r[0].Id), "index": r[2], "is_connected": safe(lambda: bool(c.IsConnected)),
                      "origin_mm": safe(lambda: pt_mm(c.Origin)), "curve_mm": curve_of(r[0])})
    sym = safe(lambda: fit.Symbol)
    info = dict(summary(fit), family=name_of(safe(lambda: sym.Family)) if sym is not None else None,
                type=name_of(sym) if sym is not None else None)
result = {"kind": kind, "fitting": info, "before": before, "after": after, "modified": sorted(ids),
          "warnings": warnings}
