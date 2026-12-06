# rift-tool: write
# Set the shared coordinates shown at the project base point (E/W, N/S, elevation, angle to true north) or move the
# survey point, and its clipped state, with before and after (rvt-mcp's set_project_base_point).
# inputs: point=base|survey, east_mm, north_mm, elevation_mm, angle_to_true_north_deg (base only), clipped
which = arg("point", "base") or "base"
if which not in ("base", "survey"):
    raise ValueError("point is 'base' or 'survey', not %r" % (which,))


def number(key):
    v = arg(key)
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        raise ValueError("%s is a number, not %r" % (key, v))


east = number("east_mm")
north = number("north_mm")
elevation = number("elevation_mm")
angle = number("angle_to_true_north_deg")
clipped = arg("clipped")
if clipped is not None:
    clipped = bool(clipped)
if which == "survey" and angle is not None:
    raise ValueError("angle_to_true_north_deg belongs to the project base point: pass point 'base'")
if which == "base" and clipped is True:
    raise ValueError("the project base point cannot be clipped (Revit 2020.2+): only the survey point can")
if east is None and north is None and elevation is None and angle is None and clipped is None:
    raise ValueError("nothing to change: pass east_mm, north_mm, elevation_mm, angle_to_true_north_deg or clipped")
if doc.IsFamilyDocument:
    raise ValueError("a family document has no project base point: open a project")

pbp = BasePoint.GetProjectBasePoint(doc)
survey = BasePoint.GetSurveyPoint(doc)
location = doc.ActiveProjectLocation
if pbp is None or survey is None or location is None:
    raise ValueError("this document has no project base point, survey point or active project location")
target = pbp if which == "base" else survey


def deg(rad):
    return round(math.degrees(rad), 6)


def state(bp):
    d = {"id": iid(bp.Id), "position_mm": pt_mm(bp.Position), "shared_position_mm": pt_mm(bp.SharedPosition)}
    try:
        d["clipped"] = bool(bp.Clipped)
    except Exception:
        d["clipped"] = None
    for key, bip in (("east_mm", "BASEPOINT_EASTWEST_PARAM"), ("north_mm", "BASEPOINT_NORTHSOUTH_PARAM"),
                     ("elevation_mm", "BASEPOINT_ELEVATION_PARAM")):
        p = bp.get_Parameter(getattr(BuiltInParameter, bip))
        d[key] = round(p.AsDouble() * MM, 1) if p is not None else None
    p = bp.get_Parameter(BuiltInParameter.BASEPOINT_ANGLETON_PARAM)
    d["angle_to_true_north_deg"] = deg(p.AsDouble()) if p is not None else None
    return d


def internal_to_shared():
    # to check in Revit: direction of ProjectLocation.GetTotalTransform; settled on the base point's Position/SharedPosition.
    t = location.GetTotalTransform()
    if t.Inverse.OfPoint(pbp.Position).DistanceTo(pbp.SharedPosition) < t.OfPoint(pbp.Position).DistanceTo(pbp.SharedPosition):
        return t.Inverse
    return t


before = {"project_base_point": state(pbp), "survey_point": state(survey)}
moves = east is not None or north is not None or elevation is not None or angle is not None
new_position = None
delta = None
if which == "base" and moves:
    # Redefine the shared coordinates at the base point (the model and the internal origin stay where they are).
    pp = location.GetProjectPosition(pbp.Position)
    new_position = ProjectPosition(east / MM if east is not None else pp.EastWest,
                                   north / MM if north is not None else pp.NorthSouth,
                                   elevation / MM if elevation is not None else pp.Elevation,
                                   math.radians(angle) if angle is not None else pp.Angle)
elif which == "survey" and moves:
    now_clipped = clipped if clipped is not None else before["survey_point"]["clipped"]
    if now_clipped:
        raise ValueError("the survey point is clipped: moving it moves the shared coordinates and its values stay; pass "
                         "clipped false to move it alone, or set the project base point instead")
    if target.Pinned:
        raise ValueError("the survey point is pinned: unpin it in Revit first")
    shared = survey.SharedPosition
    wanted = XYZ(east / MM if east is not None else shared.X, north / MM if north is not None else shared.Y,
                 elevation / MM if elevation is not None else shared.Z)
    delta = internal_to_shared().Inverse.OfVector(wanted - shared)
    if delta.GetLength() < 1e-9:
        delta = None

with tx("set_project_base_point"):
    if clipped is not None and before[("project_base_point" if which == "base" else "survey_point")]["clipped"] != clipped:
        # to check in Revit: BasePoint.Clipped is writable from the API (2021+).
        try:
            target.Clipped = clipped
        except Exception as e:
            raise ValueError("Revit refused to change the clipped state (%s): use the paperclip on the point in Revit" % e)
    if new_position is not None:
        # to check in Revit: SetProjectPosition at the base point gives these E/W, N/S, elevation and angle on the point.
        location.SetProjectPosition(pbp.Position, new_position)
    if delta is not None:
        try:
            ElementTransformUtils.MoveElement(doc, survey.Id, delta)
        except Exception as e:
            raise ValueError("Revit refused to move the survey point: %s" % e)
    doc.Regenerate()
    check = state(target)
    for key, want, tol in (("east_mm", east, 1.0), ("north_mm", north, 1.0), ("elevation_mm", elevation, 1.0),
                           ("angle_to_true_north_deg", angle, 0.001)):
        if want is None or check[key] is None:
            continue
        gap = abs(check[key] - want)
        if key == "angle_to_true_north_deg":
            gap = min(gap % 360.0, 360.0 - gap % 360.0)
        if gap > tol:
            raise ValueError("Revit shows %s = %s instead of %s on the %s point: nothing kept" % (
                key, check[key], want, which))

after = {"project_base_point": state(pbp), "survey_point": state(survey)}
result = {"point": which, "before": before, "after": after,
          "changed": [k for k in ("east_mm", "north_mm", "elevation_mm", "angle_to_true_north_deg", "clipped")
                      if before[("project_base_point" if which == "base" else "survey_point")][k]
                      != after[("project_base_point" if which == "base" else "survey_point")][k]],
          "note": "shared coordinates changed: links placed by shared coordinates and exports follow them"}
