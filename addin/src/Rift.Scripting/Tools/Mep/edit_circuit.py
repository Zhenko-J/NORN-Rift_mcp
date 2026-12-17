# rift-tool: write
# Change an electrical circuit (M8): add or remove elements (AddToCircuit, RemoveFromCircuit), select or disconnect its
# panel, set its load name, rating and wire type, or draw its wires in a plan view (NewWires). Removing every element
# would delete the circuit: refused (delete_elements deletes a circuit). inputs: circuit, operation, element_ids, panel,
# load_name, rating_a, wire_type, view, wiring=arc
from Autodesk.Revit.DB.Electrical import ElectricalSystem, WireType, WiringType

OPERATIONS = ("add", "remove", "select_panel", "disconnect_panel", "set", "wires")


def conv(v, unit, digits=1):
    if v is None:
        return None
    return safe(lambda: round(UnitUtils.ConvertFromInternalUnits(v, unit), digits))


def state(es):
    base = safe(lambda: es.BaseEquipment)
    wt = safe(lambda: es.WireType)
    return {"id": iid(es.Id), "circuit_number": safe(lambda: es.CircuitNumber), "load_name": safe(lambda: es.LoadName),
            "panel": {"id": iid(base.Id), "name": name_of(base)} if base is not None else None,
            "rating_a": conv(safe(lambda: es.Rating), UnitTypeId.Amperes),
            "wire_type": name_of(wt) if wt is not None else None,
            "element_ids": sorted(iid(e.Id) for e in (safe(lambda: list(es.Elements), []) or []))}


def find_circuit(ref):
    circuits = list(collect(ElectricalSystem))
    if is_id(ref):
        for c in circuits:
            if iid(c.Id) == int(ref):
                return c
    text = str(ref)
    found = [c for c in circuits if safe(lambda: c.CircuitNumber) == text or name_of(c) == text]
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        raise refusal("ambiguous", "circuit '%s' is ambiguous (%d circuits): pass its id" % (text, len(found)),
                      candidates=candidate_rows(found))
    raise refusal("not_found", "circuit '%s' not found" % text)


es = find_circuit(arg("circuit", required=True))
operation = arg("operation", required=True)
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s" % ", ".join(OPERATIONS))
members = set(iid(e.Id) for e in (safe(lambda: list(es.Elements), []) or []))
elements = []
if operation in ("add", "remove"):
    for ref in arg("element_ids", required=True):
        el = element(ref, "electrical element")
        if all(iid(e.Id) != iid(el.Id) for e in elements):
            elements.append(el)
    if operation == "add":
        already = [iid(e.Id) for e in elements if iid(e.Id) in members]
        if already:
            raise ValueError("elements %s are already in circuit %s" % (already, es.CircuitNumber))
    else:
        missing = [iid(e.Id) for e in elements if iid(e.Id) not in members]
        if missing:
            raise ValueError("elements %s are not in circuit %s" % (missing, es.CircuitNumber))
        if len(elements) >= len(members):
            raise ValueError("removing every element would delete circuit %s: delete it with delete_elements"
                             % es.CircuitNumber)
panel = None
if operation == "select_panel":
    panels = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_ElectricalEquipment).WhereElementIsNotElementType()
    panel = find_one(panels, arg("panel", required=True), "electrical panel")
if operation == "disconnect_panel" and safe(lambda: es.BaseEquipment) is None:
    raise ValueError("circuit %s has no panel to disconnect" % es.CircuitNumber)
load_name = rating = wire_type = None
if operation == "set":
    if arg("load_name") is not None:
        load_name = clean_text(arg("load_name"), 255)
    if arg("rating_a") is not None:
        rating = float(arg("rating_a"))
        if rating <= 0:
            raise ValueError("rating_a must be more than 0")
    if arg("wire_type"):
        wire_type = find_one(collect(WireType), arg("wire_type"), "wire type")
    if load_name is None and rating is None and wire_type is None:
        raise ValueError("set needs load_name, rating_a or wire_type")
plan = None
wiring = None
if operation == "wires":
    plan = require_document_view(arg("view"))
    if not isinstance(plan, ViewPlan):
        raise ValueError("wires are drawn in a plan view; '%s' is a %s" % (plan.Name, plan.ViewType))
    wiring = {"arc": WiringType.Arc, "chamfer": WiringType.Chamfer}.get(str(arg("wiring", "arc") or "arc"))
    if wiring is None:
        raise ValueError("wiring must be arc or chamfer")

before = state(es)
created = []
added = True
with tx("edit_circuit"):
    try:
        if operation in ("add", "remove"):
            es_set = ElementSet()
            for el in elements:
                es_set.Insert(el)
            if operation == "add":
                added = es.AddToCircuit(es_set)
            else:
                es.RemoveFromCircuit(es_set)
        elif operation == "select_panel":
            es.SelectPanel(panel)
        elif operation == "disconnect_panel":
            es.DisconnectPanel()
        elif operation == "set":
            if load_name is not None:
                es.LoadName = load_name
            if rating is not None:
                es.Rating = UnitUtils.ConvertToInternalUnits(rating, UnitTypeId.Amperes)
            if wire_type is not None:
                # ElectricalSystem.WireType is gone from Revit 2027's API: there the change is refused by Revit
                es.WireType = wire_type
        else:
            # to check in Revit: NewWires draws one run per circuit in the plan view and returns its WireSet
            wires = es.NewWires(plan, wiring)
            created = [iid(w.Id) for w in (wires or [])]
    except Exception as e:
        raise ValueError("Revit refused %s on circuit %s: %s" % (operation, es.CircuitNumber, getattr(e, "Message", e)))
    if operation == "wires" and not created:
        # M8 acceptance: NewWires drew nothing and the tool answered ok with 0 wires. Now a clear refusal with the cause
        # Revit does not give: the members (and panel) visible in the view are counted.
        shown = set(iid(i) for i in FilteredElementCollector(doc, plan.Id).WhereElementIsNotElementType().ToElementIds())
        seen = sorted(m for m in members if m in shown)
        base_el = safe(lambda: es.BaseEquipment)
        raise ValueError("Revit drew no wire for circuit %s in view '%s': %d of its %d elements are visible there%s."
                         " Wires are drawn only between elements shown in that plan view (on its level, in its view"
                         " range): pick the plan where the circuit's elements are, or draw the wires in Revit"
                         % (es.CircuitNumber, plan.Name, len(seen), len(members),
                            "" if base_el is None else (", panel %s" % ("visible" if iid(base_el.Id) in shown else "not visible"))))
    if not added:
        raise ValueError("Revit refused to add the elements to circuit %s (voltage, poles or system type do not match)"
                         % es.CircuitNumber)
    doc.Regenerate()
    after = state(es)
result = {"operation": operation, "before": before, "after": after, "wires": listed(created)}
