# rift-tool: write
# Move, rotate, mirror, pin or unpin elements, optionally as copies (no rvt-mcp counterpart). Answers before/after.
# inputs: element_ids, operation (move, rotate, mirror, pin, unpin), by_mm, angle_deg, center_mm, axis=z,
# mirror_from_mm, mirror_to_mm, copy
CAP = 200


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


def state(el):
    d = {"id": iid(el.Id), "pinned": bool(el.Pinned)}
    loc = el.Location
    if isinstance(loc, LocationPoint):
        d["point_mm"] = pt_mm(loc.Point)
        try:
            d["rotation_deg"] = round(math.degrees(loc.Rotation), 3)
        except Exception:
            pass
    elif isinstance(loc, LocationCurve):
        d["from_mm"] = pt_mm(loc.Curve.GetEndPoint(0))
        d["to_mm"] = pt_mm(loc.Curve.GetEndPoint(1))
    else:
        bb = el.get_BoundingBox(None)
        if bb is not None:
            d["bbox_min_mm"] = pt_mm(bb.Min)
            d["bbox_max_mm"] = pt_mm(bb.Max)
    return d


els = elements_of(arg("element_ids", required=True))
op = str(arg("operation", required=True))
if op not in ("move", "rotate", "mirror", "pin", "unpin"):
    raise ValueError("operation must be move, rotate, mirror, pin or unpin, not '%s'" % op)
copy = bool(arg("copy", False))
warnings = []
ids = id_list([iid(e.Id) for e in els])
vec = axis_line = plane = None
angle = None

if op == "move":
    by = arg("by_mm")
    if not by:
        raise ValueError("move needs by_mm [dx, dy, dz] mm")
    vec = pt(by)
    if vec.GetLength() < 1e-9:
        raise ValueError("by_mm is a zero translation")
elif op == "rotate":
    if arg("angle_deg") is None:
        raise ValueError("rotate needs angle_deg")
    angle = float(arg("angle_deg"))
    axis_name = str(arg("axis", "z") or "z")
    if axis_name not in ("x", "y", "z"):
        raise ValueError("axis must be x, y or z, not '%s'" % axis_name)
    if arg("center_mm"):
        center = pt(arg("center_mm"))
    else:
        boxes = [b for b in (e.get_BoundingBox(None) for e in els) if b is not None]
        if not boxes:
            raise ValueError("the elements have no geometry to take a centre from: pass center_mm")
        lo = XYZ(min(b.Min.X for b in boxes), min(b.Min.Y for b in boxes), min(b.Min.Z for b in boxes))
        hi = XYZ(max(b.Max.X for b in boxes), max(b.Max.Y for b in boxes), max(b.Max.Z for b in boxes))
        center = (lo + hi) / 2.0
    direction = {"x": XYZ.BasisX, "y": XYZ.BasisY, "z": XYZ.BasisZ}[axis_name]
    axis_line = Line.CreateUnbound(center, direction)
elif op == "mirror":
    a, b = arg("mirror_from_mm"), arg("mirror_to_mm")
    if not a or not b:
        raise ValueError("mirror needs mirror_from_mm and mirror_to_mm (two points of the vertical mirror plane)")
    pa, pb = pt(a), pt(b)
    d = XYZ(pb.X - pa.X, pb.Y - pa.Y, 0.0)
    if d.GetLength() < 1e-9:
        raise ValueError("mirror_from_mm and mirror_to_mm coincide in plan")
    plane = Plane.CreateByNormalAndOrigin(d.Normalize().CrossProduct(XYZ.BasisZ), pa)
    if not ElementTransformUtils.CanMirrorElements(doc, ids):
        raise ValueError("Revit cannot mirror these elements (some cannot be mirrored, or are hosted without their host)")
else:
    if copy:
        warnings.append("copy is ignored by %s" % op)
    copy = False

if op in ("move", "rotate", "mirror") and not copy:
    pinned = [iid(e.Id) for e in els if e.Pinned]
    if pinned:
        raise ValueError("elements %s are pinned: unpin them first (operation unpin) or pass copy" % pinned[:20])

before = [state(e) for e in els[:CAP]]
copies = []

with tx("transform_elements"):
    try:
        if op == "move":
            if copy:
                copies = list(ElementTransformUtils.CopyElements(doc, ids, vec))
            else:
                ElementTransformUtils.MoveElements(doc, ids, vec)
        elif op == "rotate":
            if copy:
                # to check in Revit: a copy in place (zero translation) then rotated, in one transaction
                made = ElementTransformUtils.CopyElements(doc, ids, XYZ.Zero)
                ElementTransformUtils.RotateElements(doc, made, axis_line, math.radians(angle))
                copies = list(made)
            else:
                ElementTransformUtils.RotateElements(doc, ids, axis_line, math.radians(angle))
        elif op == "mirror":
            made = ElementTransformUtils.MirrorElements(doc, ids, plane, copy)
            copies = list(made) if copy and made is not None else []
        else:
            for e in els:
                e.Pinned = (op == "pin")
        doc.Regenerate()
    except Exception as e:
        raise ValueError("Revit refused to %s these elements: %s" % (op, e))

after = dict((iid(e.Id), state(e)) for e in els[:CAP])
changes = [{"id": s["id"], "before": s, "after": after.get(s["id"])} for s in before]
copy_ids = [iid(i) for i in copies]
result = {"operation": op, "copy": copy, "elements": len(els), "changes": changes,
          "changes_truncated": len(els) > CAP, "created": listed(copy_ids),
          "angle_deg": angle, "warnings": warnings}
