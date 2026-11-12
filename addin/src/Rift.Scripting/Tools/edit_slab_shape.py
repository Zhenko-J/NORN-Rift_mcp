# rift-tool: write
# Shape-edit a floor, a roof or a toposolid by points (SlabShapeEditor, M8 modelling): add points with an offset, set the
# offset of existing points (the nearest vertex to each [x, y]), draw split lines between two points, or reset the shape.
# inputs: element, operation, points_mm ([x, y, offset_mm]), lines_mm, tolerance_mm
OPERATIONS = ("add_points", "set_offsets", "add_split_lines", "reset")
el = element(arg("element", required=True), "element")
if not isinstance(el, (Floor, RoofBase, Toposolid)):
    raise ValueError("element %d is a %s: shape editing takes a floor, a roof or a toposolid" % (iid(el.Id), cat_name(el)))
editor = el.GetSlabShapeEditor()
if editor is None:
    raise ValueError("element %d cannot be shape-edited (a sloped or sketched roof may not allow it)" % iid(el.Id))
operation = str(arg("operation", required=True))
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s, not '%s'" % (", ".join(OPERATIONS), operation))
tolerance = float(arg("tolerance_mm", 50.0) or 50.0) / MM
bb = el.get_BoundingBox(None)
top_z = bb.Max.Z if bb is not None else 0.0
targets = []
segments = []
if operation in ("add_points", "set_offsets"):
    raw = arg("points_mm", required=True)
    if len(raw) > 2000:
        raise ValueError("%d points: at most 2000 per call" % len(raw))
    for i, v in enumerate(raw):
        v = list(v)
        if len(v) != 3:
            raise ValueError("point %d is [x, y, offset_mm], not %r" % (i + 1, v))
        targets.append((XYZ(float(v[0]) / MM, float(v[1]) / MM, top_z), float(v[2]) / MM))
elif operation == "add_split_lines":
    raw = arg("lines_mm", required=True)
    if len(raw) > 500:
        raise ValueError("%d split lines: at most 500 per call" % len(raw))
    for i, seg in enumerate(raw):
        if len(seg) != 2:
            raise ValueError("split line %d is [[x, y], [x, y]] mm, not %r" % (i + 1, seg))
        a, b = pt(seg[0]), pt(seg[1])
        segments.append((XYZ(a.X, a.Y, top_z), XYZ(b.X, b.Y, top_z)))


def plan_distance(p, q):
    return math.hypot(p.X - q.X, p.Y - q.Y)


def nearest_vertex(p):
    best, best_d = None, None
    for v in editor.SlabShapeVertices:
        d = plan_distance(v.Position, p)
        if best_d is None or d < best_d:
            best, best_d = v, d
    return best if best_d is not None and best_d <= tolerance else None


def vertex_at(p, added):
    v = nearest_vertex(p)
    if v is None:
        v = editor.AddPoint(p)
        added.append(pt_mm(v.Position))
    return v


warnings = []
added = []
moved = []
creases = 0
with tx("edit_slab_shape"):
    if not editor.IsEnabled:
        editor.Enable()
    if operation == "reset":
        editor.ResetSlabShape()
    elif operation == "add_points":
        for p, off in targets:
            v = editor.AddPoint(p)
            if v is None:
                warnings.append("no point added at %s (outside the boundary?)" % pt_mm(p)[:2])
                continue
            if abs(off) > 1e-9:
                editor.ModifySubElement(v, off)
            added.append(pt_mm(p)[:2] + [round(off * MM, 1)])
    elif operation == "set_offsets":
        for p, off in targets:
            v = nearest_vertex(p)
            if v is None:
                warnings.append("no vertex within %s mm of %s" % (round(tolerance * MM, 1), pt_mm(p)[:2]))
                continue
            editor.ModifySubElement(v, off)
            moved.append(pt_mm(v.Position)[:2] + [round(off * MM, 1)])
    else:
        for a, b in segments:
            va = vertex_at(a, added)
            vb = vertex_at(b, added)
            made = editor.AddSplitLine(va, vb)
            creases += len(made) if made is not None else 0
    doc.Regenerate()

result = {"element": iid(el.Id), "category": cat_name(el), "operation": operation, "points_added": added[:200],
          "vertices_moved": moved[:200], "split_lines": creases, "warnings": warnings[:50],
          "vertices": editor.SlabShapeVertices.Size, "creases": editor.SlabShapeCreases.Size}
