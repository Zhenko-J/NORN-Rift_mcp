# rift-tool: read
# Geometry of elements in mm, m2, m3 (rvt-mcp's get_element_geometry, get_element_bounding_box, get_element_centroid,
# compute_element_area, compute_element_volume, analyze_geometry_complexity). inputs: element_ids [..],
# detail [box, centroid, area, volume, solids, vertices, complexity], view, detail_level, include_transform, vertices_limit
SQM = 0.09290304
CUM = 0.028316846592
KNOWN = ("box", "centroid", "area", "volume", "solids", "vertices", "complexity")
MAX_ELEMENTS = 1000
MAX_SOLIDS_LISTED = 50

ids = arg("element_ids", required=True)
if len(ids) > MAX_ELEMENTS:
    raise ValueError("at most %d elements per call (%d given): split the list" % (MAX_ELEMENTS, len(ids)))
detail = arg("detail", ["box", "centroid"]) or ["box", "centroid"]
if isinstance(detail, str):
    detail = [detail]
unknown = [d for d in detail if d not in KNOWN]
if unknown:
    raise ValueError("unknown detail %s; known: %s" % (", ".join(unknown), ", ".join(KNOWN)))
box_view = view(arg("view")) if arg("view") else None
level_name = str(arg("detail_level", "fine") or "fine").lower()
levels = {"coarse": ViewDetailLevel.Coarse, "medium": ViewDetailLevel.Medium, "fine": ViewDetailLevel.Fine}
if level_name not in levels:
    raise ValueError("detail_level is coarse, medium or fine, not %r" % level_name)
include_transform = bool(arg("include_transform", False))
vertices_limit = max(1, min(int(arg("vertices_limit", 200) or 200), 5000))
targets = [element(i) for i in ids]

opts = Options()
opts.DetailLevel = levels[level_name]
opts.ComputeReferences = False
need_geometry = any(d in detail for d in ("centroid", "area", "volume", "solids", "vertices", "complexity"))


def walk(geo, acc):
    """Solids (volume > 0), meshes and instance count of a geometry element, instances in model coordinates."""
    if geo is None:
        return
    for g in geo:
        if isinstance(g, Solid):
            if g.Volume > 1e-9:
                acc["solids"].append(g)
            elif g.Faces.Size > 0:
                acc["surfaces"] += 1
        elif isinstance(g, GeometryInstance):
            acc["instances"] += 1
            walk(g.GetInstanceGeometry(), acc)
        elif isinstance(g, Mesh):
            acc["meshes"].append(g)
        elif isinstance(g, Curve):
            acc["curves"] += 1


def transform_of(t):
    return {"origin_mm": pt_mm(t.Origin), "basis_x": [round(t.BasisX.X, 6), round(t.BasisX.Y, 6), round(t.BasisX.Z, 6)],
            "basis_y": [round(t.BasisY.X, 6), round(t.BasisY.Y, 6), round(t.BasisY.Z, 6)],
            "basis_z": [round(t.BasisZ.X, 6), round(t.BasisZ.Y, 6), round(t.BasisZ.Z, 6)]}


def box_of(el):
    bb = el.get_BoundingBox(box_view)
    if bb is None:
        return None
    t = bb.Transform
    corners = []
    for x in (bb.Min.X, bb.Max.X):
        for y in (bb.Min.Y, bb.Max.Y):
            for z in (bb.Min.Z, bb.Max.Z):
                corners.append(t.OfPoint(XYZ(x, y, z)))
    lo = XYZ(min(c.X for c in corners), min(c.Y for c in corners), min(c.Z for c in corners))
    hi = XYZ(max(c.X for c in corners), max(c.Y for c in corners), max(c.Z for c in corners))
    d = {"min_mm": pt_mm(lo), "max_mm": pt_mm(hi), "size_mm": [round((hi.X - lo.X) * MM, 1), round((hi.Y - lo.Y) * MM, 1),
                                                               round((hi.Z - lo.Z) * MM, 1)],
         "center_mm": pt_mm(lo.Add(hi).Multiply(0.5)), "relative_to": box_view.Name if box_view is not None else "model"}
    if not t.IsIdentity:
        d["local_min_mm"] = pt_mm(bb.Min)
        d["local_max_mm"] = pt_mm(bb.Max)
    if include_transform:
        d["box_transform"] = transform_of(t)
        try:
            if isinstance(el, Instance):
                d["element_transform"] = transform_of(el.GetTransform())
        except Exception:
            pass
    return d


def computed(el, bip, factor):
    try:
        p = el.get_Parameter(bip)
        if p is not None and p.HasValue and p.AsDouble() > 0:
            return round(p.AsDouble() * factor, 4)
    except Exception:
        pass
    return None


def vertices_of(acc):
    seen = set()
    out = []
    total_capped = False
    for s in acc["solids"]:
        for e in s.Edges:
            for p in e.Tessellate():
                k = (round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1))
                if k in seen:
                    continue
                if len(out) >= vertices_limit:
                    total_capped = True
                    break
                seen.add(k)
                out.append(list(k))
            if total_capped:
                break
        if total_capped:
            break
    if not total_capped:
        for m in acc["meshes"]:
            for i in range(m.Vertices.Count):
                p = m.Vertices[i]
                k = (round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1))
                if k in seen:
                    continue
                if len(out) >= vertices_limit:
                    total_capped = True
                    break
                seen.add(k)
                out.append(list(k))
            if total_capped:
                break
    return out, total_capped


out = []
n = len(targets)
for k, el in enumerate(targets):
    if n > 50 and k % 25 == 0:
        report_progress(int(100.0 * k / n), "geometry %d/%d" % (k, n))
    d = summary(el)
    try:
        acc = {"solids": [], "meshes": [], "instances": 0, "surfaces": 0, "curves": 0}
        if need_geometry:
            walk(el.get_Geometry(opts), acc)
        solids = acc["solids"]
        total_volume = sum(s.Volume for s in solids)
        if "box" in detail:
            d["box"] = box_of(el)
        if "centroid" in detail:
            if total_volume > 0:
                cx = cy = cz = 0.0
                for s in solids:
                    c = s.ComputeCentroid()
                    cx += c.X * s.Volume
                    cy += c.Y * s.Volume
                    cz += c.Z * s.Volume
                d["centroid_mm"] = pt_mm(XYZ(cx / total_volume, cy / total_volume, cz / total_volume))
                d["centroid_method"] = "solids weighted by volume"
            else:
                bb = el.get_BoundingBox(None)
                d["centroid_mm"] = pt_mm(bb.Min.Add(bb.Max).Multiply(0.5)) if bb is not None else None
                d["centroid_method"] = "bounding box centre (no solid)" if bb is not None else "no geometry"
        if "area" in detail:
            d["surface_area_m2"] = round(sum(s.SurfaceArea for s in solids) * SQM, 4)
            d["computed_area_m2"] = computed(el, BuiltInParameter.HOST_AREA_COMPUTED, SQM)
            d["area_method"] = ("computed_area_m2: Revit's net reference-face area (HOST_AREA_COMPUTED); surface_area_m2: "
                                "sum of every face of the solids")
        if "volume" in detail:
            d["volume_m3"] = round(total_volume * CUM, 6)
            d["computed_volume_m3"] = computed(el, BuiltInParameter.HOST_VOLUME_COMPUTED, CUM)
        if "solids" in detail:
            rows = []
            for s in solids[:MAX_SOLIDS_LISTED]:
                rows.append({"volume_m3": round(s.Volume * CUM, 6), "surface_area_m2": round(s.SurfaceArea * SQM, 4),
                             "faces": s.Faces.Size, "edges": s.Edges.Size, "centroid_mm": pt_mm(s.ComputeCentroid())})
            d["solids"] = rows
            d["solids_truncated"] = len(solids) > MAX_SOLIDS_LISTED
        if "vertices" in detail:
            verts, capped = vertices_of(acc)
            d["vertices_mm"] = verts
            d["vertices_truncated"] = capped
        if "complexity" in detail:
            faces = sum(s.Faces.Size for s in solids)
            edges = sum(s.Edges.Size for s in solids)
            triangles = sum(m.NumTriangles for m in acc["meshes"])
            weight = faces + triangles // 2
            d["complexity"] = {"solids": len(solids), "faces": faces, "edges": edges, "meshes": len(acc["meshes"]),
                               "mesh_triangles": triangles, "instances": acc["instances"], "surfaces": acc["surfaces"],
                               "curves": acc["curves"],
                               "class": "none" if weight == 0 else ("simple" if weight < 50 else ("moderate" if weight < 500 else "complex"))}
    except Exception as e:
        d["error"] = str(e)
    out.append(d)
result = {"elements": out, "count": len(out), "detail": list(detail), "detail_level": level_name}
