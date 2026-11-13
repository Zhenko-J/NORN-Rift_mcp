# rift-tool: write
# Copy elements to other views or other levels, like Revit's Paste Aligned: view-specific elements (detail lines, text,
# tags, filled regions, detail components) go from their view to other views at the same place
# (ElementTransformUtils.CopyElements view to view); model elements go to other levels, moved by the difference of
# elevation and re-hosted on the target level where they have a level parameter (M8, ADR-043).
# inputs: element_ids, to_views, to_levels, from_level
MAX_COPIES = 2000
LEVEL_PARAMS = ("WALL_BASE_CONSTRAINT", "LEVEL_PARAM", "FAMILY_LEVEL_PARAM", "SCHEDULE_LEVEL_PARAM", "ROOF_BASE_LEVEL_PARAM")


def elements_of(values):
    if not values:
        raise ValueError("element_ids is required")
    out, seen = [], set()
    for v in values:
        el = element(v)
        if iid(el.Id) not in seen:
            seen.add(iid(el.Id))
            out.append(el)
    return out


def level_param(el):
    for name in LEVEL_PARAMS:
        bip = getattr(BuiltInParameter, name, None)
        p = el.get_Parameter(bip) if bip is not None else None
        if p is not None and p.StorageType == StorageType.ElementId and not p.IsReadOnly:
            return p
    return None


def bottom_z(el):
    bb = el.get_BoundingBox(None)
    return bb.Min.Z if bb is not None else None


els = elements_of(arg("element_ids", required=True))
to_views = arg("to_views") or []
to_levels = arg("to_levels") or []
if bool(to_views) == bool(to_levels):
    raise ValueError("pass to_views (view-specific elements) or to_levels (model elements), one of them")
warnings = []
plan = []

if to_views:
    owners = set(iid(e.OwnerViewId) for e in els if e.ViewSpecific)
    model = [iid(e.Id) for e in els if not e.ViewSpecific]
    if model:
        raise ValueError("elements %s are model elements: copy them to_levels, or with transform_elements" % model[:20])
    if len(owners) != 1:
        raise ValueError("the elements belong to %d views: copy the elements of one view at a time" % len(owners))
    src_view = doc.GetElement(to_id(list(owners)[0]))
    targets = []
    for r in to_views:
        tv = require_document_view(r)
        if iid(tv.Id) == iid(src_view.Id):
            raise ValueError("view '%s' is the source view" % tv.Name)
        targets.append(tv)
    if len(targets) * len(els) > MAX_COPIES:
        raise ValueError("%d copies, more than %d: fewer views or elements" % (len(targets) * len(els), MAX_COPIES))
    for tv in targets:
        if tv.ViewType != src_view.ViewType:
            warnings.append("view '%s' is a %s, the source a %s: Revit places the copies by the view-to-view transform"
                            % (tv.Name, tv.ViewType, src_view.ViewType))
        plan.append(tv)
else:
    view_specific = [iid(e.Id) for e in els if e.ViewSpecific]
    if view_specific:
        raise ValueError("elements %s are view-specific: copy them to_views" % view_specific[:20])
    if arg("from_level"):
        src_level = level(arg("from_level"))
    else:
        lids = set(iid(e.LevelId) for e in els if e.LevelId is not None and iid(e.LevelId) > 0)
        if len(lids) != 1:
            raise ValueError("the elements are on %d levels: pass from_level" % len(lids))
        src_level = doc.GetElement(to_id(list(lids)[0]))
    picked = set(iid(e.Id) for e in els)
    # a door or window comes with its wall: copying it as well would double it
    hosted = [e for e in els if isinstance(e, FamilyInstance) and e.Host is not None and iid(e.Host.Id) in picked]
    if hosted:
        warnings.append("elements %s come with their host and are not copied twice" % [iid(e.Id) for e in hosted][:20])
    skip = set(iid(e.Id) for e in hosted)
    els = [e for e in els if iid(e.Id) not in skip]
    for r in to_levels:
        lv = level(r)
        if iid(lv.Id) == iid(src_level.Id):
            raise ValueError("level '%s' is the source level" % lv.Name)
        plan.append(lv)
    if len(plan) * len(els) > MAX_COPIES:
        raise ValueError("%d copies, more than %d: fewer levels or elements" % (len(plan) * len(els), MAX_COPIES))
    grouped = [iid(e.Id) for e in els if iid(e.GroupId) > 0]
    if grouped:
        raise ValueError("elements %s are in a group: copy the group instead" % grouped[:20])
    src_bottom = dict((iid(e.Id), bottom_z(e)) for e in els)

ids = id_list([iid(e.Id) for e in els])
created = []
per_target = []
with tx("copy_elements_between"):
    if to_views:
        for tv in plan:
            try:
                made = ElementTransformUtils.CopyElements(src_view, ids, tv, Transform.Identity, CopyPasteOptions())
            except Exception as e:
                raise ValueError("Revit refused to copy into view '%s': %s" % (tv.Name, e))
            made = [iid(i) for i in made]
            created.extend(made)
            per_target.append({"view": tv.Name, "view_id": iid(tv.Id), "copies": len(made)})
    else:
        for lv in plan:
            dz = lv.Elevation - src_level.Elevation
            rehosted = 0
            count = 0
            for e in els:
                made = [doc.GetElement(i) for i in ElementTransformUtils.CopyElement(doc, e.Id, XYZ(0.0, 0.0, dz))]
                made = [m for m in made if m is not None]
                created.extend(iid(m.Id) for m in made)
                count += len(made)
                twin = [m for m in made if m.GetType().Name == e.GetType().Name and cat_name(m) == cat_name(e)]
                if not twin:
                    continue
                c = twin[0]
                p = level_param(c)
                if p is None or iid(p.AsElementId()) == iid(lv.Id):
                    continue
                p.Set(lv.Id)
                doc.Regenerate()
                want = src_bottom.get(iid(e.Id))
                now = bottom_z(c)
                if want is not None and now is not None and abs(now - (want + dz)) * MM > 0.5:
                    ElementTransformUtils.MoveElement(doc, c.Id, XYZ(0.0, 0.0, want + dz - now))
                rehosted += 1
            per_target.append({"level": lv.Name, "level_id": iid(lv.Id), "dz_mm": round(dz * MM, 1),
                               "copies": count, "rehosted": rehosted})
    doc.Regenerate()

result = {"mode": "views" if to_views else "levels", "elements": len(els), "targets": per_target,
          "created": listed(created), "warnings": warnings}
