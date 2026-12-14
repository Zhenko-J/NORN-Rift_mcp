# rift-tool: write
# Trim or extend linear elements to a corner or to a boundary, split them at points, make offset copies, or scale them:
# walls, model and detail lines, beams and braces, ducts, pipes, cable trays and conduits; scale also takes images
# (M8, ADR-043). Revit's API has no trim, extend or scale command: the script sets each element's location curve (or the
# line's geometry curve) itself; a split copies the element and shortens both parts, except ducts and pipes, which Revit
# splits itself (BreakCurve). inputs: operation (trim_corner, extend_to, split, offset, scale), element_ids, boundary,
# boundary_mm, at_mm, distance_mm, copy=true, factor, center_mm, tolerance_mm=10
from Autodesk.Revit.DB.Mechanical import Duct, MechanicalUtils
from Autodesk.Revit.DB.Plumbing import Pipe, PlumbingUtils

CAP = 200
MAX_SPLITS = 50
OPS = ("trim_corner", "extend_to", "split", "offset", "scale")


def curve_of(el):
    """The curve that drives a linear element, or None."""
    if isinstance(el, CurveElement):
        return el.GeometryCurve
    loc = el.Location
    if isinstance(loc, LocationCurve):
        return loc.Curve
    return None


def need_curve(el):
    c = curve_of(el)
    if c is None:
        raise ValueError("element %d (%s) is not driven by a curve: walls, lines, beams, ducts, pipes, cable trays and "
                         "conduits are" % (iid(el.Id), cat_name(el)))
    if not c.IsBound:
        raise ValueError("element %d has an unbound curve" % iid(el.Id))
    return c


def need_line(el):
    c = need_curve(el)
    if not isinstance(c, Line):
        raise ValueError("element %d is curved: trim and extend work on straight elements (reshape arcs in Revit)" % iid(el.Id))
    return c


def set_curve(el, c):
    if isinstance(el, CurveElement):
        el.GeometryCurve = c
    else:
        el.Location.Curve = c


def flat(p):
    return XYZ(p.X, p.Y, 0.0)


def cross2(a, b):
    return a.X * b.Y - a.Y * b.X


def meet(line, a, b):
    """Parameter t on `line` (0 at its start, 1 at its end) where it meets the plan line through a and b; None if parallel."""
    p0, p1 = line.GetEndPoint(0), line.GetEndPoint(1)
    d = XYZ(p1.X - p0.X, p1.Y - p0.Y, 0.0)
    e = XYZ(b.X - a.X, b.Y - a.Y, 0.0)
    den = cross2(d, e)
    if abs(den) < 1e-9 * max(1.0, d.GetLength() * e.GetLength()):
        return None
    w = XYZ(a.X - p0.X, a.Y - p0.Y, 0.0)
    return cross2(w, e) / den


def moved_end(line, t):
    """The line with its end nearer to parameter t moved there (the other end stays): (new line, end index moved)."""
    p0, p1 = line.GetEndPoint(0), line.GetEndPoint(1)
    q = p0.Add(p1.Subtract(p0).Multiply(t))
    end = 0 if abs(t) < abs(t - 1.0) else 1
    keep = p1 if end == 0 else p0
    if flat(q).DistanceTo(flat(keep)) * MM < 1.0:
        raise ValueError("the new end coincides with the end that stays (the element would have no length)")
    return (Line.CreateBound(q, p1) if end == 0 else Line.CreateBound(p0, q)), end


def boundary_line():
    ref, pts = arg("boundary"), arg("boundary_mm")
    if (ref is None or ref == "") and not pts:
        raise ValueError("extend_to needs boundary (an element id) or boundary_mm [[x, y], [x, y]]")
    if ref is not None and ref != "" and pts:
        raise ValueError("pass boundary or boundary_mm, not both")
    if pts:
        pts = list(pts)
        if len(pts) != 2:
            raise ValueError("boundary_mm is two points [[x, y], [x, y]] mm")
        a, b = pt(pts[0]), pt(pts[1])
        if flat(a).DistanceTo(flat(b)) < 1e-6:
            raise ValueError("the two points of boundary_mm coincide in plan")
        return a, b, None
    b_el = element(ref, "boundary")
    if isinstance(b_el, Grid):
        c = b_el.Curve
    elif isinstance(b_el, ReferencePlane):
        c = Line.CreateBound(b_el.BubbleEnd, b_el.FreeEnd)
    else:
        c = curve_of(b_el)
    if not isinstance(c, Line):
        raise ValueError("boundary %s is not a straight grid, reference plane, wall, line or beam" % ref)
    return c.GetEndPoint(0), c.GetEndPoint(1), iid(b_el.Id)


def state(el):
    c = curve_of(el)
    d = {"id": iid(el.Id), "category": cat_name(el)}
    if c is not None and c.IsBound:
        d["from_mm"] = pt_mm(c.GetEndPoint(0))
        d["to_mm"] = pt_mm(c.GetEndPoint(1))
        d["length_mm"] = round(c.Length * MM, 1)
    if isinstance(el, ImageInstance):
        d["width_mm"] = round(el.Width * MM, 1)
        d["height_mm"] = round(el.Height * MM, 1)
    return d


def moved_ends(b, a):
    """Whether either end of a state differs from the same state read before (0.5 mm)."""
    for key in ("from_mm", "to_mm"):
        if key not in b or key not in a:
            return True
        if any(abs(x - y) > 0.5 for x, y in zip(b[key], a[key])):
            return True
    return False


def joined_at(el, end):
    """Ids of the other walls joined at one end of a wall, [] for anything else."""
    if not isinstance(el, Wall):
        return []
    try:
        found = el.Location.get_ElementsAtJoin(end)
        return [iid(e.Id) for e in found if iid(e.Id) != iid(el.Id)]
    except Exception:
        return []


def has_inserts(el):
    if not isinstance(el, Wall):
        return False
    try:
        return el.FindInserts(True, False, True, True).Count > 0
    except Exception:
        return False


def same_curve(c, piece):
    """Whether an element's curve now runs where the piece was meant to (both ends within 0.5 mm, in order)."""
    if c is None or not c.IsBound:
        return False
    return all(c.GetEndPoint(i).DistanceTo(piece.GetEndPoint(i)) * MM < 0.5 for i in (0, 1))


def split_into(el, pieces):
    """Split el into pieces (curves in order along it): el keeps the first, a copy takes each other one. Returns the
    ids Revit made.

    Every copy is taken from the untouched element before any curve changes, and a wall's ends are kept from joining
    while the pieces are laid: a piece laid next to one already joined to it dragged that one's end along, which shifted
    the pieces of a split at several points by one piece length. Each piece is then checked and laid again if a join
    moved it; the split is refused if one still does not run where it should."""
    made_ids, twins = [], []
    for _ in range(len(pieces) - 1):
        made = [doc.GetElement(i) for i in ElementTransformUtils.CopyElement(doc, el.Id, XYZ.Zero)]
        twin = [m for m in made if m is not None and m.GetType().Name == el.GetType().Name]
        if not twin:
            raise ValueError("Revit copied nothing of element %d" % iid(el.Id))
        twins.append(twin[0])
        made_ids.extend(m.Id for m in made if m is not None)
    targets = list(zip([el] + twins, pieces))
    unjoined = []
    for target, _ in targets:
        if isinstance(target, Wall):
            for end in (0, 1):
                if WallUtils.IsWallJoinAllowedAtEnd(target, end):
                    WallUtils.DisallowWallJoinAtEnd(target, end)
                    unjoined.append((target, end))
    for target, piece in targets:
        set_curve(target, piece)
    doc.Regenerate()
    for target, end in unjoined:
        WallUtils.AllowWallJoinAtEnd(target, end)
    for _ in range(3):
        doc.Regenerate()
        wrong = [(t, p) for t, p in targets if not same_curve(curve_of(t), p)]
        if not wrong:
            return made_ids
        for target, piece in wrong:
            set_curve(target, piece)
    doc.Regenerate()
    wrong = [iid(t.Id) for t, p in targets if not same_curve(curve_of(t), p)]
    if wrong:
        raise ValueError("the pieces %s of element %d do not stay where the split puts them (joined ends move them): "
                         "split at one point per call, or with Revit's Split Element" % (wrong, iid(el.Id)))
    return made_ids


op = str(arg("operation", required=True))
if op not in OPS:
    raise ValueError("operation must be %s, not '%s'" % (", ".join(OPS), op))
els = elements_of(arg("element_ids", required=True))
pinned = [iid(e.Id) for e in els if e.Pinned]
if pinned:
    raise ValueError("elements %s are pinned: unpin them first (transform_elements operation unpin)" % pinned[:20])
grouped = [iid(e.Id) for e in els if iid(e.GroupId) > 0]
if grouped:
    raise ValueError("elements %s are in a group: edit the group in Revit to reshape them" % grouped[:20])
tol = float(arg("tolerance_mm", 10.0) or 10.0) / MM
copy = bool(arg("copy", True))
warnings = []
plan = []  # (element, action, data)

if op == "trim_corner":
    if len(els) != 2:
        raise ValueError("trim_corner takes exactly two elements (%d given)" % len(els))
    a, b = els
    la, lb = need_line(a), need_line(b)
    ta = meet(la, lb.GetEndPoint(0), lb.GetEndPoint(1))
    tb = meet(lb, la.GetEndPoint(0), la.GetEndPoint(1))
    if ta is None or tb is None:
        raise ValueError("elements %d and %d are parallel: they have no corner" % (iid(a.Id), iid(b.Id)))
    for el, line, t in ((a, la, ta), (b, lb, tb)):
        new, end = moved_end(line, t)
        plan.append((el, "curve", new))
elif op == "extend_to":
    ends = {}  # element id -> the end that was to move
    ba, bb, b_id = boundary_line()
    for el in els:
        if b_id is not None and iid(el.Id) == b_id:
            raise ValueError("element %d is the boundary itself" % b_id)
        line = need_line(el)
        t = meet(line, ba, bb)
        if t is None:
            raise ValueError("element %d is parallel to the boundary" % iid(el.Id))
        new, end = moved_end(line, t)
        ends[iid(el.Id)] = end
        plan.append((el, "curve", new))
elif op == "split":
    points = [pt(p) for p in (arg("at_mm") or [])]
    if not points:
        raise ValueError("split needs at_mm [[x, y, z], ...] mm: points on the element")
    if len(points) > MAX_SPLITS:
        raise ValueError("at most %d split points in one call (%d given)" % (MAX_SPLITS, len(points)))
    if len(els) != 1:
        raise ValueError("split takes one element at a time (%d given)" % len(els))
    el = els[0]
    c = need_curve(el)
    if has_inserts(el):
        raise ValueError("wall %d hosts doors, windows or openings: a split by copy would duplicate them; split it with "
                         "Revit's Split Element, or move the inserts first" % iid(el.Id))
    params = []
    for p in points:
        ir = c.Project(p)
        if ir is None or ir.Distance > tol:
            raise ValueError("point %s is not on element %d (farther than tolerance_mm)" % (pt_mm(p), iid(el.Id)))
        q = ir.XYZPoint
        if min(q.DistanceTo(c.GetEndPoint(0)), q.DistanceTo(c.GetEndPoint(1))) * MM < 1.0:
            raise ValueError("point %s is at an end of element %d: nothing to split" % (pt_mm(p), iid(el.Id)))
        params.append((ir.Parameter, q))
    params.sort(key=lambda x: x[0])
    if isinstance(el, (Duct, Pipe)):
        plan.append((el, "break", [q for _, q in params]))
    else:
        cuts = [c.GetEndParameter(0)] + [r for r, _ in params] + [c.GetEndParameter(1)]
        pieces = []
        for i in range(len(cuts) - 1):
            piece = c.Clone()
            piece.MakeBound(cuts[i], cuts[i + 1])
            pieces.append(piece)
        plan.append((el, "pieces", pieces))
elif op == "offset":
    if arg("distance_mm") is None:
        raise ValueError("offset needs distance_mm (positive: to the left of each element's direction, seen from above)")
    dist = float(arg("distance_mm")) / MM
    if abs(dist) * MM < 0.1:
        raise ValueError("distance_mm is zero")
    for el in els:
        c = need_curve(el)
        if isinstance(c, Line):
            d = c.Direction
            left = XYZ(-d.Y, d.X, 0.0)
            if left.GetLength() < 1e-9:
                raise ValueError("element %d is vertical: offset works in plan" % iid(el.Id))
            plan.append((el, "translate", left.Normalize().Multiply(dist)))
        else:
            if has_inserts(el):
                raise ValueError("curved wall %d hosts inserts: offset it in Revit" % iid(el.Id))
            mid = c.Evaluate(0.5, True)
            tangent = c.ComputeDerivatives(0.5, True).BasisX.Normalize()
            left = XYZ(-tangent.Y, tangent.X, 0.0)
            new = c.CreateOffset(dist, XYZ.BasisZ)
            if new.Evaluate(0.5, True).Subtract(mid).DotProduct(left) * dist < 0:
                new = c.CreateOffset(-dist, XYZ.BasisZ)
            plan.append((el, "copy_curve" if copy else "curve", new))
else:
    if arg("factor") is None:
        raise ValueError("scale needs factor (2 doubles, 0.5 halves)")
    factor = float(arg("factor"))
    if factor <= 0 or factor > 100:
        raise ValueError("factor must be between 0 and 100 (exclusive of 0)")
    center = pt(arg("center_mm")) if arg("center_mm") else None
    for el in els:
        if isinstance(el, ImageInstance):
            plan.append((el, "image", factor))
            continue
        c = need_curve(el)
        if has_inserts(el):
            warnings.append("wall %d hosts inserts: they keep their distance along the wall" % iid(el.Id))
        mid = c.Evaluate(0.5, True)
        base = XYZ(center.X, center.Y, mid.Z) if center is not None else mid
        t = Transform.CreateTranslation(base).Multiply(Transform.Identity.ScaleBasis(factor)).Multiply(
            Transform.CreateTranslation(base.Negate()))
        plan.append((el, "curve", c.CreateTransformed(t)))

if op != "split" and any(isinstance(e, (Duct, Pipe)) for e, _, _ in plan):
    warnings.append("fittings connected to a moved duct or pipe end are not moved: check the connections")
before = [state(e) for e in els[:CAP]]
created = []

with tx("reshape_elements"):
    for el, action, data in plan:
        try:
            if action == "curve":
                set_curve(el, data)
            elif action == "translate":
                if copy:
                    created.extend(ElementTransformUtils.CopyElement(doc, el.Id, data))
                else:
                    ElementTransformUtils.MoveElement(doc, el.Id, data)
            elif action == "copy_curve":
                made = [doc.GetElement(i) for i in ElementTransformUtils.CopyElement(doc, el.Id, XYZ.Zero)]
                twin = [m for m in made if m is not None and m.GetType().Name == el.GetType().Name]
                if not twin:
                    raise ValueError("Revit copied nothing of element %d" % iid(el.Id))
                set_curve(twin[0], data)
                created.extend(m.Id for m in made if m is not None)
            elif action == "image":
                el.Width = el.Width * data
            elif action == "break":
                pieces = [el.Id]
                for q in data:
                    host = None
                    for pid in pieces:
                        pc = curve_of(doc.GetElement(pid))
                        r = pc.Project(q) if pc is not None else None
                        if r is not None and r.Distance <= 1e-3 and min(pc.GetEndPoint(0).DistanceTo(q), pc.GetEndPoint(1).DistanceTo(q)) > 1e-3:
                            host = pid
                            break
                    if host is None:
                        raise ValueError("no piece of element %d passes through %s any more" % (iid(el.Id), pt_mm(q)))
                    if isinstance(el, Duct):
                        new_id = MechanicalUtils.BreakCurve(doc, host, q)
                    else:
                        new_id = PlumbingUtils.BreakCurve(doc, host, q)
                    pieces.append(new_id)
                    created.append(new_id)
            elif action == "pieces":
                created.extend(split_into(el, data))
        except Exception as e:
            if isinstance(e, ValueError):
                raise e
            raise ValueError("Revit refused to %s element %d: %s" % (op, iid(el.Id), e))
    doc.Regenerate()

after = dict((iid(e.Id), state(e)) for e in els[:CAP])
if op == "extend_to":
    els_by_id = dict((iid(e.Id), e) for e in els)
    for s0 in before:
        s1 = after.get(s0["id"])
        if s1 is not None and not moved_ends(s0, s1):
            el = els_by_id[s0["id"]]
            joined = joined_at(el, ends.get(s0["id"], 0))
            if joined:
                warnings.append("element %d not extended: end joined to wall %s: Revit kept it on the join; disallow the "
                                "join or extend the other end" % (s0["id"], ", ".join(str(j) for j in joined)))
            else:
                warnings.append("element %d not extended: Revit left its end where it was" % s0["id"])
changes = [{"id": s["id"], "before": s, "after": after.get(s["id"])} for s in before]
created_ids = [iid(i) for i in created]
result = {"operation": op, "elements": len(els), "changes": changes, "changes_truncated": len(els) > CAP,
          "created": listed(created_ids), "created_parts": [state(doc.GetElement(i)) for i in created[:CAP]
                                                            if doc.GetElement(i) is not None],
          "warnings": warnings}
