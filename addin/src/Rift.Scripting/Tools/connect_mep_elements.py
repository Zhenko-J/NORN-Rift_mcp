# rift-tool: write
# Connect two MEP connectors that already meet (Connector.ConnectTo moves nothing), same domain (rvt-mcp's
# connect_mep_elements). inputs: from_connector {element_id, index?}, to_connector {element_id, index?}; a missing index
# takes the open end connector nearest to the other element
DOMAINS = {"DomainHvac": "mechanical", "DomainPiping": "piping", "DomainElectrical": "electrical",
           "DomainCableTrayConduit": "cable_tray_conduit", "DomainUndefined": "undefined"}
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
    if cm is None:
        return []
    return [c for c in cm.Connectors]


def domain_of(c):
    d = safe(lambda: str(c.Domain))
    return DOMAINS.get(d, d)


def is_open_end(c):
    return safe(lambda: c.ConnectorType) == ConnectorType.End and not safe(lambda: c.IsConnected, True)


def spec(s, what):
    """(element, connectors, index or None) of a connector designation {element_id, index?}."""
    get = getattr(s, "get", None)
    if get is None or get("element_id") is None:
        raise ValueError("%s must be {element_id, index?}" % what)
    el = element(get("element_id"), what)
    conns = connectors_of(el)
    if not conns:
        raise ValueError("element %d (%s) has no MEP connector" % (iid(el.Id), cat_name(el)))
    idx = get("index")
    if idx is not None:
        idx = int(idx)
        if idx < 0 or idx >= len(conns):
            raise ValueError("connector index %d is out of range: element %d has %d connectors (0 to %d)"
                             % (idx, iid(el.Id), len(conns), len(conns) - 1))
    return el, conns, idx


def open_ends(el, conns):
    found = [(i, c) for i, c in enumerate(conns) if is_open_end(c)]
    if not found:
        raise ValueError("element %d has no open end connector: pass index" % iid(el.Id))
    return found


def state(el, c, i):
    linked = []
    for r in safe(lambda: list(c.AllRefs), []):
        if safe(lambda: r.ConnectorType == ConnectorType.Logical, True):
            continue
        o = safe(lambda: r.Owner)
        if o is not None and iid(o.Id) != iid(el.Id):
            linked.append(iid(o.Id))
    return {"element_id": iid(el.Id), "index": i, "domain": domain_of(c), "origin_mm": safe(lambda: pt_mm(c.Origin)),
            "is_connected": safe(lambda: bool(c.IsConnected)), "connected_to": sorted(linked)}


el1, conns1, i1 = spec(arg("from_connector", required=True), "from_connector")
el2, conns2, i2 = spec(arg("to_connector", required=True), "to_connector")
if iid(el1.Id) == iid(el2.Id):
    raise ValueError("from_connector and to_connector are on the same element %d" % iid(el1.Id))
if i1 is None and i2 is None:
    pairs = [(a, b) for a in open_ends(el1, conns1) for b in open_ends(el2, conns2)]
    best = min(pairs, key=lambda p: p[0][1].Origin.DistanceTo(p[1][1].Origin))
    i1, i2 = best[0][0], best[1][0]
elif i1 is None:
    o2 = conns2[i2].Origin
    i1 = min(open_ends(el1, conns1), key=lambda ic: ic[1].Origin.DistanceTo(o2))[0]
elif i2 is None:
    o1 = conns1[i1].Origin
    i2 = min(open_ends(el2, conns2), key=lambda ic: ic[1].Origin.DistanceTo(o1))[0]
c1, c2 = conns1[i1], conns2[i2]
if domain_of(c1) != domain_of(c2):
    raise ValueError("connectors of different domains (%s, %s) cannot be connected" % (domain_of(c1), domain_of(c2)))
if safe(lambda: c1.IsConnectedTo(c2), False):
    raise ValueError("connector %d of element %d is already connected to connector %d of element %d"
                     % (i1, iid(el1.Id), i2, iid(el2.Id)))
for el, c, i in ((el1, c1, i1), (el2, c2, i2)):
    if safe(lambda: c.ConnectorType) != ConnectorType.End:
        raise ValueError("connector %d of element %d is a %s connector, not an end" % (i, iid(el.Id), c.ConnectorType))
    if safe(lambda: c.IsConnected, False):
        raise ValueError("connector %d of element %d is already connected: disconnect it in Revit first" % (i, iid(el.Id)))
gap = c1.Origin.DistanceTo(c2.Origin) * MM
if gap > TOLERANCE_MM:
    raise ValueError("the connectors are %.1f mm apart: ConnectTo does not move elements; bring them together, or join"
                     " them with create_mep_fitting or create_mep_segment from_connector" % gap)
before = [state(el1, c1, i1), state(el2, c2, i2)]
with tx("connect_mep_elements"):
    try:
        c1.ConnectTo(c2)
    except Exception as e:
        raise ValueError("Revit refused the connection: %s" % e)
    doc.Regenerate()
    after = [state(el1, connectors_of(el1)[i1], i1), state(el2, connectors_of(el2)[i2], i2)]
result = {"connected": bool(after[0]["is_connected"] and after[1]["is_connected"]), "gap_mm": round(gap, 2),
          "before": before, "after": after, "modified": sorted([iid(el1.Id), iid(el2.Id)])}
