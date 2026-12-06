# rift-tool: read
# Clashes between two sets of elements: box pre-filter, then solid intersection confirmed by Revit with its common volume
# (rvt-mcp's clash_detection). inputs: category_a, category_b, view, element_ids_a, element_ids_b, tolerance_mm,
# method solids | bounding_box, budget_s, limit, offset
CUM = 0.028316846592
MAX_PAIRS = 5000          # clashes kept before stopping (the page is cut from these)
MAX_NOT_CHECKED_LISTED = 200

cat_a = category(arg("category_a", required=True))
cat_b = category(arg("category_b", required=True))
v = view(arg("view")) if arg("view") else None
ids_a_in = arg("element_ids_a") or []
ids_b_in = arg("element_ids_b") or []
if v is None and not ids_a_in and not ids_b_in:
    raise ValueError("a clash search needs a scope: pass view, element_ids_a or element_ids_b (all against all is refused)")
tol_mm = float(arg("tolerance_mm", 0.0) or 0.0)
if tol_mm < 0:
    raise ValueError("tolerance_mm must be 0 or more")
method = str(arg("method", "solids") or "solids")
if method not in ("solids", "bounding_box"):
    raise ValueError("method is solids or bounding_box, not %r" % method)
b = Budget(arg("budget_s", 30))
tol = tol_mm / MM


def side(cat, ids_in, label):
    visible = None
    if v is not None:
        visible = set(iid(i) for i in FilteredElementCollector(doc, v.Id).OfCategoryId(cat.Id).WhereElementIsNotElementType().ToElementIds())
    if ids_in:
        out = []
        for i in ids_in:
            el = element(i, label)
            if el.Category is None or iid(el.Category.Id) != iid(cat.Id):
                raise ValueError("%s %s is not a '%s' element" % (label, i, cat.Name))
            if visible is None or iid(el.Id) in visible:
                out.append(el)
    else:
        col = (FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)).OfCategoryId(cat.Id)
        out = list(col.WhereElementIsNotElementType())
    return sorted([e for e in out if e.get_BoundingBox(None) is not None], key=lambda e: iid(e.Id))


set_a = side(cat_a, ids_a_in, "element_ids_a")
set_b = side(cat_b, ids_b_in, "element_ids_b")
scope_b = List[ElementId]()
for e in set_b:
    scope_b.Add(e.Id)
same_sets = iid(cat_a.Id) == iid(cat_b.Id)
a_ids = set(iid(e.Id) for e in set_a)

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
    lo = XYZ(max(lo1.X, lo2.X), max(lo1.Y, lo2.Y), max(lo1.Z, lo2.Z))
    hi = XYZ(min(hi1.X, hi2.X), min(hi1.Y, hi2.Y), min(hi1.Z, hi2.Z))
    return lo, hi, min(hi.X - lo.X, hi.Y - lo.Y, hi.Z - lo.Z)


def common_volume(sa, sb):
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


def related(a, c):
    try:
        if JoinGeometryUtils.AreElementsJoined(doc, a, c):
            return "joined"
    except Exception:
        pass
    for x, y in ((a, c), (c, a)):
        try:
            sc = x.SuperComponent
            if sc is not None and iid(sc.Id) == iid(y.Id):
                return "nested"
        except Exception:
            pass
    return None


rows = []
seen = set()
skipped = {"joined": 0, "nested": 0, "no_solid": 0, "touching_only": 0, "thinner_than_tolerance": 0}
boolean_failed = 0
candidates = 0
checked = 0
not_checked = []
n = len(set_a)
if set_b:
    for k, ea in enumerate(set_a):
        if b.stopped is None and len(rows) >= MAX_PAIRS:
            b.stopped = "max_pairs"
        if b.exhausted():
            not_checked.extend(iid(e.Id) for e in set_a[k:])
            break
        if k % 50 == 0:
            report_progress(int(100.0 * k / max(1, n)), "clashes %d/%d" % (k, n))
        checked += 1
        ia = iid(ea.Id)
        bba = ea.get_BoundingBox(None)
        cands = FilteredElementCollector(doc, scope_b).WherePasses(BoundingBoxIntersectsFilter(Outline(bba.Min, bba.Max)))
        sa = None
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
            if ib == ia:
                continue
            pair = (min(ia, ib), max(ia, ib)) if same_sets or ib in a_ids else (ia, ib)
            if pair in seen:
                continue
            seen.add(pair)
            candidates += 1
            why = related(ea, eb)
            if why is not None:
                skipped[why] += 1
                continue
            bbb = eb.get_BoundingBox(None)
            lo, hi, depth = overlap(bba.Min, bba.Max, bbb.Min, bbb.Max)
            row = {"a": summary(ea), "b": summary(eb)}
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
                    depth = min(hi.X - lo.X, hi.Y - lo.Y, hi.Z - lo.Z)
            if depth < tol:
                skipped["thinner_than_tolerance"] += 1
                continue
            row["depth_mm"] = round(depth * MM, 1)
            row["clash_min_mm"] = pt_mm(lo)
            row["clash_max_mm"] = pt_mm(hi)
            row["clash_center_mm"] = pt_mm(lo.Add(hi).Multiply(0.5))
            rows.append(row)
state = b.state()
result = page(rows, key=lambda r: (r["a"]["id"], r["b"]["id"]), order="a_id,b_id", name="clashes")
result.update(state)
result.update({"category_a": cat_a.Name, "category_b": cat_b.Name, "view": v.Name if v is not None else None,
               "method": method, "tolerance_mm": tol_mm, "elements_a": n, "elements_b": len(set_b),
               "checked_a": checked, "candidate_pairs": candidates, "skipped": skipped, "boolean_failed": boolean_failed,
               "not_checked": {"count": len(not_checked), "element_ids_a": not_checked[:MAX_NOT_CHECKED_LISTED],
                               "truncated": len(not_checked) > MAX_NOT_CHECKED_LISTED},
               "method_detail": ("bounding boxes in model coordinates; depth_mm is the smallest thickness of their common box"
                                 if method == "bounding_box" else
                                 "bounding-box pre-filter, ElementIntersectsElementFilter, then common volume by "
                                 "BooleanOperationsUtils.ExecuteBooleanOperation(Intersect); depth_mm is the smallest "
                                 "thickness of the common volume's box"),
               "excluded": "joined elements (JoinGeometryUtils) and nested components"})
