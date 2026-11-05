# rift-tool: read
# The MEP connectors of elements: domain, shape, size, position, direction, state, flow and what each one is connected to
# (rvt-mcp's get_mep_element_connectors). inputs: element_ids
DOMAINS = {"DomainHvac": "mechanical", "DomainPiping": "piping", "DomainElectrical": "electrical",
           "DomainCableTrayConduit": "cable_tray_conduit", "DomainUndefined": "undefined"}


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def connectors_of(el):
    """Connectors of an MEP curve (ConnectorManager) or of a family instance (MEPModel.ConnectorManager), in their order."""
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


def vec(v):
    return [round(v.X, 4), round(v.Y, 4), round(v.Z, 4)] if v is not None else None


def index_of(c):
    owner = safe(lambda: c.Owner)
    if owner is None:
        return None
    for i, x in enumerate(connectors_of(owner)):
        if safe(lambda: x.Id) == safe(lambda: c.Id):
            return i
    return None


def conn_info(c, idx, owner_id):
    d = {"index": idx, "connector_id": safe(lambda: c.Id), "type": safe(lambda: str(c.ConnectorType)),
         "domain": domain_of(c), "shape": safe(lambda: str(c.Shape)), "origin_mm": safe(lambda: pt_mm(c.Origin)),
         "direction": safe(lambda: vec(c.CoordinateSystem.BasisZ)), "is_connected": safe(lambda: bool(c.IsConnected))}
    if d["shape"] == "Round":
        d["diameter_mm"] = safe(lambda: round(2 * c.Radius * MM, 1))
    elif d["shape"] in ("Rectangular", "Oval"):
        d["width_mm"] = safe(lambda: round(c.Width * MM, 1))
        d["height_mm"] = safe(lambda: round(c.Height * MM, 1))
    flow = safe(lambda: c.Flow)
    if flow is not None and d["domain"] in ("mechanical", "piping"):
        d["flow_l_s"] = safe(lambda: round(UnitUtils.ConvertFromInternalUnits(flow, UnitTypeId.LitersPerSecond), 3))
    d["flow_direction"] = safe(lambda: str(c.Direction))
    s = safe(lambda: c.MEPSystem)
    d["system"] = {"id": iid(s.Id), "name": name_of(s)} if s is not None else None
    linked = []
    refs = safe(lambda: list(c.AllRefs), [])
    for r in refs:
        if safe(lambda: r.ConnectorType == ConnectorType.Logical, True):
            continue
        o = safe(lambda: r.Owner)
        if o is None or iid(o.Id) == owner_id:
            continue
        linked.append({"element_id": iid(o.Id), "name": name_of(o), "category": cat_name(o), "index": index_of(r),
                       "connector_id": safe(lambda: r.Id)})
    d["connected_to"] = sorted(linked, key=lambda x: (x["element_id"], x["index"] if x["index"] is not None else -1))
    return d


ids = arg("element_ids", required=True)
out = []
for n, ref in enumerate(ids):
    el = element(ref, "MEP element")
    row = summary(el)
    conns = connectors_of(el)
    row["connectors"] = [conn_info(c, i, iid(el.Id)) for i, c in enumerate(conns)]
    row["open_connectors"] = len([x for x in row["connectors"] if x["type"] == "End" and x["is_connected"] is False])
    if not conns:
        row["note"] = "no MEP connector (not an MEP element, or a family without connectors)"
    out.append(row)
    if len(ids) > 50 and n % 50 == 0:
        report_progress(int(100.0 * n / len(ids)), "connectors of %d elements" % len(ids))
result = {"elements": out, "count": len(out)}
