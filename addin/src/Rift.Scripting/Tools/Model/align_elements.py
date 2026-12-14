# rift-tool: write
# Align elements in plan to a straight reference (grid, reference plane, wall, line, beam, or two points): each element
# moves perpendicular to the reference so that its centre line, one of its faces or its box edge lies on it; with lock,
# Revit's alignment constraint is added in a plan view (NewAlignment) between the reference and the element's
# reference (M8, ADR-043). inputs: element_ids, reference, reference_mm, reference_face=location, align_by=center, wall_face=exterior,
# lock=false, view. A lock that Revit cannot make (no reference to lock to, an element origin off its centre plane) leaves the
# element moved without the lock and says so in warnings.
CAP = 200
BY = ("center", "near_edge", "far_edge", "wall_face")


def line_of(el):
    """A straight line of a reference element, in plan."""
    if isinstance(el, Grid):
        c = el.Curve
    elif isinstance(el, ReferencePlane):
        c = Line.CreateBound(el.BubbleEnd, el.FreeEnd)
    elif isinstance(el, CurveElement):
        c = el.GeometryCurve
    elif isinstance(el.Location, LocationCurve):
        c = el.Location.Curve
    else:
        c = None
    if not isinstance(c, Line):
        raise ValueError("reference %d (%s) is not a straight grid, reference plane, wall, line or beam"
                         % (iid(el.Id), cat_name(el)))
    return c


def geometry_line_ref(el, v):
    """The reference of the (possibly hidden) line in an element's view geometry: grid axis, wall location line."""
    o = Options()
    o.ComputeReferences = True
    o.IncludeNonVisibleObjects = True
    o.View = v
    geo = el.get_Geometry(o)
    if geo is None:
        return None
    for g in geo:
        if isinstance(g, Line) and g.Reference is not None:
            return g.Reference
    return None


def wall_face_ref(w, side):
    refs = HostObjectUtils.GetSideFaces(w, ShellLayerType.Exterior if side == "exterior" else ShellLayerType.Interior)
    return refs[0] if refs is not None and refs.Count else None


def datum_ref(el, v):
    if isinstance(el, ReferencePlane):
        return el.GetReference()
    if isinstance(el, Grid):
        return geometry_line_ref(el, v)
    if isinstance(el, Wall):
        return geometry_line_ref(el, v)
    if isinstance(el, CurveElement):
        return el.GeometryCurve.Reference
    return None


def element_ref(el, v, normal):
    """The element's reference that is parallel to the reference line, for the lock."""
    if isinstance(el, Wall):
        if by == "wall_face":
            return wall_face_ref(el, wall_face)
        return geometry_line_ref(el, v)
    if isinstance(el, FamilyInstance):
        along_hand = abs(el.HandOrientation.DotProduct(normal)) >= abs(el.FacingOrientation.DotProduct(normal))
        kind = FamilyInstanceReferenceType.CenterLeftRight if along_hand else FamilyInstanceReferenceType.CenterFrontBack
        refs = el.GetReferences(kind)
        return refs[0] if refs is not None and refs.Count else None
    if isinstance(el, (Grid, ReferencePlane, CurveElement)):
        return datum_ref(el, v)
    return None


def anchor_offset(el, n, o):
    """Signed distance (feet) along the normal n from the reference line through o to the element's chosen anchor."""
    if isinstance(el, Wall) and by == "wall_face":
        r = wall_face_ref(el, wall_face)
        face = el.GetGeometryObjectFromReference(r) if r is not None else None
        if not isinstance(face, PlanarFace):
            raise ValueError("wall %d has no planar %s face" % (iid(el.Id), wall_face))
        if abs(face.FaceNormal.DotProduct(n)) < 0.999:
            raise ValueError("wall %d is not parallel to the reference" % iid(el.Id))
        return face.Origin.Subtract(o).DotProduct(n)
    if by == "center":
        loc = el.Location
        if isinstance(loc, LocationPoint):
            return loc.Point.Subtract(o).DotProduct(n)
        if isinstance(loc, LocationCurve) and isinstance(loc.Curve, Line):
            c = loc.Curve
            if abs(c.Direction.DotProduct(n)) > 1e-3:
                raise ValueError("element %d is not parallel to the reference" % iid(el.Id))
            return c.Evaluate(0.5, True).Subtract(o).DotProduct(n)
        if isinstance(el, Grid) and isinstance(el.Curve, Line):
            return el.Curve.Evaluate(0.5, True).Subtract(o).DotProduct(n)
        if isinstance(el, ReferencePlane):
            return el.BubbleEnd.Subtract(o).DotProduct(n)
    bb = el.get_BoundingBox(None)
    if bb is None:
        raise ValueError("element %d has no location nor bounding box to align" % iid(el.Id))
    values = []
    for x in (bb.Min.X, bb.Max.X):
        for y in (bb.Min.Y, bb.Max.Y):
            values.append(XYZ(x, y, o.Z).Subtract(o).DotProduct(n))
    if by == "center":
        return (min(values) + max(values)) / 2.0
    near = min(values, key=lambda d: abs(d))
    far = max(values, key=lambda d: abs(d))
    return near if by == "near_edge" else far


els = elements_of(arg("element_ids", required=True))
by = str(arg("align_by", "center") or "center")
if by not in BY:
    raise ValueError("align_by must be %s, not '%s'" % (", ".join(BY), by))
wall_face = str(arg("wall_face", "exterior") or "exterior")
if wall_face not in ("exterior", "interior"):
    raise ValueError("wall_face must be exterior or interior, not '%s'" % wall_face)
lock = bool(arg("lock", False))
reference_face = str(arg("reference_face", "location") or "location")
if reference_face not in ("location", "exterior", "interior"):
    raise ValueError("reference_face must be location, exterior or interior, not '%s'" % reference_face)
warnings = []
ref_face_ref = None
ref_el = None
if arg("reference") is not None and arg("reference") != "":
    if arg("reference_mm"):
        raise ValueError("pass reference or reference_mm, not both")
    ref_el = element(arg("reference"), "reference")
    rl = line_of(ref_el)
    o, d = rl.GetEndPoint(0), rl.Direction
    if reference_face != "location":
        if not isinstance(ref_el, Wall):
            raise ValueError("reference_face is for a wall reference; reference %d is a %s" % (iid(ref_el.Id), cat_name(ref_el)))
        ref_face_ref = wall_face_ref(ref_el, reference_face)
        ref_face = ref_el.GetGeometryObjectFromReference(ref_face_ref) if ref_face_ref is not None else None
        if not isinstance(ref_face, PlanarFace):
            raise ValueError("wall %d has no planar %s face" % (iid(ref_el.Id), reference_face))
        o = ref_face.Origin
elif arg("reference_mm"):
    rp = list(arg("reference_mm"))
    if len(rp) != 2:
        raise ValueError("reference_mm is two points [[x, y], [x, y]] mm")
    a, b = pt(rp[0]), pt(rp[1])
    d = XYZ(b.X - a.X, b.Y - a.Y, 0.0)
    if d.GetLength() < 1e-9:
        raise ValueError("the two points of reference_mm coincide in plan")
    o, d = a, d.Normalize()
    if lock:
        raise ValueError("lock needs a reference element (two points give no Revit reference)")
else:
    raise ValueError("pass reference (a grid, reference plane, wall, line or beam) or reference_mm")
if reference_face != "location" and ref_el is None:
    raise ValueError("reference_face needs a wall given as reference")
n = XYZ(-d.Y, d.X, 0.0)
if n.GetLength() < 1e-9:
    raise ValueError("the reference is vertical: alignment works in plan")
n = n.Normalize()
if by == "wall_face" and not all(isinstance(e, Wall) for e in els):
    raise ValueError("align_by wall_face is for walls only")
if ref_el is not None and any(iid(e.Id) == iid(ref_el.Id) for e in els):
    raise ValueError("the reference is among the elements to align")
pinned = [iid(e.Id) for e in els if e.Pinned]
if pinned:
    raise ValueError("elements %s are pinned: unpin them first" % pinned[:20])

v = None
ref_reference = None
if lock:
    v = require_document_view(arg("view"))
    if not isinstance(v, ViewPlan):
        raise ValueError("lock draws the alignment in a plan view; view '%s' is a %s" % (v.Name, v.ViewType))
    ref_reference = ref_face_ref if ref_face_ref is not None else datum_ref(ref_el, v)
    if ref_reference is None:
        # a wall's centreline is not a referenceable line in its view geometry (R15): move without the lock
        warnings.append("reference %d (%s) gives no Revit reference to lock to%s: the elements are moved without a lock"
                        % (iid(ref_el.Id), cat_name(ref_el),
                           " (pass reference_face exterior or interior to lock to a wall face)" if isinstance(ref_el, Wall) else ""))
        lock = False

moves = []
for el in els:
    dist = anchor_offset(el, n, o)
    moves.append((el, n.Multiply(-dist), dist))
locks = []
if lock:
    for el, _, _ in moves:
        r = element_ref(el, v, n)
        if r is None:
            warnings.append("element %d (%s) gives no reference to lock (a wall locks by its face: align_by wall_face): "
                            "moved without a lock" % (iid(el.Id), cat_name(el)))
            continue
        locks.append((el, r))

made = []
with tx("align_elements"):
    for el, vec, dist in moves:
        if abs(dist) * MM > 0.01:
            ElementTransformUtils.MoveElement(doc, el.Id, vec)
    doc.Regenerate()
    for el, r in locks:
        sub = SubTransaction(doc)
        sub.Start()
        try:
            made.append(doc.Create.NewAlignment(v, ref_reference, r))
            sub.Commit()
        except Exception as e:
            if sub.HasStarted() and not sub.HasEnded():
                sub.RollBack()
            # e.g. a family whose origin is not on its centre plane (R16): the element stays moved, unlocked
            warnings.append("Revit refused to lock element %d to the reference, it is moved without a lock: %s"
                            % (iid(el.Id), getattr(e, "Message", e)))

rows = [{"id": iid(el.Id), "category": cat_name(el), "moved_mm": round(-dist * MM, 1)} for el, _, dist in moves[:CAP]]
result = {"reference": iid(ref_el.Id) if ref_el is not None else None, "align_by": by, "elements": rows,
          "elements_truncated": len(moves) > CAP, "locked": listed([iid(m.Id) for m in made if m is not None]),
          "normal": [round(n.X, 4), round(n.Y, 4)], "warnings": warnings}
