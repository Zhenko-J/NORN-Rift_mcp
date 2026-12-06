# rift-tool: write
# Create a point, line or area boundary condition on an analytical element (Document.NewPointBoundaryConditions at a
# member end, NewLineBoundaryConditions on a member, NewAreaBoundaryConditions on a panel; M8): fixed or released for
# each translation and rotation (springs are left to Revit). inputs: kind, host, end=0, translation, rotation
from Autodesk.Revit.DB.Structure import (AnalyticalMember, AnalyticalPanel, TranslationRotationValue, AnalyticalModelSelector,
                                         AnalyticalCurveSelector)

VALUES = {"fixed": TranslationRotationValue.Fixed, "release": TranslationRotationValue.Release}


def values(key, n, default):
    got = arg(key, default)
    got = list(got) if got is not None else list(default)
    if len(got) != n:
        raise ValueError("%s takes %d value(s) here, not %d" % (key, n, len(got)))
    out = []
    for v in got:
        if v not in VALUES:
            raise ValueError("%s values are fixed or release, not %r" % (key, v))
        out.append(VALUES[v])
    return out


kind = arg("kind", required=True)
if kind not in ("point", "line", "area"):
    raise ValueError("kind must be point, line or area")
host = element(arg("host", required=True), "analytical element")
if kind in ("point", "line") and not isinstance(host, AnalyticalMember):
    raise ValueError("a %s condition needs an analytical member as host" % kind)
if kind == "area" and not isinstance(host, AnalyticalPanel):
    raise ValueError("an area condition needs an analytical panel as host")
end = int(arg("end", 0) or 0)
if end not in (0, 1):
    raise ValueError("end is 0 (start) or 1 (end)")
tr = values("translation", 3, ["fixed", "fixed", "fixed"])
rot = []
if kind == "point":
    rot = values("rotation", 3, ["fixed", "fixed", "fixed"])
elif kind == "line":
    # second M8 acceptance: the three-value default of a point condition reached a line, which has one rotation
    one = arg("rotation")
    rot = values("rotation", 1, ["fixed"]) if one not in (None, [], ["fixed", "fixed", "fixed"]) else [VALUES["fixed"]]
elif arg("rotation") not in (None, [], ["fixed", "fixed", "fixed"]):
    raise ValueError("an area condition has no rotation")
reference = None
if kind == "point":
    # M8 acceptance: GetCurve() gives a curve without references (GetEndPointReference returned None). The member's
    # own reference to its start or end point is asked with an AnalyticalModelSelector (AnalyticalElement.GetReference).
    which = AnalyticalCurveSelector.StartPoint if end == 0 else AnalyticalCurveSelector.EndPoint
    reference = safe(lambda: host.GetReference(AnalyticalModelSelector(which)))
    if reference is None:
        reference = safe(lambda: host.GetReference(AnalyticalModelSelector(host.GetCurve(), which)))
    if reference is None:
        reference = safe(lambda: host.GetCurve().GetEndPointReference(end))
    if reference is None:
        raise ValueError("Revit gives no reference for end %d of member %d" % (end, iid(host.Id)))
with tx("create_boundary_condition"):
    try:
        if kind == "point":
            bc = doc.Create.NewPointBoundaryConditions(reference, tr[0], 0.0, tr[1], 0.0, tr[2], 0.0,
                                                       rot[0], 0.0, rot[1], 0.0, rot[2], 0.0)
        elif kind == "line":
            bc = doc.Create.NewLineBoundaryConditions(host, tr[0], 0.0, tr[1], 0.0, tr[2], 0.0, rot[0], 0.0)
        else:
            bc = doc.Create.NewAreaBoundaryConditions(host, tr[0], 0.0, tr[1], 0.0, tr[2], 0.0)
    except Exception as e:
        raise ValueError("Revit could not create the %s boundary condition: %s" % (kind, getattr(e, "Message", e)))
    if bc is None:
        raise ValueError("Revit created no boundary condition")
    doc.Regenerate()
    p = bc.Point if kind == "point" else None
result = {"id": iid(bc.Id), "kind": kind, "host": iid(host.Id), "end": end if kind == "point" else None,
          "point_mm": pt_mm(p) if p is not None else None, "translation": [str(v) for v in tr],
          "rotation": [str(v) for v in rot]}
