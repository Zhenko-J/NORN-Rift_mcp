# rift-tool: read
# The calculation sections of a duct or piping system (MEPSystem.GetSectionByIndex, MEPSection; M8): flow (L/s),
# velocity (m/s), friction (Pa/m), pressure loss (Pa), length (mm) and elements, and the critical path, paged by
# section number. Empty when the system's calculation level computes nothing. inputs: system, include_elements, limit,
# offset
from Autodesk.Revit.DB.Mechanical import MechanicalSystem
from Autodesk.Revit.DB.Plumbing import PipingSystem


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def si(v, unit, digits=2):
    if v is None:
        return None
    return safe(lambda: round(UnitUtils.ConvertFromInternalUnits(v, unit), digits))


systems = list(collect(MechanicalSystem)) + list(collect(PipingSystem))
system = find_one(systems, arg("system", required=True), "duct or piping system")
include_elements = bool(arg("include_elements", False))
cap = max(1, min(int(arg("limit", 500) or 500), 5000))
rows = []
count = safe(lambda: int(system.SectionsCount), 0) or 0
for i in range(count):
    s = safe(lambda: system.GetSectionByIndex(i))
    if s is None:
        continue
    d = {"id": safe(lambda: int(s.Number)), "number": safe(lambda: int(s.Number)),
         "flow_l_s": si(safe(lambda: s.Flow), UnitTypeId.LitersPerSecond),
         "velocity_m_s": si(safe(lambda: s.Velocity), UnitTypeId.MetersPerSecond),
         "friction_pa_m": si(safe(lambda: s.Friction), UnitTypeId.PascalsPerMeter),
         "pressure_loss_pa": si(safe(lambda: s.TotalPressureLoss), UnitTypeId.Pascals),
         "length_mm": safe(lambda: round(s.TotalCurveLength * MM, 1)),
         "reynolds": safe(lambda: round(s.ReynoldsNumber, 0))}
    ids = sorted(iid(e) for e in (safe(lambda: list(s.GetElementIds()), []) or []))
    d["element_count"] = len(ids)
    if include_elements:
        d["element_ids"] = ids[:cap]
    rows.append(d)
critical = safe(lambda: sorted(int(n) for n in system.GetCriticalPathSectionNumbers()), []) or []
result = dict(page(rows, order="number", name="sections"),
              system={"id": iid(system.Id), "name": name_of(system), "class": system.GetType().Name},
              critical_path=critical,
              critical_path_loss_pa=si(safe(lambda: system.PressureLossOfCriticalPath), UnitTypeId.Pascals))
