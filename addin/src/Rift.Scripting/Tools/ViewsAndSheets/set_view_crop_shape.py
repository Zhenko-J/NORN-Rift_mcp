# rift-tool: write
# A view's crop region beyond the rectangle set_view_properties gives: a non-rectangular crop shape (a closed polygon)
# or back to a rectangle, the annotation crop (on or off, offsets on paper in mm), and the scope box that drives the
# crop (or none); only the keys passed change, a key the view template controls is refused (M8, ADR-043). Polygon
# points are model [x, y] mm in a plan, [right, up] mm from the view origin in a section or elevation.
# inputs: view, shape_mm, reset_shape=false, annotation_crop {enabled, left_mm, right_mm, top_mm, bottom_mm}, scope_box
# A shape on a view whose crop is inactive switches the crop on first (Revit takes a shape only from an active crop): the
# result says crop_activated.
v = view(arg("view"))
if v.IsTemplate or isinstance(v, (ViewSheet, ViewSchedule, ViewDrafting)) or v.ViewType == ViewType.Legend:
    raise ValueError("view '%s' (%s) has no crop region" % (v.Name, v.ViewType))
shape = arg("shape_mm")
reset = bool(arg("reset_shape", False))
if shape and reset:
    raise ValueError("pass shape_mm or reset_shape, not both")
ann = arg("annotation_crop")
scope_ref = arg("scope_box")
if not shape and not reset and ann is None and scope_ref is None:
    raise ValueError("nothing to change: pass shape_mm, reset_shape, annotation_crop or scope_box")
mgr = v.GetCropRegionShapeManager()
t = governing_template(v)
if (shape or reset) and template_controls(t, BuiltInParameter.VIEWER_CROP_REGION):
    raise ValueError("view '%s': the crop region is controlled by its template '%s'" % (v.Name, t.Name))
flat_view = isinstance(v, ViewPlan) or abs(v.ViewDirection.Z) > 0.999
z0 = None
if flat_view:
    # the plane of the current crop shape (to check in Revit: the elevation Revit expects for a plan's crop curves)
    try:
        current = mgr.GetCropShape()
        for c in (current[0] if current is not None and current.Count else []):
            z0 = c.GetEndPoint(0).Z
            break
    except Exception:
        z0 = None
    if z0 is None:
        z0 = v.CropBox.Transform.OfPoint(v.CropBox.Max).Z


def view_point(value):
    value = list(value)
    if len(value) == 3:
        return pt(value)
    if len(value) != 2:
        raise ValueError("a point is [x, y] or [x, y, z] mm, not %r" % (value,))
    if flat_view:
        return XYZ(float(value[0]) / MM, float(value[1]) / MM, z0)
    return v.Origin.Add(v.RightDirection.Multiply(float(value[0]) / MM)).Add(v.UpDirection.Multiply(float(value[1]) / MM))


loop = None
if shape:
    # An inactive crop cannot take a shape (CanHaveShape is false until the crop is active): that is tested in the
    # transaction, after the crop is switched on. Only a view whose crop is already active is refused here.
    if not mgr.CanHaveShape and v.CropBoxActive:
        raise ValueError("view '%s' (%s) cannot have a non-rectangular crop (its crop is already active)"
                         % (v.Name, v.ViewType))
    if len(shape) > 500:
        raise ValueError("at most 500 points in a crop shape")
    loop = curve_loop([view_point(p) for p in shape])
    if v.CropBoxActive and not mgr.IsCropRegionShapeValid(loop):
        raise ValueError("Revit finds this crop shape invalid (it must be closed, not self-intersecting, in the view plane)")
if reset and not mgr.ShapeSet:
    raise ValueError("view '%s' already has a rectangular crop" % v.Name)
offsets = {}
ann_enabled = None
if ann is not None:
    if not isinstance(ann, dict) or not ann:
        raise ValueError("annotation_crop is {enabled, left_mm, right_mm, top_mm, bottom_mm}")
    unknown = [k for k in ann if k not in ("enabled", "left_mm", "right_mm", "top_mm", "bottom_mm")]
    if unknown:
        raise ValueError("annotation_crop: unknown keys %s" % unknown)
    if not mgr.CanHaveAnnotationCrop:
        raise ValueError("view '%s' cannot have an annotation crop" % v.Name)
    ann_enabled = ann.get("enabled")
    for k in ("left_mm", "right_mm", "top_mm", "bottom_mm"):
        if ann.get(k) is not None:
            if float(ann[k]) < 0:
                raise ValueError("annotation_crop %s cannot be negative" % k)
            offsets[k] = float(ann[k]) / MM
scope = None
if scope_ref is not None:
    if template_controls(t, BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP):
        raise ValueError("view '%s': the scope box is controlled by its template '%s'" % (v.Name, t.Name))
    p = v.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
    if p is None or p.IsReadOnly:
        raise ValueError("view '%s' takes no scope box" % v.Name)
    if scope_ref == "none":
        scope = ElementId.InvalidElementId
    else:
        boxes = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType()
        scope = find_one(boxes, scope_ref, "scope box").Id
    if shape:
        raise ValueError("a scope box drives a rectangular crop: pass shape_mm or scope_box, not both")


def state():
    d = {"crop_active": bool(v.CropBoxActive), "shape_set": bool(mgr.ShapeSet)}
    try:
        loops = mgr.GetCropShape()
        if loops is not None and loops.Count:
            d["shape_mm"] = [pt_mm(c.GetEndPoint(0)) for c in loops[0]][:500]
    except Exception:
        pass
    p = v.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE)
    d["annotation_crop"] = bool(p.AsInteger()) if p is not None else None
    if mgr.CanHaveAnnotationCrop:
        d["annotation_offsets_mm"] = {"left": round(mgr.LeftAnnotationCropOffset * MM, 1),
                                      "right": round(mgr.RightAnnotationCropOffset * MM, 1),
                                      "top": round(mgr.TopAnnotationCropOffset * MM, 1),
                                      "bottom": round(mgr.BottomAnnotationCropOffset * MM, 1)}
    sp = v.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
    sid = sp.AsElementId() if sp is not None else None
    d["scope_box"] = name_of(doc.GetElement(sid)) if sid is not None and iid(sid) > 0 else None
    return d


before = state()
crop_activated = False
with tx("set_view_crop_shape"):
    if loop is not None and not v.CropBoxActive:
        v.CropBoxActive = True
        doc.Regenerate()
        crop_activated = True
        mgr = v.GetCropRegionShapeManager()
        if not mgr.CanHaveShape:
            raise ValueError("view '%s' (%s) cannot have a non-rectangular crop, even with its crop active; nothing was "
                             "changed" % (v.Name, v.ViewType))
        if not mgr.IsCropRegionShapeValid(loop):
            raise ValueError("Revit finds this crop shape invalid (it must be closed, not self-intersecting, in the view "
                             "plane)")
    try:
        if scope is not None:
            v.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP).Set(scope)
        if loop is not None:
            if not v.CropBoxActive:
                v.CropBoxActive = True
            mgr.SetCropShape(loop)
        if reset:
            mgr.RemoveCropRegionShape()
        if ann_enabled is not None:
            v.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE).Set(1 if ann_enabled else 0)
        if "left_mm" in offsets:
            mgr.LeftAnnotationCropOffset = offsets["left_mm"]
        if "right_mm" in offsets:
            mgr.RightAnnotationCropOffset = offsets["right_mm"]
        if "top_mm" in offsets:
            mgr.TopAnnotationCropOffset = offsets["top_mm"]
        if "bottom_mm" in offsets:
            mgr.BottomAnnotationCropOffset = offsets["bottom_mm"]
    except Exception as e:
        raise ValueError("view '%s': Revit refused the change (%s)" % (v.Name, e))
    doc.Regenerate()

result = {"view": v.Name, "id": iid(v.Id), "crop_activated": crop_activated, "before": before, "after": state()}
