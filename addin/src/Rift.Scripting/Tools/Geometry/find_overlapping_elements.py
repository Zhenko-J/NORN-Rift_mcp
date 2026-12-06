# rift-tool: read
# Pairs of elements of one category that overlap: bounding boxes, or solids confirmed by Revit (rvt-mcp's
# find_overlapping_elements). inputs: category, view, tolerance_mm, method bounding_box | solids, limit, offset
CUM = 0.028316846592
MAX_SCOPE = 5000      # elements of the category without a view to narrow them
MAX_PAIRS = 5000      # pairs kept before stopping (the page is cut from these)
BUDGET_S = 60         # this tool has no budget_s argument: a fixed time budget keeps Revit responsive

cat = category(arg("category", required=True))
v = view(arg("view")) if arg("view") else None
tol_mm = float(arg("tolerance_mm", 1.0) or 0.0)
if tol_mm < 0:
    raise ValueError("tolerance_mm must be 0 or more")
method = str(arg("method", "bounding_box") or "bounding_box")
if method not in ("bounding_box", "solids"):
    raise ValueError("method is bounding_box or solids, not %r" % method)
tol = tol_mm / MM

col = (FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)).OfCategoryId(cat.Id)
items = []
for el in col.WhereElementIsNotElementType():
    bb = el.get_BoundingBox(None)
    if bb is not None:
        items.append((iid(el.Id), el, bb))
items.sort(key=lambda t: t[0])
if v is None and len(items) > MAX_SCOPE:
    raise ValueError("%d elements of '%s' in the model: pass view to narrow the search (at most %d without a view)"
                     % (len(items), cat.Name, MAX_SCOPE))
scope = List[ElementId]()
for _, el, _ in items:
    scope.Add(el.Id)
boxes = dict((i, bb) for i, _, bb in items)

opts = Options()
opts.DetailLevel = ViewDetailLevel.Fine
solid_cache = {}


def solids_of(el):
    key = iid(el.Id)
    if key not in solid_cache:
        out = []

        def walk(geo):
            if geo is None:
                return
            for g in geo:
                if isinstance(g, Solid) and g.Volume > 1e-9:
                    out.append(g)
                elif isinstance(g, GeometryInstance):
                    walk(g.GetInstanceGeometry())
        try:
            walk(el.get_Geometry(opts))
        except Exception:
            pass
        solid_cache[key] = out
    return solid_cache[key]


def world_box(solid):
    bb = solid.GetBoundingBox()
    t = bb.Transform
    cs = [t.OfPoint(XYZ(x, y, z)) for x in (bb.Min.X, bb.Max.X) for y in (bb.Min.Y, bb.Max.Y) for z in (bb.Min.Z, bb.Max.Z)]
    return (XYZ(min(c.X for c in cs), min(c.Y for c in cs), min(c.Z for c in cs)),
            XYZ(max(c.X for c in cs), max(c.Y for c in cs), max(c.Z for c in cs)))


def overlap(lo1, hi1, lo2, hi2):
    """Common box of two boxes and its smallest thickness (negative: the gap between them)."""
    lo = XYZ(max(lo1.X, lo2.X), max(lo1.Y, lo2.Y), max(lo1.Z, lo2.Z))
    hi = XYZ(min(hi1.X, hi2.X), min(hi1.Y, hi2.Y), min(hi1.Z, hi2.Z))
    return lo, hi, min(hi.X - lo.X, hi.Y - lo.Y, hi.Z - lo.Z)


def common_volume(sa, sb):
    """Volume and box of the intersection of two solid sets (BooleanOperationsUtils); None when Revit refuses one."""
    vol, lo, hi, failed = 0.0, None, None, False
    for s1 in sa:
        b1 = world_box(s1)
        for s2 in sb:
            b2 = world_box(s2)
            if overlap(b1[0], b1[1], b2[0], b2[1])[2] < 0:
                continue
            try:
                r = BooleanOperationsUtils.ExecuteBooleanOperation(s1, s2, BooleanOperationsType.Intersect)
            except Exception:
                failed = True
                continue
            if r is not None and r.Volume > 1e-9:
                vol += r.Volume
                rl, rh = world_box(r)
                lo = rl if lo is None else XYZ(min(lo.X, rl.X), min(lo.Y, rl.Y), min(lo.Z, rl.Z))
                hi = rh if hi is None else XYZ(max(hi.X, rh.X), max(hi.Y, rh.Y), max(hi.Z, rh.Z))
    return vol, lo, hi, failed


def related(a, b):
    try:
        if JoinGeometryUtils.AreElementsJoined(doc, a, b):
            return "joined"
    except Exception:
        pass
    for x, y in ((a, b), (b, a)):
        try:
            sc = x.SuperComponent
            if sc is not None and iid(sc.Id) == iid(y.Id):
                return "nested"
        except Exception:
            pass
    return None


b = Budget(BUDGET_S)
rows = []
skipped = {"joined": 0, "nested": 0, "no_solid": 0, "touching_only": 0}
boolean_failed = 0
checked = 0
n = len(items)
for k, (ia, ea, bba) in enumerate(items):
    if b.exhausted():
        break
    if len(rows) >= MAX_PAIRS:
        b.stopped = "max_pairs"
        break
    if k % 50 == 0:
        report_progress(int(100.0 * k / max(1, n)), "overlaps %d/%d" % (k, n))
    checked += 1
    grow = XYZ(tol, tol, tol)
    cands = FilteredElementCollector(doc, scope).WherePasses(BoundingBoxIntersectsFilter(Outline(bba.Min.Subtract(grow), bba.Max.Add(grow))))
    if method == "solids":
        sa = solids_of(ea)
        if not sa:
            skipped["no_solid"] += 1
            continue
        cands = cands.WherePasses(ElementIntersectsElementFilter(ea))
    try:
        cands = list(cands)
    except Exception:
        skipped["no_solid"] += 1
        continue
    for eb in cands:
        ib = iid(eb.Id)
        if ib <= ia:
            continue
        why = related(ea, eb)
        if why is not None:
            skipped[why] += 1
            continue
        bbb = boxes.get(ib) or eb.get_BoundingBox(None)
        lo, hi, depth = overlap(bba.Min, bba.Max, bbb.Min, bbb.Max)
        row = {"a": summary(ea), "b": summary(eb), "depth_mm": round(depth * MM, 1)}
        if method == "solids":
            sb = solids_of(eb)
            if not sb:
                skipped["no_solid"] += 1
                continue
            vol, slo, shi, failed = common_volume(sa, sb)
            if failed:
                boolean_failed += 1
            if vol <= 1e-9 and not failed:
                skipped["touching_only"] += 1
                continue
            row["volume_m3"] = round(vol * CUM, 6) if vol > 0 else None
            if slo is not None:
                lo, hi = slo, shi
                row["depth_mm"] = round(min(hi.X - lo.X, hi.Y - lo.Y, hi.Z - lo.Z) * MM, 1)
        row["overlap_min_mm"] = pt_mm(lo)
        row["overlap_max_mm"] = pt_mm(hi)
        rows.append(row)
state = b.state()
result = page(rows, key=lambda r: (r["a"]["id"], r["b"]["id"]), order="a_id,b_id", name="pairs")
result.update(state)
result.update({"category": cat.Name, "view": v.Name if v is not None else None, "method": method, "tolerance_mm": tol_mm,
               "elements": n, "checked": checked, "not_checked": n - checked, "skipped": skipped,
               "boolean_failed": boolean_failed, "budget_s": BUDGET_S,
               "method_detail": ("bounding boxes grown by tolerance_mm (depth_mm < 0: a gap within the tolerance)"
                                 if method == "bounding_box" else
                                 "bounding-box candidates confirmed by ElementIntersectsElementFilter, common volume by "
                                 "BooleanOperationsUtils.ExecuteBooleanOperation(Intersect)"),
               "excluded": "joined elements (JoinGeometryUtils) and nested components overlap by construction"})
