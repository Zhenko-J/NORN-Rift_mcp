# rift-tool: write
# Update the force, moment, load case or reaction flag of an existing point, line or area load, before and after
# (rvt-mcp's set_structural_load). Creating a load needs analytical references: run_modify. inputs: load,
# force_kn [fx, fy, fz] (kN, kN/m or kN/m2 by kind), moment_knm [mx, my, mz], load_case, is_reaction
from Autodesk.Revit.DB.Structure import PointLoad, LineLoad, AreaLoad, LoadCase

load = element(arg("load", required=True), "load")
if isinstance(load, PointLoad):
    kind = "point"
elif isinstance(load, LineLoad):
    kind = "line"
elif isinstance(load, AreaLoad):
    kind = "area"
else:
    raise ValueError("element %d is not a point, line or area load" % iid(load.Id))
force = arg("force_kn")
moment = arg("moment_knm")
case_ref = arg("load_case")
is_reaction = arg("is_reaction")
if force is None and moment is None and not case_ref and is_reaction is None:
    raise ValueError("nothing to change: pass force_kn, moment_knm, load_case or is_reaction")


def triple(values, what):
    if values is None:
        return None
    values = list(values)
    if len(values) != 3:
        raise ValueError("%s must be [x, y, z], not %r" % (what, values))
    return [float(x) for x in values]


force = triple(force, "force_kn")
moment = triple(moment, "moment_knm")
if moment is not None and kind == "area":
    raise ValueError("an area load has no moment: pass force_kn only")
case = find_one(collect(LoadCase), case_ref, "load case") if case_ref else None

UNITS = {"point": ("Kilonewtons", "KilonewtonMeters", "kN", "kN.m"),
         "line": ("KilonewtonsPerMeter", "KilonewtonMetersPerMeter", "kN/m", "kN.m/m"),
         "area": ("KilonewtonsPerSquareMeter", None, "kN/m2", None)}
f_name, m_name, f_label, m_label = UNITS[kind]


def unit(name):
    u = getattr(UnitTypeId, name, None)
    if u is None:
        raise ValueError("unit %s is not available in this Revit version" % name)
    return u


f_unit = unit(f_name)
m_unit = unit(m_name) if m_name else None


def to_xyz(values, u):
    return XYZ(*[UnitUtils.ConvertToInternalUnits(c, u) for c in values])


def from_xyz(xyz, u):
    if xyz is None or u is None:
        return None
    return [round(UnitUtils.ConvertFromInternalUnits(c, u), 4) for c in (xyz.X, xyz.Y, xyz.Z)]


try:
    uniform = bool(getattr(load, "IsUniform", True))
except Exception:
    uniform = True
FORCE_PROPS = {"point": ["ForceVector"], "line": ["ForceVector1"] + ([] if uniform else ["ForceVector2"]),
               "area": ["ForceVector1"] + ([] if uniform else ["ForceVector2", "ForceVector3"])}
MOMENT_PROPS = {"point": ["MomentVector"], "line": ["MomentVector1"] + ([] if uniform else ["MomentVector2"]),
                "area": []}


def read_vec(prop, u):
    try:
        return from_xyz(getattr(load, prop), u)
    except Exception:
        return None


def state():
    d = {"load_case": {"id": iid(load.LoadCaseId), "name": load.LoadCaseName}, "uniform": uniform}
    try:
        d["is_reaction"] = bool(load.IsReaction)
    except Exception:
        pass
    for prop in FORCE_PROPS[kind]:
        d[prop] = read_vec(prop, f_unit)
    for prop in MOMENT_PROPS[kind]:
        d[prop] = read_vec(prop, m_unit)
    return d


new_force = to_xyz(force, f_unit) if force is not None else None
new_moment = to_xyz(moment, m_unit) if moment is not None else None
before = state()
# to check in Revit: the 2026 setters of ForceVector/MomentVector (point), ForceVector1/2 and MomentVector1/2 (line),
# ForceVector1/2/3 (area), IsReaction and LoadCaseId; a value given here is applied to every reference point
with tx("set_structural_load"):
    try:
        if new_force is not None:
            for prop in FORCE_PROPS[kind]:
                setattr(load, prop, new_force)
        if new_moment is not None:
            for prop in MOMENT_PROPS[kind]:
                setattr(load, prop, new_moment)
        if case is not None:
            load.LoadCaseId = case.Id
        if is_reaction is not None:
            load.IsReaction = bool(is_reaction)
    except Exception as e:
        raise ValueError("Revit refused the change to load %d: %s" % (iid(load.Id), getattr(e, "Message", e)))
    doc.Regenerate()
    after = state()
result = {"id": iid(load.Id), "kind": kind, "force_unit": f_label, "moment_unit": m_label,
          "before": before, "after": after}
