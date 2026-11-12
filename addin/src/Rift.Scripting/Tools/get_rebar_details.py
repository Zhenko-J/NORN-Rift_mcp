# rift-tool: read
# Rebar of a host or by id (M8): the host's common cover, constrained handles and their current constraint (type,
# target element, distance in mm), couplers at each end, unobscured state in a view; paged by id.
# inputs: host, rebar_ids, view, limit, offset
from Autodesk.Revit.DB.Structure import Rebar, RebarHostData


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


if arg("host") is None and not arg("rebar_ids"):
    raise ValueError("pass host or rebar_ids")
v = view(arg("view")) if arg("view") else None
host_info = None
bars = []
if arg("host") is not None:
    host = element(arg("host"), "host")
    data = RebarHostData.GetRebarHostData(host)
    if data is None or not data.IsValidHost():
        raise ValueError("element %d (%s) is not a rebar host" % (iid(host.Id), cat_name(host)))
    ct = safe(lambda: data.GetCommonCoverType())
    host_info = {"id": iid(host.Id), "category": cat_name(host),
                 "common_cover": {"name": name_of(ct), "cover_mm": round(ct.CoverDistance * MM, 1)} if ct is not None else None,
                 "exposed_faces": len(safe(lambda: list(data.GetExposedFaces()), []) or []),
                 "area_reinforcement": len(safe(lambda: list(data.GetAreaReinforcementsInHost()), []) or []),
                 "path_reinforcement": len(safe(lambda: list(data.GetPathReinforcementsInHost()), []) or []),
                 "fabric_sheets": len(safe(lambda: list(data.GetFabricSheetsInHost()), []) or [])}
    bars = list(data.GetRebarsInHost())
for ref in arg("rebar_ids") or []:
    r = element(ref, "rebar")
    if not isinstance(r, Rebar):
        raise ValueError("element %d (%s) is not a rebar" % (iid(r.Id), cat_name(r)))
    bars.append(r)
rows = []
seen = set()
for r in bars:
    if iid(r.Id) in seen:
        continue
    seen.add(iid(r.Id))
    d = {"id": iid(r.Id), "host": safe(lambda: iid(r.GetHostId())), "quantity": safe(lambda: int(r.NumberOfBarPositions)),
         "layout": safe(lambda: str(r.LayoutRule))}
    couplers = {}
    for end in (0, 1):
        cid = safe(lambda: r.GetCouplerId(end))
        couplers["start" if end == 0 else "end"] = iid(cid) if cid is not None and iid(cid) > 0 else None
    d["couplers"] = couplers
    constraints = []
    mgr = safe(lambda: r.GetRebarConstraintsManager())
    for h in (safe(lambda: list(mgr.GetAllConstrainedHandles()), []) or []) if mgr is not None else []:
        c = safe(lambda: mgr.GetCurrentConstraintOnHandle(h))
        target = safe(lambda: c.GetTargetElement()) if c is not None else None
        constraints.append({"handle": safe(lambda: h.GetHandleName()) or safe(lambda: str(h.GetHandleType())),
                            "type": safe(lambda: str(c.GetConstraintType())) if c is not None else None,
                            "target": iid(target.Id) if target is not None else None,
                            "to_cover_mm": safe(lambda: round(c.GetDistanceToTargetCover() * MM, 1)) if c is not None else None})
    d["constraints"] = constraints
    if v is not None:
        d["unobscured"] = safe(lambda: bool(r.IsUnobscuredInView(v)))
    rows.append(d)
result = dict(page(rows, order="id", name="rebar"), host=host_info,
              view={"id": iid(v.Id), "name": v.Name} if v is not None else None)
