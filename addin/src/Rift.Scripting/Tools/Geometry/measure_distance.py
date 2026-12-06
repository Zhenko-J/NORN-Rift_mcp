# rift-tool: read
# Shortest distance between two elements or points, in mm (rvt-mcp's measure_distance_between_elements).
# inputs: from_ref (element id or [x, y, z] mm), to_ref (idem), method geometry | bounding_box | location
MAX_POINTS = 600          # edge points sampled per element (geometry method)
MAX_PROJECTIONS = 150000  # point-on-face projections per direction
MAX_EDGE_PAIRS = 20000    # edge-edge closest-point computations


def resolve(ref, label):
    if isinstance(ref, (list, tuple)):
        return {"kind": "point", "point": pt(ref), "label": {"point_mm": [float(c) for c in ref]}}
    if is_id(ref):
        el = element(ref, label)
        return {"kind": "element", "element": el, "label": summary(el)}
    raise ValueError("%s is an element id or a point [x, y, z] in mm, not %r" % (label, ref))


a = resolve(arg("from_ref", required=True), "from_ref")
b = resolve(arg("to_ref", required=True), "to_ref")
method = str(arg("method", "geometry") or "geometry")
if method not in ("geometry", "bounding_box", "location"):
    raise ValueError("method is geometry, bounding_box or location, not %r" % method)
if a["kind"] == "element" and b["kind"] == "element" and iid(a["element"].Id) == iid(b["element"].Id):
    raise ValueError("from_ref and to_ref are the same element")

opts = Options()
opts.DetailLevel = ViewDetailLevel.Fine


def solids_of(el):
    out = []

    def walk(geo):
        if geo is None:
            return
        for g in geo:
            if isinstance(g, Solid) and g.Volume > 1e-9:
                out.append(g)
            elif isinstance(g, GeometryInstance):
                walk(g.GetInstanceGeometry())
    walk(el.get_Geometry(opts))
    if not out:
        raise ValueError("element %d has no solid geometry: use method bounding_box or location" % iid(el.Id))
    return out


def edge_curves(solids):
    return [e.AsCurve() for s in solids for e in s.Edges]


def sample_points(curves):
    pts_ = []
    for c in curves:
        for p in c.Tessellate():
            pts_.append(p)
    if len(pts_) > MAX_POINTS:
        step = len(pts_) / float(MAX_POINTS)
        return [pts_[int(i * step)] for i in range(MAX_POINTS)], True
    return pts_, False


def nearest_on_solids(p, faces, curves):
    """(distance, point) from p to the closest face or edge of solids; faces may miss (projection outside the face)."""
    best = (None, None)
    for f in faces:
        r = f.Project(p)
        if r is not None and (best[0] is None or r.Distance < best[0]):
            best = (r.Distance, r.XYZPoint)
    for c in curves:
        r = c.Project(p)
        if r is not None and (best[0] is None or r.Distance < best[0]):
            best = (r.Distance, r.XYZPoint)
    return best


def inside(el, p):
    """Whether point p lies inside the solids of el (a 1 mm cube at p intersects them)."""
    try:
        h = 0.5 / MM
        loop = curve_loop([XYZ(p.X - h, p.Y - h, p.Z - h), XYZ(p.X + h, p.Y - h, p.Z - h), XYZ(p.X + h, p.Y + h, p.Z - h),
                           XYZ(p.X - h, p.Y + h, p.Z - h)])
        loops = List[CurveLoop]()
        loops.Add(loop)
        cube = GeometryCreationUtilities.CreateExtrusionGeometry(loops, XYZ.BasisZ, 2 * h)
        ids = List[ElementId]()
        ids.Add(el.Id)
        return FilteredElementCollector(doc, ids).WherePasses(ElementIntersectsSolidFilter(cube)).GetElementCount() > 0
    except Exception:
        return None


def box(el):
    bb = el.get_BoundingBox(None)
    if bb is None:
        raise ValueError("element %d has no bounding box" % iid(el.Id))
    return bb.Min, bb.Max


def clamp(v, lo, hi):
    return max(lo, min(v, hi))


def box_gap(lo1, hi1, lo2, hi2):
    """Closest points of two axis-aligned boxes (equal when they overlap)."""
    pa, pb = [], []
    for k in ("X", "Y", "Z"):
        a1, b1, a2, b2 = getattr(lo1, k), getattr(hi1, k), getattr(lo2, k), getattr(hi2, k)
        if b1 < a2:
            pa.append(b1)
            pb.append(a2)
        elif b2 < a1:
            pa.append(a1)
            pb.append(b2)
        else:
            m = (max(a1, a2) + min(b1, b2)) / 2.0
            pa.append(m)
            pb.append(m)
    return XYZ(pa[0], pa[1], pa[2]), XYZ(pb[0], pb[1], pb[2])


def location_shape(el):
    loc = el.Location
    if isinstance(loc, LocationPoint):
        return ("point", loc.Point)
    if isinstance(loc, LocationCurve):
        return ("curve", loc.Curve)
    raise ValueError("element %d has no location point or curve: use method geometry or bounding_box" % iid(el.Id))


def curve_to_curve(c1, c2):
    best = (None, None, None)
    try:
        # to check in Revit: Curve.ComputeClosestPoints (2023+) out list returned as the call's value in IronPython
        res = c1.ComputeClosestPoints(c2, True, True, False)
        if isinstance(res, tuple):
            res = res[-1]
        for r in res:
            if best[0] is None or r.Distance < best[0]:
                best = (r.Distance, r.XYZPointOnFirstCurve, r.XYZPointOnSecondCurve)
        if best[0] is not None:
            return best, "closest points between curves"
    except Exception:
        pass
    for p in c1.Tessellate():
        r = c2.Project(p)
        if r is not None and (best[0] is None or r.Distance < best[0]):
            best = (r.Distance, p, r.XYZPoint)
    for p in c2.Tessellate():
        r = c1.Project(p)
        if r is not None and (best[0] is None or r.Distance < best[0]):
            best = (r.Distance, r.XYZPoint, p)
    return best, "tessellation points of each curve projected onto the other"


exact = True
notes = []
dist = pa = pb = None
if a["kind"] == "point" and b["kind"] == "point":
    pa, pb = a["point"], b["point"]
    dist = pa.DistanceTo(pb)
    detail = "between the two points"
elif method == "bounding_box":
    if a["kind"] == "point":
        lo, hi = box(b["element"])
        pa = a["point"]
        pb = XYZ(clamp(pa.X, lo.X, hi.X), clamp(pa.Y, lo.Y, hi.Y), clamp(pa.Z, lo.Z, hi.Z))
    elif b["kind"] == "point":
        lo, hi = box(a["element"])
        pb = b["point"]
        pa = XYZ(clamp(pb.X, lo.X, hi.X), clamp(pb.Y, lo.Y, hi.Y), clamp(pb.Z, lo.Z, hi.Z))
    else:
        lo1, hi1 = box(a["element"])
        lo2, hi2 = box(b["element"])
        pa, pb = box_gap(lo1, hi1, lo2, hi2)
    dist = pa.DistanceTo(pb)
    detail = "gap between model-axis bounding boxes (0 when they overlap)"
elif method == "location":
    sa = ("point", a["point"]) if a["kind"] == "point" else location_shape(a["element"])
    sb = ("point", b["point"]) if b["kind"] == "point" else location_shape(b["element"])
    if sa[0] == "point" and sb[0] == "point":
        pa, pb = sa[1], sb[1]
        dist = pa.DistanceTo(pb)
        detail = "between location points"
    elif sa[0] == "point":
        r = sb[1].Project(sa[1])
        pa, pb, dist = sa[1], r.XYZPoint, r.Distance
        detail = "location point projected onto the location curve"
    elif sb[0] == "point":
        r = sa[1].Project(sb[1])
        pa, pb, dist = r.XYZPoint, sb[1], r.Distance
        detail = "location point projected onto the location curve"
    else:
        (dist, pa, pb), detail = curve_to_curve(sa[1], sb[1])
        detail = "between location curves: " + detail
else:
    # geometry: solids of each element; a point inside a solid is at distance 0
    if a["kind"] == "point" or b["kind"] == "point":
        p = a["point"] if a["kind"] == "point" else b["point"]
        el = b["element"] if a["kind"] == "point" else a["element"]
        solids = solids_of(el)
        if inside(el, p):
            d0, q = 0.0, p
            notes.append("the point is inside the element's solids")
        else:
            faces = [f for s in solids for f in s.Faces]
            d0, q = nearest_on_solids(p, faces, edge_curves(solids))
        if d0 is None:
            raise ValueError("no face or edge of element %d could be reached from the point" % iid(el.Id))
        dist = d0
        pa, pb = (p, q) if a["kind"] == "point" else (q, p)
        detail = "point projected onto the faces and edges of the element's solids (Face.Project, Curve.Project)"
    else:
        ea, eb = a["element"], b["element"]
        sa, sb = solids_of(ea), solids_of(eb)
        touching = False
        try:
            ids = List[ElementId]()
            ids.Add(eb.Id)
            touching = FilteredElementCollector(doc, ids).WherePasses(ElementIntersectsElementFilter(ea)).GetElementCount() > 0
        except Exception:
            notes.append("intersection test failed; distance from sampled points only")
        if touching:
            dist = 0.0
            ca = sa[0].ComputeCentroid()
            pa = pb = ca
            detail = "the solids intersect (ElementIntersectsElementFilter): distance 0"
            notes.append("closest points are not computed for intersecting solids")
        else:
            fa = [f for s in sa for f in s.Faces]
            fb = [f for s in sb for f in s.Faces]
            ca, cb = edge_curves(sa), edge_curves(sb)
            best = (None, None, None)
            for src, faces, curves, forward in ((ca, fb, cb, True), (cb, fa, ca, False)):
                points, sampled = sample_points(src)
                if sampled:
                    exact = False
                if len(points) * max(1, len(faces)) > MAX_PROJECTIONS:
                    keep = max(1, MAX_PROJECTIONS // max(1, len(faces)))
                    step = len(points) / float(keep)
                    points = [points[int(i * step)] for i in range(keep)]
                    exact = False
                for p in points:
                    d0, q = nearest_on_solids(p, faces, curves)
                    if d0 is not None and (best[0] is None or d0 < best[0]):
                        best = (d0, p, q) if forward else (d0, q, p)
            if len(ca) * len(cb) <= MAX_EDGE_PAIRS:
                for c1 in ca:
                    for c2 in cb:
                        try:
                            res = c1.ComputeClosestPoints(c2, True, True, False)
                            if isinstance(res, tuple):
                                res = res[-1]
                            for r in res:
                                if best[0] is None or r.Distance < best[0]:
                                    best = (r.Distance, r.XYZPointOnFirstCurve, r.XYZPointOnSecondCurve)
                        except Exception:
                            break
            else:
                exact = False
                notes.append("edge-to-edge pairs skipped (more than %d)" % MAX_EDGE_PAIRS)
            if best[0] is None:
                raise ValueError("no distance could be measured between the solids: use method bounding_box")
            dist, pa, pb = best
            detail = ("edge points of each element's solids projected onto the other's faces and edges, plus edge-to-edge "
                      "closest points; an upper bound when sampled")
result = {"from": a["label"], "to": b["label"], "method": method, "method_detail": detail,
          "distance_mm": round(dist * MM, 1), "exact": exact,
          "closest_points_mm": [pt_mm(pa), pt_mm(pb)] if pa is not None and pb is not None else None,
          "delta_mm": [round((pb.X - pa.X) * MM, 1), round((pb.Y - pa.Y) * MM, 1), round((pb.Z - pa.Z) * MM, 1)]
          if pa is not None and pb is not None else None, "notes": notes}
