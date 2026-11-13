# rift-tool: write
# Create an electrical circuit from fixtures, devices or equipment (ElectricalSystem.Create), optionally assigned to a
# panel (SelectPanel), with its load name and rating (M8). inputs: element_ids, kind=power, panel, load_name, rating_a
from Autodesk.Revit.DB.Electrical import ElectricalSystem, ElectricalSystemType

KINDS = {"power": "PowerCircuit", "data": "Data", "telephone": "Telephone", "security": "Security",
         "fire_alarm": "FireAlarm", "nurse_call": "NurseCall", "controls": "Controls", "communication": "Communication"}


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def conv(v, unit, digits=1):
    if v is None:
        return None
    return safe(lambda: round(UnitUtils.ConvertFromInternalUnits(v, unit), digits))


def state(es):
    base = safe(lambda: es.BaseEquipment)
    return {"id": iid(es.Id), "circuit_number": safe(lambda: es.CircuitNumber), "load_name": safe(lambda: es.LoadName),
            "panel": {"id": iid(base.Id), "name": name_of(base)} if base is not None else None,
            "system_type": safe(lambda: str(es.SystemType)), "rating_a": conv(safe(lambda: es.Rating), UnitTypeId.Amperes),
            "voltage_v": conv(safe(lambda: es.Voltage), UnitTypeId.Volts), "poles": safe(lambda: int(es.PolesNumber)),
            "element_ids": sorted(iid(e.Id) for e in (safe(lambda: list(es.Elements), []) or []))}


kind = str(arg("kind", "power") or "power")
if kind not in KINDS:
    raise ValueError("kind must be one of %s (lighting fixtures go on a power circuit)" % ", ".join(sorted(KINDS)))
refs = arg("element_ids", required=True)
elements = []
for ref in refs:
    el = element(ref, "electrical element")
    if all(iid(e.Id) != iid(el.Id) for e in elements):
        elements.append(el)
if len(elements) > 500:
    raise ValueError("%d elements: a circuit created here holds 500 at most" % len(elements))
for el in elements:
    mm = safe(lambda: el.MEPModel)
    cm = safe(lambda: mm.ConnectorManager) if mm is not None else None
    elec = [c for c in (safe(lambda: list(cm.Connectors), []) or []) if safe(lambda: str(c.Domain)) == "DomainElectrical"]
    if not elec:
        raise ValueError("element %d (%s) has no electrical connector" % (iid(el.Id), cat_name(el)))
panel = None
if arg("panel"):
    panels = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_ElectricalEquipment).WhereElementIsNotElementType()
    panel = find_one(panels, arg("panel"), "electrical panel")
load_name = clean_text(arg("load_name"), 255) if arg("load_name") else None
rating = arg("rating_a")
if rating is not None and float(rating) <= 0:
    raise ValueError("rating_a must be more than 0")
ids = id_list([iid(e.Id) for e in elements])
system_type = getattr(ElectricalSystemType, KINDS[kind])
warnings = []
with tx("create_circuit"):
    try:
        es = ElectricalSystem.Create(doc, ids, system_type)
    except Exception as e:
        raise ValueError("Revit could not create the %s circuit: %s (the elements must share a connector of that system "
                         "type, voltage and number of poles)" % (kind, getattr(e, "Message", e)))
    if es is None:
        raise ValueError("Revit created no circuit: check that the elements have %s connectors" % kind)
    if panel is not None:
        try:
            es.SelectPanel(panel)
        except Exception as e:
            raise ValueError("Revit refused panel '%s' for the circuit: %s (distribution system, voltage or free "
                             "slots)" % (name_of(panel), getattr(e, "Message", e)))
    if load_name is not None:
        es.LoadName = load_name
    if rating is not None:
        es.Rating = UnitUtils.ConvertToInternalUnits(float(rating), UnitTypeId.Amperes)
    doc.Regenerate()
    after = state(es)
result = {"kind": kind, "circuit": after, "elements": listed([iid(e.Id) for e in elements]), "warnings": warnings}
