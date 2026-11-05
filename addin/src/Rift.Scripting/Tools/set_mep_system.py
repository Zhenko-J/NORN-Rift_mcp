# rift-tool: write
# The MEP systems of elements; with system, add them to an existing duct or piping system (MEPSystem.Add) or circuit
# (ElectricalSystem.AddToCircuit); with system_type, give a system type to segments that have none (rvt-mcp's
# set_system_classification). inputs: element_ids, system, system_type; without either it only reports membership
from Autodesk.Revit.DB.Mechanical import MechanicalSystem, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import PipingSystem, PipingSystemType
from Autodesk.Revit.DB.Electrical import ElectricalSystem

DOMAINS = {"DomainHvac": "mechanical", "DomainPiping": "piping", "DomainElectrical": "electrical",
           "DomainCableTrayConduit": "cable_tray_conduit", "DomainUndefined": "undefined"}
SYSTEM_DOMAIN = {"MechanicalSystem": "mechanical", "PipingSystem": "piping", "ElectricalSystem": "electrical"}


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


def physical(el):
    return [c for c in connectors_of(el) if safe(lambda: c.ConnectorType) != ConnectorType.Logical]


def membership(el):
    systems = {}
    for c in physical(el):
        s = safe(lambda: c.MEPSystem)
        if s is not None and iid(s.Id) not in systems:
            t = safe(lambda: doc.GetElement(s.GetTypeId()))
            systems[iid(s.Id)] = {"id": iid(s.Id), "name": name_of(s), "domain": domain_of(c),
                                  "type": name_of(t) if t is not None else None}
    d = {"id": iid(el.Id), "name": name_of(el), "category": cat_name(el),
         "systems": [systems[k] for k in sorted(systems)]}
    for bip, key in (("RBS_DUCT_SYSTEM_TYPE_PARAM", "duct_system_type"), ("RBS_PIPING_SYSTEM_TYPE_PARAM", "piping_system_type")):
        tid = safe(lambda: el.get_Parameter(getattr(BuiltInParameter, bip)).AsElementId())
        if tid is not None and iid(tid) > 0:
            d[key] = name_of(doc.GetElement(tid))
    return d


ids = arg("element_ids", required=True)
elements = []
for ref in ids:
    el = element(ref, "MEP element")
    if all(iid(e.Id) != iid(el.Id) for e in elements):
        elements.append(el)
sys_ref, type_ref = arg("system"), arg("system_type")

target = None
target_dom = None
to_add = []
skipped = []
if sys_ref is not None and sys_ref != "":
    candidates = list(collect(MechanicalSystem)) + list(collect(PipingSystem)) + list(collect(ElectricalSystem))
    target = find_one(candidates, sys_ref, "MEP system")
    target_dom = SYSTEM_DOMAIN.get(target.GetType().Name)
    for el in elements:
        conns = [c for c in physical(el) if domain_of(c) == target_dom]
        if not conns:
            raise ValueError("element %d (%s) has no %s connector: it cannot join system '%s'"
                             % (iid(el.Id), cat_name(el), target_dom, name_of(target)))
        in_target = [c for c in conns if safe(lambda: iid(c.MEPSystem.Id)) == iid(target.Id)]
        free = [c for c in conns if safe(lambda: c.MEPSystem) is None]
        if in_target:
            skipped.append({"id": iid(el.Id), "reason": "already in system '%s'" % name_of(target)})
        elif not free:
            other = safe(lambda: conns[0].MEPSystem)
            raise ValueError("element %d is already in system '%s': remove it from that system in Revit first (a"
                             " connected network moves as a whole)" % (iid(el.Id), name_of(other)))
        else:
            to_add.append((el, free))

new_type = None
set_type = []
if type_ref is not None and type_ref != "":
    new_type = find_one(list(collect(MechanicalSystemType)) + list(collect(PipingSystemType)), type_ref, "system type")
    bip = BuiltInParameter.RBS_DUCT_SYSTEM_TYPE_PARAM if isinstance(new_type, MechanicalSystemType) \
        else BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM
    for el in elements:
        p = el.get_Parameter(bip)
        if p is None or p.IsReadOnly:
            skipped.append({"id": iid(el.Id), "reason": "no editable %s on this element (fittings and equipment follow"
                            " their segments)" % bip})
            continue
        cur = p.AsElementId()
        if cur is not None and iid(cur) > 0:
            skipped.append({"id": iid(el.Id), "reason": "already of system type '%s' (changing it would move its whole"
                            " connected network)" % name_of(doc.GetElement(cur))})
            continue
        set_type.append((el, p))

before = [membership(el) for el in elements]
after = before
if target is not None or new_type is not None:
    with tx("set_mep_system"):
        for el, p in set_type:
            if not p.Set(new_type.Id):
                raise ValueError("Revit refused system type '%s' on element %d" % (name_of(new_type), iid(el.Id)))
        if to_add:
            if target_dom == "electrical":
                # to check in Revit: ElectricalSystem.AddToCircuit(ElementSet) returns False when an element does not fit
                es = ElementSet()
                for el, free in to_add:
                    es.Insert(el)
                if not target.AddToCircuit(es):
                    raise ValueError("Revit refused to add the elements to circuit '%s' (voltage, poles or distribution"
                                     " system do not match)" % name_of(target))
            else:
                cs = ConnectorSet()
                for el, free in to_add:
                    for c in free:
                        cs.Insert(c)
                try:
                    target.Add(cs)
                except Exception as e:
                    raise ValueError("Revit refused to add the elements to system '%s': %s" % (name_of(target), e))
        doc.Regenerate()
        after = [membership(el) for el in elements]
result = {"system": {"id": iid(target.Id), "name": name_of(target), "domain": target_dom} if target is not None else None,
          "system_type": {"id": iid(new_type.Id), "name": name_of(new_type)} if new_type is not None else None,
          "added": listed(sorted(iid(el.Id) for el, free in to_add)),
          "system_type_set": listed(sorted(iid(el.Id) for el, p in set_type)),
          "skipped": skipped, "before": before, "after": after,
          "changed": target is not None or new_type is not None}
