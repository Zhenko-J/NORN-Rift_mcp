# rift-tool: write
# A 3D view's orientation (a named direction, or eye, target and up in mm: a perspective camera too), its section box
# (around elements with a margin, from a box in mm, on or off) and its lock (save the orientation and lock, or unlock);
# only the keys passed change (M8, ADR-043). inputs: view, orientation, eye_mm, target_mm, up, section_box, lock
NAMED = {
    "top": (XYZ(0, 0, -1), XYZ(0, 1, 0)), "bottom": (XYZ(0, 0, 1), XYZ(0, 1, 0)),
    "front": (XYZ(0, 1, 0), XYZ(0, 0, 1)), "back": (XYZ(0, -1, 0), XYZ(0, 0, 1)),
    "left": (XYZ(1, 0, 0), XYZ(0, 0, 1)), "right": (XYZ(-1, 0, 0), XYZ(0, 0, 1)),
    "iso_sw": (XYZ(1, 1, -1), None), "iso_se": (XYZ(-1, 1, -1), None),
    "iso_ne": (XYZ(-1, -1, -1), None), "iso_nw": (XYZ(1, -1, -1), None),
}

v = view(arg("view"))
if not isinstance(v, View3D) or v.IsTemplate:
    raise ValueError("view '%s' is not a 3D view" % v.Name)
named = arg("orientation")
eye, target = arg("eye_mm"), arg("target_mm")
if named is not None and named not in NAMED:
    raise ValueError("orientation must be %s, not '%s'" % (", ".join(sorted(NAMED)), named))
if named is not None and (eye or target):
    raise ValueError("pass orientation or eye_mm/target_mm, not both")
if bool(eye) != bool(target):
    raise ValueError("eye_mm and target_mm go together")
box_spec = arg("section_box")
lock = arg("lock")
if named is None and not eye and box_spec is None and lock is None:
    raise ValueError("nothing to change: pass orientation, eye_mm/target_mm, section_box or lock")
if v.IsLocked and (named is not None or eye) and lock is not False:
    raise ValueError("view '%s' is locked: pass lock false to unlock it before turning it" % v.Name)
t = governing_template(v)
if box_spec is not None and template_controls(t, BuiltInParameter.VIEWER_MODEL_CLIP_BOX_ACTIVE):
    raise ValueError("view '%s': the section box is controlled by its template '%s'" % (v.Name, t.Name))


def up_for(forward, up):
    """An up direction perpendicular to forward: the given one, else the world Z projected."""
    up = up if up is not None else XYZ.BasisZ
    side = forward.CrossProduct(up)
    if side.GetLength() < 1e-9:
        side = forward.CrossProduct(XYZ.BasisY)
    return side.CrossProduct(forward).Normalize()


orientation = None
if named is not None or eye:
    current = v.GetOrientation()
    if named is not None:
        forward, up = NAMED[named]
        forward = forward.Normalize()
        bb = None
        try:
            bb = v.GetSectionBox() if v.IsSectionBoxActive else None
        except Exception:
            bb = None
        center = bb.Transform.OfPoint(bb.Min.Add(bb.Max).Multiply(0.5)) if bb is not None else None
        if center is None:
            center = current.EyePosition.Add(current.ForwardDirection.Multiply(30.0))
        eye_pt = center.Subtract(forward.Multiply(100.0))
    else:
        eye_pt, target_pt = pt(eye), pt(target)
        d = target_pt.Subtract(eye_pt)
        if d.GetLength() * MM < 1.0:
            raise ValueError("eye_mm and target_mm coincide")
        forward = d.Normalize()
        up_arg = arg("up")
        up = pt(up_arg).Normalize() if up_arg else None
    orientation = ViewOrientation3D(eye_pt, up_for(forward, up), forward)

box = None
box_mode = None
if box_spec is not None:
    if not isinstance(box_spec, dict) or "mode" not in box_spec:
        raise ValueError("section_box is {mode: off|on|elements|box, element_ids, margin_mm, min_mm, max_mm}")
    box_mode = box_spec["mode"]
    if box_mode not in ("off", "on", "elements", "box"):
        raise ValueError("section_box mode must be off, on, elements or box, not '%s'" % box_mode)
    margin = float(box_spec.get("margin_mm", 300.0 if box_mode == "elements" else 0.0) or 0.0) / MM
    lo = hi = None
    if box_mode == "elements":
        ids = box_spec.get("element_ids") or []
        if not ids:
            raise ValueError("section_box elements needs element_ids")
        for r in ids:
            bb = element(r).get_BoundingBox(None)
            if bb is None:
                continue
            for x in (bb.Min.X, bb.Max.X):
                for y in (bb.Min.Y, bb.Max.Y):
                    for z in (bb.Min.Z, bb.Max.Z):
                        q = bb.Transform.OfPoint(XYZ(x, y, z))
                        lo = q if lo is None else XYZ(min(lo.X, q.X), min(lo.Y, q.Y), min(lo.Z, q.Z))
                        hi = q if hi is None else XYZ(max(hi.X, q.X), max(hi.Y, q.Y), max(hi.Z, q.Z))
        if lo is None:
            raise ValueError("none of element_ids has a bounding box")
    elif box_mode == "box":
        if "min_mm" not in box_spec or "max_mm" not in box_spec:
            raise ValueError("section_box box needs min_mm and max_mm [x, y, z]")
        a, b = pt(box_spec["min_mm"]), pt(box_spec["max_mm"])
        lo = XYZ(min(a.X, b.X), min(a.Y, b.Y), min(a.Z, b.Z))
        hi = XYZ(max(a.X, b.X), max(a.Y, b.Y), max(a.Z, b.Z))
    if lo is not None:
        lo = lo.Subtract(XYZ(margin, margin, margin))
        hi = hi.Add(XYZ(margin, margin, margin))
        if min(hi.X - lo.X, hi.Y - lo.Y, hi.Z - lo.Z) * MM < 1.0:
            raise ValueError("the section box would be flat")
        box = BoundingBoxXYZ()
        box.Min = lo
        box.Max = hi
if lock is True and not v.CanSaveOrientation():
    raise ValueError("view '%s' cannot save its orientation (a perspective or a view that cannot be locked)" % v.Name)


def state():
    o = v.GetOrientation()
    d = {"eye_mm": pt_mm(o.EyePosition), "forward": [round(o.ForwardDirection.X, 4), round(o.ForwardDirection.Y, 4),
                                                     round(o.ForwardDirection.Z, 4)],
         "up": [round(o.UpDirection.X, 4), round(o.UpDirection.Y, 4), round(o.UpDirection.Z, 4)],
         "perspective": bool(v.IsPerspective), "locked": bool(v.IsLocked), "section_box": bool(v.IsSectionBoxActive)}
    if v.IsSectionBoxActive:
        sb = v.GetSectionBox()
        d["section_box_min_mm"] = pt_mm(sb.Transform.OfPoint(sb.Min))
        d["section_box_max_mm"] = pt_mm(sb.Transform.OfPoint(sb.Max))
    return d


before = state()
with tx("set_3d_view"):
    try:
        if lock is False and v.IsLocked:
            v.Unlock()
        if orientation is not None:
            v.SetOrientation(orientation)
        if box_mode == "off":
            v.IsSectionBoxActive = False
        elif box_mode == "on":
            v.IsSectionBoxActive = True
        elif box is not None:
            v.SetSectionBox(box)
            v.IsSectionBoxActive = True
        if lock is True:
            v.SaveOrientationAndLock()
    except Exception as e:
        raise ValueError("view '%s': Revit refused the change (%s)" % (v.Name, e))
    doc.Regenerate()

result = {"view": v.Name, "id": iid(v.Id), "before": before, "after": state(),
          "orientation": named or ("camera" if eye else None), "section_box": box_mode, "lock": lock}
