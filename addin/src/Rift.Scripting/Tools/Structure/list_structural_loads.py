# rift-tool: read
# Point, line and area loads with their force and moment components in kN units, load case and host (rvt-mcp's
# get_structural_loads). inputs: host (physical or analytical element id), kind=all|point|line|area, load_case,
# limit, offset
from Autodesk.Revit.DB.Structure import PointLoad, LineLoad, AreaLoad, LoadCase

kind = str(arg("kind", "all") or "all")
if kind not in ("all", "point", "line", "area"):
    raise ValueError("kind must be all, point, line or area, not '%s'" % kind)
host_ids = None
if arg("host") is not None:
    h = element(arg("host"), "host")
    host_ids = set([iid(h.Id)])
    try:
        from Autodesk.Revit.DB.Structure import AnalyticalToPhysicalAssociationManager
        mgr = AnalyticalToPhysicalAssociationManager.GetAnalyticalToPhysicalAssociationManager(doc)
        other = mgr.GetAssociatedElementId(h.Id)
        if other is not None and iid(other) > 0:
            host_ids.add(iid(other))
    except Exception:
        pass
case = None
if arg("load_case"):
    case = find_one(collect(LoadCase), arg("load_case"), "load case")


def unit(name):
    u = getattr(UnitTypeId, name, None)
    if u is None:
        raise ValueError("unit %s is not available in this Revit version" % name)
    return u


UNITS = {"point": ("Kilonewtons", "KilonewtonMeters", "kN", "kN.m"),
         "line": ("KilonewtonsPerMeter", "KilonewtonMetersPerMeter", "kN/m", "kN.m/m"),
         "area": ("KilonewtonsPerSquareMeter", None, "kN/m2", None)}


def vec(xyz, unit_name):
    if xyz is None or unit_name is None:
        return None
    u = unit(unit_name)
    return [round(UnitUtils.ConvertFromInternalUnits(c, u), 4) for c in (xyz.X, xyz.Y, xyz.Z)]


def base_row(load, k):
    d = {"id": iid(load.Id), "name": name_of(load), "kind": k}
    f_unit, m_unit, f_label, m_label = UNITS[k]
    d["force_unit"] = f_label
    if m_label:
        d["moment_unit"] = m_label
    try:
        d["load_case"] = {"id": iid(load.LoadCaseId), "name": load.LoadCaseName}
    except Exception:
        d["load_case"] = None
    try:
        d["nature"] = load.NatureName
    except Exception:
        pass
    try:
        d["is_reaction"] = bool(load.IsReaction)
    except Exception:
        pass
    try:
        d["hosted"] = bool(load.IsHosted)
        d["host_id"] = iid(load.HostElementId) if load.IsHosted else None
    except Exception:
        pass
    try:
        d["orient_to"] = str(load.OrientTo)
    except Exception:
        pass
    return d


wanted = [("point", PointLoad), ("line", LineLoad), ("area", AreaLoad)]
rows = []
for k, cls in wanted:
    if kind != "all" and kind != k:
        continue
    f_unit, m_unit = UNITS[k][0], UNITS[k][1]
    for load in collect(cls):
        if case is not None and iid(load.LoadCaseId) != iid(case.Id):
            continue
        if host_ids is not None:
            try:
                if iid(load.HostElementId) not in host_ids:
                    continue
            except Exception:
                continue
        d = base_row(load, k)
        try:
            if k == "point":
                d["point_mm"] = pt_mm(load.Point)
                d["force"] = vec(load.ForceVector, f_unit)
                d["moment"] = vec(load.MomentVector, m_unit)
            elif k == "line":
                d["start_mm"] = pt_mm(load.StartPoint)
                d["end_mm"] = pt_mm(load.EndPoint)
                d["force_start"] = vec(load.ForceVector1, f_unit)
                d["force_end"] = vec(load.ForceVector2, f_unit)
                d["moment_start"] = vec(load.MomentVector1, m_unit)
                d["moment_end"] = vec(load.MomentVector2, m_unit)
                d["uniform"] = bool(load.IsUniform)
                d["projected"] = bool(load.IsProjected)
            else:
                d["force_1"] = vec(load.ForceVector1, f_unit)
                d["force_2"] = vec(load.ForceVector2, f_unit)
                d["force_3"] = vec(load.ForceVector3, f_unit)
                d["area_m2"] = round(load.Area * 0.09290304, 3)
                d["projected"] = bool(load.IsProjected)
        except Exception as e:
            d["error"] = str(getattr(e, "Message", e))
        rows.append(d)
result = page(rows, order="id", name="loads")
