# rift-tool: write
# Create a duct or piping system of a system type (MechanicalSystem.Create, PipingSystem.Create) from terminals,
# fixtures and equipment, with an optional base equipment (BaseEquipmentConnector) and name (M8).
# inputs: kind, system_type, element_ids, base_equipment, name
from Autodesk.Revit.DB.Mechanical import MechanicalSystem, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import PipingSystem, PipingSystemType

KINDS = {"mechanical": (MechanicalSystem, MechanicalSystemType, "DomainHvac"),
         "piping": (PipingSystem, PipingSystemType, "DomainPiping")}


def connectors_of(el):
    mm = safe(lambda: el.MEPModel)
    cm = safe(lambda: mm.ConnectorManager) if mm is not None else safe(lambda: el.ConnectorManager)
    return [c for c in cm.Connectors] if cm is not None else []


def free_connectors(el, domain):
    return [c for c in connectors_of(el) if safe(lambda: str(c.Domain)) == domain
            and safe(lambda: c.ConnectorType) != ConnectorType.Logical and safe(lambda: c.MEPSystem) is None]


kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be mechanical or piping")
sys_cls, type_cls, domain = KINDS[kind]
sys_type = find_one(collect(type_cls), arg("system_type", required=True), "%s system type" % kind)
name = clean_text(arg("name"), 255) if arg("name") else None
if name is not None and any(name_of(s) == name for s in collect(sys_cls)):
    raise ValueError("a %s system named '%s' exists already" % (kind, name))
members = []
for ref in arg("element_ids", required=True):
    el = element(ref, "MEP element")
    if all(iid(e.Id) != iid(el.Id) for e, _ in members):
        free = free_connectors(el, domain)
        if not free:
            raise ValueError("element %d (%s) has no free %s connector (none, or already in a system)"
                             % (iid(el.Id), cat_name(el), kind))
        members.append((el, free))
if len(members) > 2000:
    raise ValueError("%d elements: 2000 at most per call" % len(members))
def classification_of(c):
    """The system classification a connector is made for (DuctSystemType or PipeSystemType), as text, or None."""
    return safe(lambda: str(c.DuctSystemType)) if kind == "mechanical" else safe(lambda: str(c.PipeSystemType))


def connector_again(owner_id, conn_id):
    """The connector conn_id of element owner_id, read again (a Connector object does not survive a regeneration)."""
    for c in connectors_of(doc.GetElement(to_id(owner_id))):
        if safe(lambda: c.Id) == conn_id:
            return c
    return None


base_ref = None
base = None
if arg("base_equipment") is not None:
    base = element(arg("base_equipment"), "base equipment")
    free = free_connectors(base, domain)
    if not free:
        raise ValueError("equipment %d has no free %s connector to feed the system" % (iid(base.Id), kind))
    # the connector made for the system's classification (Supply Air...) first, else the first free one
    wanted = safe(lambda: str(sys_type.SystemClassification))
    best = [c for c in free if wanted is not None and classification_of(c) == wanted] or free
    base_ref = (iid(base.Id), best[0].Id)
    members = [(e, f) for e, f in members if iid(e.Id) != iid(base.Id)]
cs = ConnectorSet()
for el, free in members:
    for c in free:
        cs.Insert(c)
with tx("create_mep_system"):
    try:
        system = sys_cls.Create(doc, sys_type.Id, name) if name is not None else sys_cls.Create(doc, sys_type.Id)
        if cs.Size > 0:
            system.Add(cs)
    except Exception as e:
        raise ValueError("Revit could not create the %s system: %s" % (kind, getattr(e, "Message", e)))
    doc.Regenerate()
    # M8 acceptance: the base equipment connector was read before the creation and set on the new system, where it
    # was no longer valid. It is now read again from the equipment after the creation and the regeneration.
    if base_ref is not None:
        system = doc.GetElement(system.Id)
        base_conn = connector_again(*base_ref)
        if base_conn is None:
            raise ValueError("the connector of equipment %d is no longer available after the system was created"
                             % base_ref[0])
        try:
            system.BaseEquipmentConnector = base_conn
        except Exception as e:
            raise ValueError("Revit refused equipment %d as the base equipment of the %s system (its connector is"
                             " made for %s, the system type for %s): %s"
                             % (base_ref[0], kind, classification_of(base_conn), safe(lambda: sys_type.SystemClassification),
                                getattr(e, "Message", e)))
        doc.Regenerate()
    be = safe(lambda: system.BaseEquipment)
    inside = sorted(iid(e.Id) for e in (safe(lambda: list(system.Elements), []) or []))
    sys_name = name_of(system)
result = {"id": iid(system.Id), "name": sys_name, "kind": kind,
          "system_type": {"id": iid(sys_type.Id), "name": name_of(sys_type)},
          "base_equipment": {"id": iid(be.Id), "name": name_of(be)} if be is not None else None,
          "elements": listed(inside)}
