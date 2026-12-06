# rift-tool: write
# Grids, levels and reference planes in one view: 2D (view-specific) or 3D (model) extents per end, bubbles shown at
# which end, the 2D line set from two points, then the view's extents propagated to parallel views (DatumPlane
# SetDatumExtentType, ShowBubbleInView/HideBubbleInView, SetCurveInView, PropagateToViews); only the keys passed change
# (M8, ADR-043). inputs: datum_ids, view, extent (model, view_specific), ends=both, bubbles (start, end, both, none),
# curve_mm, propagate_to, propagate_all_parallel=false
from System.Collections.Generic import HashSet

CAP = 200
ENDS = {"start": (DatumEnds.End0,), "end": (DatumEnds.End1,), "both": (DatumEnds.End0, DatumEnds.End1)}

v = require_document_view(arg("view"))
datums = []
for r in arg("datum_ids", required=True):
    e = element(r, "datum")
    if not isinstance(e, DatumPlane):
        raise ValueError("element %s is a %s: grids, levels and reference planes are datums" % (r, cat_name(e)))
    if not e.CanBeVisibleInView(v):
        raise ValueError("%s %s cannot be seen in view '%s'" % (cat_name(e), name_of(e), v.Name))
    datums.append(e)
extent = arg("extent")
if extent is not None and extent not in ("model", "view_specific"):
    raise ValueError("extent must be model or view_specific, not '%s'" % extent)
ends_name = str(arg("ends", "both") or "both")
if ends_name not in ENDS:
    raise ValueError("ends must be start, end or both, not '%s'" % ends_name)
bubbles = arg("bubbles")
if bubbles is not None and bubbles not in ("start", "end", "both", "none"):
    raise ValueError("bubbles must be start, end, both or none, not '%s'" % bubbles)
curve = None
if arg("curve_mm"):
    if len(datums) != 1:
        raise ValueError("curve_mm sets the 2D line of one datum (%d given)" % len(datums))
    cm = list(arg("curve_mm"))
    if len(cm) != 2:
        raise ValueError("curve_mm is two points [[x, y, z], [x, y, z]] mm along the datum")
    old = datums[0].GetCurvesInView(DatumExtentType.ViewSpecific, v)
    z = old[0].GetEndPoint(0).Z if old is not None and old.Count else 0.0
    a, b = pt(cm[0], z * MM), pt(cm[1], z * MM)
    if a.DistanceTo(b) * MM < 1.0:
        raise ValueError("the two points of curve_mm coincide")
    curve = Line.CreateBound(a, b)
    if not datums[0].IsCurveValidInView(DatumExtentType.ViewSpecific, v, curve):
        raise ValueError("curve_mm is not a valid 2D line for %s in view '%s' (it must lie along the datum)"
                         % (name_of(datums[0]), v.Name))
propagate = []
if bool(arg("propagate_all_parallel", False)):
    for d in datums:
        propagate.append((d, [iid(i) for i in d.GetPropagationViews(v)]))
elif arg("propagate_to"):
    wanted = [require_document_view(r) for r in arg("propagate_to")]
    for d in datums:
        ok = set(iid(i) for i in d.GetPropagationViews(v))
        bad = [w.Name for w in wanted if iid(w.Id) not in ok]
        if bad:
            raise ValueError("views %s are not parallel views where %s can take the extents of '%s'"
                             % (bad[:10], name_of(d), v.Name))
        propagate.append((d, [iid(w.Id) for w in wanted]))
if extent is None and bubbles is None and curve is None and not propagate:
    raise ValueError("nothing to change: pass extent, bubbles, curve_mm, propagate_to or propagate_all_parallel")


def state(d):
    out = {"id": iid(d.Id), "name": name_of(d), "kind": d.GetType().Name}
    for label, end in (("start", DatumEnds.End0), ("end", DatumEnds.End1)):
        e = {"extent": "view_specific" if d.GetDatumExtentTypeInView(end, v) == DatumExtentType.ViewSpecific else "model"}
        try:
            e["bubble"] = bool(d.IsBubbleVisibleInView(end, v)) if d.HasBubbleInView(end, v) else None
        except Exception:
            e["bubble"] = None
        out[label] = e
    curves = d.GetCurvesInView(DatumExtentType.ViewSpecific, v)
    if curves is not None and curves.Count:
        out["curve_mm"] = [pt_mm(curves[0].GetEndPoint(0)), pt_mm(curves[0].GetEndPoint(1))]
    return out


before = [state(d) for d in datums[:CAP]]
propagated = 0
with tx("set_datum_extents"):
    for d in datums:
        try:
            if extent is not None:
                mode = DatumExtentType.Model if extent == "model" else DatumExtentType.ViewSpecific
                for end in ENDS[ends_name]:
                    d.SetDatumExtentType(end, v, mode)
            if curve is not None:
                d.SetCurveInView(DatumExtentType.ViewSpecific, v, curve)
            if bubbles is not None:
                for label, end in (("start", DatumEnds.End0), ("end", DatumEnds.End1)):
                    if not d.HasBubbleInView(end, v):
                        continue
                    if bubbles in (label, "both"):
                        d.ShowBubbleInView(end, v)
                    else:
                        d.HideBubbleInView(end, v)
        except Exception as e:
            raise ValueError("Revit refused the change of %s in view '%s': %s" % (name_of(d), v.Name, e))
    doc.Regenerate()
    for d, view_ids in propagate:
        if not view_ids:
            continue
        hs = HashSet[ElementId]()
        for i in view_ids:
            hs.Add(to_id(i))
        try:
            d.PropagateToViews(v, hs)
        except Exception as e:
            raise ValueError("Revit refused to propagate %s from view '%s': %s" % (name_of(d), v.Name, e))
        propagated += len(view_ids)

after = dict((iid(d.Id), state(d)) for d in datums[:CAP])
result = {"view": v.Name, "changed": listed([iid(d.Id) for d in datums]),
          "changes": [{"id": b["id"], "before": b, "after": after.get(b["id"])} for b in before],
          "propagated_views": propagated,
          "propagated": [{"id": iid(d.Id), "views": ids[:50]} for d, ids in propagate[:CAP]]}
