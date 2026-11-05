# rift-tool: read
# The circuits of an electrical panel (ElectricalSystem whose base equipment is the panel), paged, with the panel
# schedule views that show it (rvt-mcp's get_panel_schedule). inputs: panel, limit, offset
from Autodesk.Revit.DB.Electrical import ElectricalSystem, PanelScheduleView


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def conv(v, unit, digits=1):
    """An internal electrical value in SI (volts, VA, W, A); Revit stores them in feet-based internal units."""
    if v is None:
        return None
    return safe(lambda: round(UnitUtils.ConvertFromInternalUnits(v, unit), digits))


ref = arg("panel", required=True)
panels = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_ElectricalEquipment)
              .WhereElementIsNotElementType())
panel = find_one(panels, ref, "electrical panel")
pid = iid(panel.Id)

schedules = []
for psv in collect(PanelScheduleView):
    if safe(lambda: psv.IsTemplate, False):
        continue
    if safe(lambda: iid(psv.GetPanel()), None) == pid:
        schedules.append({"id": iid(psv.Id), "name": psv.Name})
schedules.sort(key=lambda x: x["id"])

rows = []
feeders = []
for es in collect(ElectricalSystem):
    base = safe(lambda: es.BaseEquipment)
    members = safe(lambda: [e for e in es.Elements], []) or []
    if base is None or iid(base.Id) != pid:
        if any(iid(e.Id) == pid for e in members):
            feeders.append({"id": iid(es.Id), "circuit_number": safe(lambda: es.CircuitNumber),
                            "from_panel": name_of(base) if base is not None else None})
        continue
    rows.append({"id": iid(es.Id), "circuit_number": safe(lambda: es.CircuitNumber),
                 "load_name": safe(lambda: es.LoadName), "system_type": safe(lambda: str(es.SystemType)),
                 "start_slot": safe(lambda: int(es.StartSlot)), "poles": safe(lambda: int(es.PolesNumber)),
                 "rating_a": conv(safe(lambda: es.Rating), UnitTypeId.Amperes),
                 "voltage_v": conv(safe(lambda: es.Voltage), UnitTypeId.Volts),
                 "apparent_load_va": conv(safe(lambda: es.ApparentLoad), UnitTypeId.VoltAmperes),
                 "true_load_w": conv(safe(lambda: es.TrueLoad), UnitTypeId.Watts),
                 "element_count": len(members), "element_ids": sorted(iid(e.Id) for e in members)[:50]})


def slot_key(r):
    return (r["start_slot"] if r["start_slot"] is not None else 1000000, r["id"])


result = dict(page(rows, key=slot_key, order="start_slot", name="circuits"),
              panel=dict(summary(panel), panel_name=safe(lambda: panel.Name)),
              schedule_views=schedules, fed_by=feeders)
