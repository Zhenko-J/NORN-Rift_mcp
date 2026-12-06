# rift-tool: write
# Create a point, line or area load (PointLoad.Create, LineLoad.Create, AreaLoad.Create; M8) on an analytical member or
# panel (a point load on a member too), with force and moment in kN, kN/m or kN/m2 (kN.m, kN.m/m), in a load case.
# inputs: kind, host, at_mm, force_kn, moment_knm, load_case
from Autodesk.Revit.DB.Structure import (PointLoad, LineLoad, AreaLoad, PointLoadType, LineLoadType, AreaLoadType,
                                         LoadCase, AnalyticalMember, AnalyticalPanel)

UNITS = {"point": ("Kilonewtons", "KilonewtonMeters"), "line": ("KilonewtonsPerMeter", "KilonewtonMetersPerMeter"),
         "area": ("KilonewtonsPerSquareMeter", None)}
TYPES = {"point": PointLoadType, "line": LineLoadType, "area": AreaLoadType}


def triple(values, what):
    values = list(values)
    if len(values) != 3:
        raise ValueError("%s must be [x, y, z], not %r" % (what, values))
    return [float(v) for v in values]


def to_xyz(values, unit_name):
    u = getattr(UnitTypeId, unit_name)
    return XYZ(*[UnitUtils.ConvertToInternalUnits(v, u) for v in values])


kind = arg("kind", required=True)
if kind not in UNITS:
    raise ValueError("kind must be point, line or area")
force = triple(arg("force_kn", required=True), "force_kn")
moment = triple(arg("moment_knm"), "moment_knm") if arg("moment_knm") is not None else [0.0, 0.0, 0.0]
if kind == "area" and arg("moment_knm") is not None:
    raise ValueError("an area load has no moment")
host = element(arg("host"), "analytical element") if arg("host") is not None else None
if kind == "line" and not isinstance(host, AnalyticalMember):
    raise ValueError("a line load needs host: an analytical member (get_analytical_model lists them)")
if kind == "area" and not isinstance(host, AnalyticalPanel):
    raise ValueError("an area load needs host: an analytical panel")
# second M8 acceptance: Revit's API has no free point load ("hostElemId is not permitted" with no host)
if kind == "point" and not isinstance(host, AnalyticalMember):
    raise ValueError("a point load needs host: an analytical member (Revit's API creates no free point load; "
                     "get_analytical_model lists the members)")
at = pt(arg("at_mm")) if arg("at_mm") is not None else None
if kind == "point" and at is None:
    raise ValueError("a point load needs at_mm")
case = find_one(collect(LoadCase), arg("load_case"), "load case") if arg("load_case") else None
# M8 acceptance: a document without any load type refused every load. The first load type of the kind is used when
# there is one; otherwise None is passed, and Revit uses (or creates) its default type ("Set null to use default type").
types = sorted(collect(TYPES[kind]), key=lambda t: iid(t.Id))
ltype = types[0] if types else None
f_unit, m_unit = UNITS[kind]
fvec = to_xyz(force, f_unit)
mvec = to_xyz(moment, m_unit) if m_unit else None
host_id = host.Id
with tx("create_structural_load"):
    try:
        if kind == "point":
            load = PointLoad.Create(doc, host_id, at, fvec, mvec, ltype)
        elif kind == "line":
            load = LineLoad.Create(doc, host_id, fvec, mvec, ltype)
        else:
            load = AreaLoad.Create(doc, host_id, fvec, ltype)
    except Exception as e:
        raise ValueError("Revit could not create the %s load: %s" % (kind, getattr(e, "Message", e)))
    if load is None:
        raise ValueError("Revit did not create the %s load (check the host and that force_kn is not zero)" % kind)
    if case is not None:
        load.LoadCaseId = case.Id
    doc.Regenerate()
    case_name = load.LoadCaseName
    used_type = safe(lambda: doc.GetElement(load.GetTypeId()))
    load_type = name_of(used_type) if used_type is not None else (name_of(ltype) if ltype is not None else None)
result = {"id": iid(load.Id), "kind": kind, "host": iid(host.Id) if host is not None else None,
          "at_mm": pt_mm(at) if at is not None else None, "force": force, "moment": moment if m_unit else None,
          "units": [f_unit, m_unit], "load_case": case_name, "load_type": load_type}
