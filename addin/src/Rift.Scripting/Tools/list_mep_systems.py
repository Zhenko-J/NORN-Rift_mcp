# rift-tool: read
# MEP systems by domain, or the detail of one system: members (paged), terminals, base equipment, open connectors,
# counts by category (rvt-mcp's list_mep_systems, get_system_inventory, detect_system_elements, analyze_mep_network).
# inputs: domain=all, system, include_members=false (summary list only: member ids per system), limit, offset
from Autodesk.Revit.DB.Mechanical import MechanicalSystem
from Autodesk.Revit.DB.Plumbing import PipingSystem
from Autodesk.Revit.DB.Electrical import ElectricalSystem

CLASSES = [("mechanical", MechanicalSystem), ("piping", PipingSystem), ("electrical", ElectricalSystem)]
DOMAINS = {"DomainHvac": "mechanical", "DomainPiping": "piping", "DomainElectrical": "electrical",
           "DomainCableTrayConduit": "cable_tray_conduit", "DomainUndefined": "undefined"}
TERMINALS = ["OST_DuctTerminal", "OST_PlumbingFixtures", "OST_Sprinklers", "OST_LightingFixtures",
             "OST_ElectricalFixtures", "OST_LightingDevices", "OST_FireAlarmDevices", "OST_DataDevices",
             "OST_CommunicationDevices", "OST_NurseCallDevices", "OST_SecurityDevices", "OST_TelephoneDevices"]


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


def members_of(s):
    """Member elements of a system (ElectricalSystem.Elements for circuits; MEPSystem.Elements otherwise)."""
    es = safe(lambda: s.Elements)
    return [e for e in es] if es is not None else []


def ref(el):
    return {"id": iid(el.Id), "name": name_of(el), "category": cat_name(el)} if el is not None else None


def row_of(s, dom, with_members):
    t = safe(lambda: doc.GetElement(s.GetTypeId()))
    members = members_of(s)
    d = {"id": iid(s.Id), "name": name_of(s), "domain": dom, "system_type": safe(lambda: str(s.SystemType)),
         "type": name_of(t) if t is not None else None,
         "classification": safe(lambda: str(t.SystemClassification)) if t is not None else None,
         "base_equipment": ref(safe(lambda: s.BaseEquipment)), "member_count": len(members),
         "is_empty": safe(lambda: bool(s.IsEmpty))}
    if dom == "electrical":
        d["circuit_number"] = safe(lambda: s.CircuitNumber)
        d["load_name"] = safe(lambda: s.LoadName)
    if with_members:
        d["members"] = listed(sorted(iid(e.Id) for e in members))
    return d


dom_arg = arg("domain", "all") or "all"
if dom_arg not in ("all", "mechanical", "piping", "electrical"):
    raise ValueError("domain must be all, mechanical, piping or electrical, not '%s'" % dom_arg)
systems = []
for dom, cls in CLASSES:
    if dom_arg in ("all", dom):
        systems.extend((dom, s) for s in collect(cls))
include = bool(arg("include_members", False))
sys_ref = arg("system")

if sys_ref is None or sys_ref == "":
    rows = []
    for n, (dom, s) in enumerate(systems):
        if n % 200 == 0 and len(systems) > 500:
            report_progress(int(100.0 * n / len(systems)), "systems: %d of %d" % (n, len(systems)))
        rows.append(row_of(s, dom, include))
    result = page(rows, name="systems")
else:
    s = find_one([x[1] for x in systems], sys_ref, "MEP system")
    dom = [x[0] for x in systems if iid(x[1].Id) == iid(s.Id)][0]
    detail = row_of(s, dom, False)
    members = members_of(s)
    terminal_cats = set()
    for name in TERMINALS:
        c = safe(lambda: Category.GetCategory(doc, getattr(BuiltInCategory, name)))
        if c is not None:
            terminal_cats.add(iid(c.Id))
    by_cat = {}
    terminals = []
    open_conns = []
    rows = []
    for n, el in enumerate(members):
        if n % 500 == 0 and len(members) > 500:
            report_progress(int(100.0 * n / len(members)), "members: %d of %d" % (n, len(members)))
        cn = cat_name(el) or "(none)"
        by_cat[cn] = by_cat.get(cn, 0) + 1
        if el.Category is not None and iid(el.Category.Id) in terminal_cats:
            terminals.append(iid(el.Id))
        for i, c in enumerate(connectors_of(el)):
            if safe(lambda: c.ConnectorType) == ConnectorType.End and not safe(lambda: c.IsConnected, True):
                d = safe(lambda: str(c.Domain))
                open_conns.append({"element_id": iid(el.Id), "index": i, "domain": DOMAINS.get(d, d),
                                   "origin_mm": safe(lambda: pt_mm(c.Origin))})
        rows.append(summary(el))
    open_conns.sort(key=lambda x: (x["element_id"], x["index"]))
    n_list = int(arg("limit_listed", 200) or 200)
    detail["by_category"] = [{"category": k, "count": by_cat[k]} for k in sorted(by_cat)]
    detail["terminals"] = listed(sorted(terminals))
    detail["open_connectors"] = {"count": len(open_conns), "connectors": open_conns[:n_list],
                                 "truncated": len(open_conns) > n_list}
    # Members are always paged here (limit/offset); include_members only adds member ids to the summary list.
    result = dict(page(rows, name="members"), system=detail)
