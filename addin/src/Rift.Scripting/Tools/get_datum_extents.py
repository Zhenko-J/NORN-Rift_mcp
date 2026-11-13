# rift-tool: read
# Grids, levels and reference planes seen in a view, with per end the extent (model or view-specific) and the bubble,
# the 2D line in mm and, on request, the parallel views their extents can be propagated to (M8, ADR-043). Paged by
# name. inputs: view, kind (grid, level, reference_plane), include_propagation=false, limit, offset
KINDS = {"grid": Grid, "level": Level, "reference_plane": ReferencePlane}

v = require_document_view(arg("view"))
kind = arg("kind")
if kind is not None and kind not in KINDS:
    raise ValueError("kind must be grid, level or reference_plane, not '%s'" % kind)
with_propagation = bool(arg("include_propagation", False))
classes = [KINDS[kind]] if kind else [Grid, Level, ReferencePlane]
rows = []
for cls in classes:
    for d in collect(cls):
        try:
            if not d.CanBeVisibleInView(v):
                continue
        except Exception:
            continue
        row = {"id": iid(d.Id), "name": name_of(d) or "", "kind": d.GetType().Name}
        for label, end in (("start", DatumEnds.End0), ("end", DatumEnds.End1)):
            e = {}
            try:
                e["extent"] = "view_specific" if d.GetDatumExtentTypeInView(end, v) == DatumExtentType.ViewSpecific else "model"
            except Exception:
                e["extent"] = None
            try:
                e["has_bubble"] = bool(d.HasBubbleInView(end, v))
                e["bubble"] = bool(d.IsBubbleVisibleInView(end, v)) if e["has_bubble"] else None
            except Exception:
                e["has_bubble"] = None
            row[label] = e
        try:
            curves = d.GetCurvesInView(DatumExtentType.ViewSpecific, v)
            if curves is not None and curves.Count:
                c = curves[0]
                row["curve_mm"] = [pt_mm(c.GetEndPoint(0)), pt_mm(c.GetEndPoint(1))]
                row["length_mm"] = round(c.Length * MM, 1)
        except Exception:
            pass
        if with_propagation:
            try:
                row["propagation_views"] = sorted(iid(i) for i in d.GetPropagationViews(v))[:200]
            except Exception:
                row["propagation_views"] = None
        rows.append(row)

result = page(rows, key=lambda r: (r["kind"], r["name"].lower(), r["id"]), order="kind,name", name="datums")
result["view"] = v.Name
