# rift-tool: read
# MEP spaces and HVAC zones with their heating and cooling loads, airflows, occupancy, area and volume in SI units
# (W, L/s, m2, m3), paged by level then number (M8). inputs: level, zone, include_zones=true, limit, offset
from Autodesk.Revit.DB.Mechanical import Space, Zone


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def si(v, unit, digits=1):
    if v is None:
        return None
    return safe(lambda: round(UnitUtils.ConvertFromInternalUnits(v, unit), digits))


def level_name(el):
    lv = safe(lambda: doc.GetElement(el.LevelId))
    return name_of(lv) if lv is not None else None


lvl = level(arg("level")) if arg("level") else None
zone = find_one(collect(Zone), arg("zone"), "zone") if arg("zone") else None
include_zones = bool(arg("include_zones", True))
in_zone = set(iid(s.Id) for s in (safe(lambda: list(zone.Spaces), []) or [])) if zone is not None else None
rows = []
for s in collect(SpatialElement):
    if not isinstance(s, Space):
        continue
    if lvl is not None and safe(lambda: iid(s.LevelId)) != iid(lvl.Id):
        continue
    if in_zone is not None and iid(s.Id) not in in_zone:
        continue
    z = safe(lambda: s.Zone)
    rows.append({"kind": "space", "id": iid(s.Id), "number": safe(lambda: s.Number), "name": name_of(s),
                 "level": level_name(s), "zone": name_of(z) if z is not None else None,
                 "area_m2": si(safe(lambda: s.Area), UnitTypeId.SquareMeters, 2),
                 "volume_m3": si(safe(lambda: s.Volume), UnitTypeId.CubicMeters, 2),
                 "unbounded_height_mm": safe(lambda: round(s.UnboundedHeight * MM, 1)),
                 "calculated_heating_w": si(safe(lambda: s.CalculatedHeatingLoad), UnitTypeId.Watts),
                 "calculated_cooling_w": si(safe(lambda: s.CalculatedCoolingLoad), UnitTypeId.Watts),
                 "design_heating_w": si(safe(lambda: s.DesignHeatingLoad), UnitTypeId.Watts),
                 "design_cooling_w": si(safe(lambda: s.DesignCoolingLoad), UnitTypeId.Watts),
                 "calculated_supply_l_s": si(safe(lambda: s.CalculatedSupplyAirflow), UnitTypeId.LitersPerSecond),
                 "design_supply_l_s": si(safe(lambda: s.DesignSupplyAirflow), UnitTypeId.LitersPerSecond),
                 "actual_supply_l_s": si(safe(lambda: s.ActualSupplyAirflow), UnitTypeId.LitersPerSecond),
                 "design_return_l_s": si(safe(lambda: s.DesignReturnAirflow), UnitTypeId.LitersPerSecond),
                 "design_exhaust_l_s": si(safe(lambda: s.DesignExhaustAirflow), UnitTypeId.LitersPerSecond),
                 "people": safe(lambda: round(s.NumberofPeople, 2)), "occupiable": safe(lambda: bool(s.Occupiable)),
                 "condition": safe(lambda: str(s.ConditionType))})
if include_zones:
    for z in collect(Zone):
        if zone is not None and iid(z.Id) != iid(zone.Id):
            continue
        if lvl is not None and safe(lambda: iid(z.LevelId)) != iid(lvl.Id):
            continue
        rows.append({"kind": "zone", "id": iid(z.Id), "number": None, "name": name_of(z), "level": level_name(z),
                     "space_count": len(safe(lambda: list(z.Spaces), []) or []),
                     "area_m2": si(safe(lambda: z.Area), UnitTypeId.SquareMeters, 2),
                     "volume_m3": si(safe(lambda: z.Volume), UnitTypeId.CubicMeters, 2),
                     "calculated_heating_w": si(safe(lambda: z.CalculatedHeatingLoad), UnitTypeId.Watts),
                     "calculated_cooling_w": si(safe(lambda: z.CalculatedCoolingLoad), UnitTypeId.Watts),
                     "calculated_supply_l_s": si(safe(lambda: z.CalculatedSupplyAirflow), UnitTypeId.LitersPerSecond),
                     "heating_set_point_c": si(safe(lambda: z.HeatingSetPoint), UnitTypeId.Celsius),
                     "cooling_set_point_c": si(safe(lambda: z.CoolingSetPoint), UnitTypeId.Celsius),
                     "service_type": safe(lambda: str(z.ServiceType))})
result = page(rows, key=lambda r: (r["kind"], str(r["level"]), str(r["number"] or r["name"]), r["id"]),
              order="kind, level, number", name="items")
