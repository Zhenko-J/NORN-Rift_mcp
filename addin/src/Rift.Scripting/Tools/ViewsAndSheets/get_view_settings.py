# rift-tool: read
# What the view tools of M8 change, read for some views: the view range and underlay of plans, the crop (rectangle or
# shape, annotation crop and offsets, scope box), the 3D orientation, lock and section box, the primary and dependent
# views, the temporary modes, the colour schemes by category and the template (M8, ADR-043).
# inputs: views (default: the active view)
MAX_VIEWS = 100
PLANES = (("cut", PlanViewPlane.CutPlane), ("top", PlanViewPlane.TopClipPlane), ("bottom", PlanViewPlane.BottomClipPlane),
          ("depth", PlanViewPlane.ViewDepthPlane))
SPECIAL = {iid(PlanViewRange.Current): "current", iid(PlanViewRange.LevelAbove): "above",
           iid(PlanViewRange.LevelBelow): "below", iid(PlanViewRange.Unlimited): "unlimited"}

refs = arg("views") or []
targets = [view(r) for r in refs] if refs else [view()]
if len(targets) > MAX_VIEWS:
    raise ValueError("at most %d views in one call (%d given)" % (MAX_VIEWS, len(targets)))


def ename(eid):
    if eid is None or iid(eid) <= 0:
        return None
    e = doc.GetElement(eid)
    return name_of(e) if e is not None else None


def vec(p):
    return [round(p.X, 4), round(p.Y, 4), round(p.Z, 4)]


def settings(v):
    d = {"id": iid(v.Id), "name": v.Name, "view_type": str(v.ViewType), "template": ename(v.ViewTemplateId)}
    if isinstance(v, ViewPlan):
        vr = v.GetViewRange()
        rng = {}
        for key, plane in PLANES:
            lid = vr.GetLevelId(plane)
            lvl = SPECIAL.get(iid(lid)) if lid is not None else None
            rng[key] = {"level": lvl or ename(lid), "offset_mm": round(vr.GetOffset(plane) * MM, 1)}
        d["view_range"] = rng
        d["underlay"] = {"base_level": ename(v.GetUnderlayBaseLevel()), "top_level": ename(v.GetUnderlayTopLevel()),
                         "orientation": str(v.GetUnderlayOrientation())}
    if not isinstance(v, (ViewSheet, ViewSchedule)):
        crop = {"active": bool(v.CropBoxActive), "visible": bool(v.CropBoxVisible)}
        try:
            mgr = v.GetCropRegionShapeManager()
            crop["shape_set"] = bool(mgr.ShapeSet)
            if mgr.ShapeSet:
                loops = mgr.GetCropShape()
                if loops is not None and loops.Count:
                    crop["shape_mm"] = [pt_mm(c.GetEndPoint(0)) for c in loops[0]][:500]
            if mgr.CanHaveAnnotationCrop:
                p = v.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
                crop["annotation_crop"] = bool(p.AsInteger()) if p is not None else None
                crop["annotation_offsets_mm"] = {"left": round(mgr.LeftAnnotationCropOffset * MM, 1),
                                                 "right": round(mgr.RightAnnotationCropOffset * MM, 1),
                                                 "top": round(mgr.TopAnnotationCropOffset * MM, 1),
                                                 "bottom": round(mgr.BottomAnnotationCropOffset * MM, 1)}
        except Exception:
            pass
        sp = v.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        crop["scope_box"] = ename(sp.AsElementId()) if sp is not None else None
        d["crop"] = crop
    if isinstance(v, View3D):
        o = v.GetOrientation()
        d["camera"] = {"eye_mm": pt_mm(o.EyePosition), "forward": vec(o.ForwardDirection), "up": vec(o.UpDirection),
                       "perspective": bool(v.IsPerspective), "locked": bool(v.IsLocked)}
        sb = {"active": bool(v.IsSectionBoxActive)}
        if v.IsSectionBoxActive:
            box = v.GetSectionBox()
            sb["min_mm"] = pt_mm(box.Transform.OfPoint(box.Min))
            sb["max_mm"] = pt_mm(box.Transform.OfPoint(box.Max))
        d["section_box"] = sb
    try:
        d["primary_view"] = ename(v.GetPrimaryViewId())
        d["dependent_views"] = sorted(iid(i) for i in v.GetDependentViewIds())[:200]
    except Exception:
        pass
    try:
        if v.CanUseTemporaryVisibilityModes():
            d["temporary"] = {"properties": bool(v.IsTemporaryViewPropertiesModeEnabled()),
                              "properties_template": ename(v.GetTemporaryViewPropertiesId()),
                              "hide_isolate": bool(v.IsTemporaryHideIsolateActive()),
                              "reveal_hidden": bool(v.IsInTemporaryViewMode(TemporaryViewMode.RevealHiddenElements))}
    except Exception:
        pass
    schemes = []
    try:
        for c in v.SupportedColorFillCategoryIds():
            sid = v.GetColorFillSchemeId(c)
            cat = Category.GetCategory(doc, c)
            schemes.append({"category": cat.Name if cat is not None else iid(c), "scheme": ename(sid),
                            "scheme_id": iid(sid) if sid is not None and iid(sid) > 0 else None})
    except Exception:
        pass
    if schemes:
        d["color_fill"] = schemes
    return d


result = {"views": [settings(v) for v in targets]}
