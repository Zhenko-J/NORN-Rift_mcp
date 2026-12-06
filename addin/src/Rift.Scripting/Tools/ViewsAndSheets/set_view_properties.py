# rift-tool: write
# Change view properties; only the keys passed change: scale, crop (active, visible, box in model mm or fitted to
# elements), phase, phase filter, detail level, discipline, visual style, name, title on sheet. A property the applied
# view template controls is refused (rvt-mcp's set_view_scale, set_view_crop, set_view_phase).
# inputs: views, scale, crop {enabled, visible, min_mm, max_mm | fit_element_ids, padding_mm}, phase, phase_filter,
# detail_level, discipline, display_style, name, title_on_sheet
DETAIL = {"coarse": ViewDetailLevel.Coarse, "medium": ViewDetailLevel.Medium, "fine": ViewDetailLevel.Fine}
DISCIPLINE = {"architectural": ViewDiscipline.Architectural, "structural": ViewDiscipline.Structural,
              "mechanical": ViewDiscipline.Mechanical, "electrical": ViewDiscipline.Electrical,
              "plumbing": ViewDiscipline.Plumbing, "coordination": ViewDiscipline.Coordination}
STYLE = {"wireframe": DisplayStyle.Wireframe, "hidden_line": DisplayStyle.HLR, "shading": DisplayStyle.Shading,
         "shading_with_edges": DisplayStyle.ShadingWithEdges, "consistent_colors": DisplayStyle.FlatColors,
         "realistic": DisplayStyle.Realistic}
# template parameters that govern each key (names looked up so that a missing one is skipped)
GOVERNED = {"scale": ("VIEW_SCALE_PULLDOWN_METRIC", "VIEW_SCALE_PULLDOWN_IMPERIAL", "VIEW_SCALE"),
            "crop": ("VIEWER_CROP_REGION", "VIEWER_CROP_REGION_VISIBLE"),
            "phase": ("VIEW_PHASE",), "phase_filter": ("VIEW_PHASE_FILTER",),
            "detail_level": ("VIEW_DETAIL_LEVEL",), "discipline": ("VIEW_DISCIPLINE",),
            "display_style": ("MODEL_GRAPHICS_STYLE",)}

refs = arg("views", required=True)
if not isinstance(refs, list):
    refs = [refs]
targets = []
for r in refs:
    v = view(r)
    if v.IsTemplate:
        raise ValueError("'%s' is a view template: change templates with the template tools" % v.Name)
    targets.append(v)
if not targets:
    raise ValueError("views is empty")

changes = {}
if arg("scale") is not None:
    s = int(arg("scale"))
    if s < 1 or s > 24000:
        raise ValueError("scale must be a denominator between 1 and 24000 (50 for 1:50)")
    changes["scale"] = s
crop = arg("crop")
if crop is not None:
    if not isinstance(crop, dict) or not crop:
        raise ValueError("crop is {enabled, visible, min_mm, max_mm} or {fit_element_ids, padding_mm}")
    unknown = [k for k in crop if k not in ("enabled", "visible", "min_mm", "max_mm", "fit_element_ids", "padding_mm")]
    if unknown:
        raise ValueError("crop: unknown keys %s" % ", ".join(sorted(unknown)))
    if ("min_mm" in crop) != ("max_mm" in crop):
        raise ValueError("crop: min_mm and max_mm go together")
    if "min_mm" in crop and "fit_element_ids" in crop:
        raise ValueError("crop: give min_mm/max_mm or fit_element_ids, not both")
    spec = {"enabled": crop.get("enabled"), "visible": crop.get("visible"), "box": None, "fit": None,
            "padding": float(crop.get("padding_mm", 0) or 0) / MM}
    if "min_mm" in crop:
        spec["box"] = (pt(crop["min_mm"]), pt(crop["max_mm"]))
    if crop.get("fit_element_ids"):
        spec["fit"] = [element(i) for i in crop["fit_element_ids"]]
    changes["crop"] = spec
if arg("phase") is not None:
    changes["phase"] = phase(arg("phase"))
if arg("phase_filter") is not None:
    changes["phase_filter"] = find_one(collect(PhaseFilter), arg("phase_filter"), "phase filter")
for key, table in (("detail_level", DETAIL), ("discipline", DISCIPLINE), ("display_style", STYLE)):
    if arg(key) is not None:
        val = str(arg(key))
        if val not in table:
            raise ValueError("%s '%s' unknown (%s)" % (key, val, ", ".join(sorted(table))))
        changes[key] = table[val]
if arg("name") is not None:
    if len(targets) != 1:
        raise ValueError("name renames one view only (%d given)" % len(targets))
    nm = clean_text(arg("name"), 200)
    if not nm:
        raise ValueError("name is empty")
    v0 = targets[0]
    if any(o.Name == nm and o.ViewType == v0.ViewType and iid(o.Id) != iid(v0.Id) for o in views(False)):
        raise ValueError("a %s view named '%s' already exists" % (v0.ViewType, nm))
    changes["name"] = nm
if arg("title_on_sheet") is not None:
    changes["title_on_sheet"] = clean_text(arg("title_on_sheet"), 500)
if not changes:
    raise ValueError("nothing to change: pass at least one of scale, crop, phase, phase_filter, detail_level, "
                     "discipline, display_style, name, title_on_sheet")

# refuse what the applied view template controls, and what a view kind cannot take
for v in targets:
    t = governing_template(v)
    for key in changes:
        for bname in GOVERNED.get(key, ()):
            bip = getattr(BuiltInParameter, bname, None)
            if bip is not None and template_controls(t, bip):
                raise ValueError("view '%s': %s is controlled by its view template '%s' (change the template, or "
                                 "un-check it there, or remove the template with apply_view_template)" % (v.Name, key, t.Name))
    if "scale" in changes and isinstance(v, (ViewSheet, ViewSchedule)):
        raise ValueError("view '%s' is a %s: it has no scale" % (v.Name, v.ViewType))
    if "crop" in changes and isinstance(v, (ViewSheet, ViewSchedule, ViewDrafting)):
        raise ValueError("view '%s' is a %s: it has no crop region" % (v.Name, v.ViewType))
    if "crop" in changes and isinstance(v, View3D) and (changes["crop"]["box"] or changes["crop"]["fit"]):
        raise ValueError("view '%s' is 3D: give its section box with run_modify (SetSectionBox), not a crop box" % v.Name)
    if "display_style" in changes and isinstance(v, (ViewSheet, ViewSchedule, ViewDrafting)):
        raise ValueError("view '%s' is a %s: it has no visual style" % (v.Name, v.ViewType))


def crop_target(v, spec):
    """The new crop box of v in its own frame: corners given in model mm, or the elements' boxes plus padding."""
    cb = v.CropBox
    inv = cb.Transform.Inverse
    points = []
    if spec["box"] is not None:
        a, b = spec["box"]
        points = [inv.OfPoint(a), inv.OfPoint(b)]
    else:
        for el in spec["fit"]:
            bb = el.get_BoundingBox(v) or el.get_BoundingBox(None)
            if bb is None:
                continue
            for x in (bb.Min.X, bb.Max.X):
                for y in (bb.Min.Y, bb.Max.Y):
                    for z in (bb.Min.Z, bb.Max.Z):
                        points.append(inv.OfPoint(bb.Transform.OfPoint(XYZ(x, y, z))))
        if not points:
            raise ValueError("view '%s': none of fit_element_ids has a bounding box" % v.Name)
    pad = spec["padding"]
    lo = XYZ(min(p.X for p in points) - pad, min(p.Y for p in points) - pad, cb.Min.Z)
    hi = XYZ(max(p.X for p in points) + pad, max(p.Y for p in points) + pad, cb.Max.Z)
    if (hi.X - lo.X) * MM < 1 or (hi.Y - lo.Y) * MM < 1:
        raise ValueError("view '%s': the crop box would be empty" % v.Name)
    nb = BoundingBoxXYZ()
    nb.Transform = cb.Transform
    nb.Min = lo
    nb.Max = hi
    return nb


def snapshot(v):
    d = {}
    if "scale" in changes:
        d["scale"] = v.Scale
    if "crop" in changes:
        cb = v.CropBox
        d["crop"] = {"enabled": bool(v.CropBoxActive), "visible": bool(v.CropBoxVisible),
                     "min_mm": [round(cb.Min.X * MM, 1), round(cb.Min.Y * MM, 1)],
                     "max_mm": [round(cb.Max.X * MM, 1), round(cb.Max.Y * MM, 1)], "frame": "view"}
    for key, bip in (("phase", BuiltInParameter.VIEW_PHASE), ("phase_filter", BuiltInParameter.VIEW_PHASE_FILTER)):
        if key in changes:
            p = v.get_Parameter(bip)
            e = doc.GetElement(p.AsElementId()) if p is not None else None
            d[key] = name_of(e) if e is not None else None
    if "detail_level" in changes:
        d["detail_level"] = str(v.DetailLevel)
    if "discipline" in changes:
        try:
            d["discipline"] = str(v.Discipline)
        except Exception:
            d["discipline"] = None
    if "display_style" in changes:
        d["display_style"] = str(v.DisplayStyle)
    if "name" in changes:
        d["name"] = v.Name
    if "title_on_sheet" in changes:
        p = v.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION)
        d["title_on_sheet"] = p.AsString() if p is not None else None
    return d


before = dict((iid(v.Id), snapshot(v)) for v in targets)
crops = {}
if "crop" in changes and (changes["crop"]["box"] is not None or changes["crop"]["fit"] is not None):
    for v in targets:
        crops[iid(v.Id)] = crop_target(v, changes["crop"])

with tx("set_view_properties"):
    for v in targets:
        step = None
        try:
            if "scale" in changes:
                step = "scale"
                v.Scale = changes["scale"]
            if "crop" in changes:
                step = "crop"
                spec = changes["crop"]
                if spec["enabled"] is not None:
                    v.CropBoxActive = bool(spec["enabled"])
                if spec["visible"] is not None:
                    v.CropBoxVisible = bool(spec["visible"])
                if iid(v.Id) in crops:
                    v.CropBox = crops[iid(v.Id)]
            if "phase" in changes:
                step = "phase"
                set_param(v.get_Parameter(BuiltInParameter.VIEW_PHASE), iid(changes["phase"].Id))
            if "phase_filter" in changes:
                step = "phase_filter"
                set_param(v.get_Parameter(BuiltInParameter.VIEW_PHASE_FILTER), iid(changes["phase_filter"].Id))
            if "detail_level" in changes:
                step = "detail_level"
                v.DetailLevel = changes["detail_level"]
            if "discipline" in changes:
                step = "discipline"
                v.Discipline = changes["discipline"]
            if "display_style" in changes:
                step = "display_style"
                v.DisplayStyle = changes["display_style"]
            if "name" in changes:
                step = "name"
                v.Name = changes["name"]
            if "title_on_sheet" in changes:
                step = "title_on_sheet"
                set_param(v.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION), changes["title_on_sheet"])
        except Exception as e:
            if isinstance(e, ValueError):
                raise e
            raise ValueError("view '%s': Revit refused %s (%s)" % (v.Name, step, e))
    doc.Regenerate()

rows = []
warnings = []
for v in targets:
    after = snapshot(v)
    rows.append({"id": iid(v.Id), "name": v.Name, "before": before[iid(v.Id)], "after": after})
    if "crop" in changes and iid(v.Id) in crops and not v.CropBoxActive:
        warnings.append("view '%s': the crop box was set but cropping is off (crop.enabled true to use it)" % v.Name)
    if "scale" in changes and before[iid(v.Id)].get("scale") != after.get("scale"):
        on_sheets = [vp for vp in collect(Viewport) if iid(vp.ViewId) == iid(v.Id)]
        if on_sheets:
            # the viewport changes size on its sheet with the scale; its position and its title line do not follow
            warnings.append("view '%s' is on a sheet: its viewport changed size with the scale, check the sheet "
                            "(get_sheet_layout, arrange_viewports, set_viewport_properties for the title)" % v.Name)
result = {"views": rows, "changed": sorted(changes), "warnings": warnings}
