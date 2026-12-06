# rift-tool: write
# View range of plan views (cut plane, top, bottom, view depth: each a level and an offset in mm) and their underlay
# (base and top level, looking down or up); only the planes passed change, Revit's validity check runs before the
# change, and a view range or underlay that the view template controls is refused (M8, ADR-043).
# inputs: views, cut, top, bottom, depth, underlay
PLANES = {"cut": PlanViewPlane.CutPlane, "top": PlanViewPlane.TopClipPlane, "bottom": PlanViewPlane.BottomClipPlane,
          "depth": PlanViewPlane.ViewDepthPlane}
SPECIAL = {"current": PlanViewRange.Current, "above": PlanViewRange.LevelAbove, "below": PlanViewRange.LevelBelow,
           "unlimited": PlanViewRange.Unlimited}

targets = []
for r in arg("views", required=True):
    vv = view(r)
    if not isinstance(vv, ViewPlan):
        raise ValueError("view '%s' is a %s: the view range is a plan's" % (vv.Name, vv.ViewType))
    if vv.IsTemplate:
        raise ValueError("'%s' is a view template" % vv.Name)
    targets.append(vv)


def level_id(value, what):
    if value is None or value == "":
        return None
    text = str(value)
    if text in SPECIAL:
        return SPECIAL[text]
    return level(value).Id


planes = {}
for key in PLANES:
    spec = arg(key)
    if spec is None:
        continue
    if not isinstance(spec, dict) or not spec:
        raise ValueError("%s is {level: id, name, 'current', 'above', 'below' or 'unlimited', offset_mm}" % key)
    unknown = [k for k in spec if k not in ("level", "offset_mm")]
    if unknown:
        raise ValueError("%s: unknown keys %s" % (key, unknown))
    planes[key] = (level_id(spec.get("level"), key), float(spec["offset_mm"]) / MM if spec.get("offset_mm") is not None else None)
underlay = arg("underlay")
under = None
if underlay is not None:
    if underlay == "none":
        under = {"base": ElementId.InvalidElementId, "top": None, "orientation": None}
    elif isinstance(underlay, dict):
        unknown = [k for k in underlay if k not in ("base_level", "top_level", "orientation")]
        if unknown:
            raise ValueError("underlay: unknown keys %s" % unknown)
        o = underlay.get("orientation")
        if o is not None and o not in ("looking_down", "looking_up"):
            raise ValueError("underlay orientation is looking_down or looking_up, not '%s'" % o)
        under = {"base": level(underlay["base_level"]).Id if underlay.get("base_level") else None,
                 "top": level(underlay["top_level"]).Id if underlay.get("top_level") else None,
                 "orientation": None if o is None else (UnderlayOrientation.LookingDown if o == "looking_down"
                                                        else UnderlayOrientation.LookingUp)}
    else:
        raise ValueError("underlay is 'none' or {base_level, top_level, orientation}")
if not planes and under is None:
    raise ValueError("nothing to change: pass cut, top, bottom, depth or underlay")

for vv in targets:
    t = governing_template(vv)
    if planes and template_controls(t, BuiltInParameter.PLAN_VIEW_RANGE):
        raise ValueError("view '%s': the view range is controlled by its template '%s'" % (vv.Name, t.Name))
    if under is not None and (template_controls(t, BuiltInParameter.VIEW_UNDERLAY_BOTTOM_ID)
                              or template_controls(t, BuiltInParameter.VIEW_UNDERLAY_ORIENTATION)):
        raise ValueError("view '%s': the underlay is controlled by its template '%s'" % (vv.Name, t.Name))


def plane_state(vr, key):
    lid = vr.GetLevelId(PLANES[key])
    names = dict((iid(sv), k) for k, sv in SPECIAL.items())
    if lid is None:
        lvl = None
    elif iid(lid) in names:
        lvl = names[iid(lid)]
    else:
        lv = doc.GetElement(lid)
        lvl = name_of(lv) if lv is not None else iid(lid)
    return {"level": lvl, "offset_mm": round(vr.GetOffset(PLANES[key]) * MM, 1)}


def state(vv):
    vr = vv.GetViewRange()
    d = dict((k, plane_state(vr, k)) for k in PLANES)
    b, tp = vv.GetUnderlayBaseLevel(), vv.GetUnderlayTopLevel()
    d["underlay"] = {"base_level": name_of(doc.GetElement(b)) if b is not None and iid(b) > 0 else None,
                     "top_level": name_of(doc.GetElement(tp)) if tp is not None and iid(tp) > 0 else None,
                     "orientation": str(vv.GetUnderlayOrientation())}
    return d


ranges = {}
for vv in targets:
    vr = vv.GetViewRange()
    for key, (lid, off) in planes.items():
        if lid is not None:
            vr.SetLevelId(PLANES[key], lid)
        if off is not None:
            vr.SetOffset(PLANES[key], off)
    if planes:
        problems = vv.CheckPlanViewRangeValidity(vr)
        if problems is not None and problems.Count:
            raise ValueError("view '%s': Revit finds this view range invalid (%s)" % (vv.Name, ", ".join(str(p) for p in problems)))
    ranges[iid(vv.Id)] = vr

before = dict((iid(vv.Id), state(vv)) for vv in targets)
with tx("set_plan_view_range"):
    for vv in targets:
        try:
            if planes:
                vv.SetViewRange(ranges[iid(vv.Id)])
            if under is not None:
                if under["top"] is not None:
                    base = under["base"] if under["base"] is not None else vv.GetUnderlayBaseLevel()
                    vv.SetUnderlayRange(base, under["top"])
                elif under["base"] is not None:
                    vv.SetUnderlayBaseLevel(under["base"])
                if under["orientation"] is not None:
                    vv.SetUnderlayOrientation(under["orientation"])
        except Exception as e:
            raise ValueError("view '%s': Revit refused the change (%s)" % (vv.Name, e))

result = {"views": [{"id": iid(vv.Id), "name": vv.Name, "before": before[iid(vv.Id)], "after": state(vv)} for vv in targets],
          "changed": sorted(planes) + (["underlay"] if under is not None else [])}
