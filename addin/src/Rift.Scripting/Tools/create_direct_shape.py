# rift-tool: write
# Create a DirectShape (M8 modelling): free-form geometry in a model category, for what no family covers, from boxes,
# extrusions of a closed profile, and meshes of triangles (bounded sizes), named. inputs: shapes, category, name,
# material
MAX_SHAPES = 100
MAX_VERTICES = 20000
MAX_TRIANGLES = 20000
MAX_COORD_MM = 1.0e7

cat = category(arg("category", "OST_GenericModel") or "OST_GenericModel")
if not DirectShape.IsValidCategoryId(cat.Id, doc):
    raise ValueError("category '%s' cannot hold a DirectShape: use a model category (Generic Models by default)" % cat.Name)
name = clean_text(arg("name"), 200) if arg("name") else None
mat_ref = arg("material")
material = find_one(collect(Material), mat_ref, "material") if mat_ref else None
mat_id = material.Id if material is not None else ElementId.InvalidElementId
options = SolidOptions(mat_id, ElementId.InvalidElementId)
shapes = arg("shapes", required=True)
if len(shapes) > MAX_SHAPES:
    raise ValueError("%d shapes: at most %d per DirectShape" % (len(shapes), MAX_SHAPES))


def bounded(values, what):
    for v in values:
        if abs(float(v)) > MAX_COORD_MM:
            raise ValueError("%s: coordinate %s mm is beyond %d km" % (what, v, int(MAX_COORD_MM / 1.0e6)))


def extrusion(points_xy, z, height, what):
    if height <= 0:
        raise ValueError("%s: the height must be more than 0" % what)
    loops = List[CurveLoop]()
    loops.Add(curve_loop([XYZ(p.X, p.Y, z) for p in points_xy]))
    return GeometryCreationUtilities.CreateExtrusionGeometry(loops, XYZ.BasisZ, height, options)


geometry = List[GeometryObject]()
summary = []
vertices_total = 0
triangles_total = 0
for i, s in enumerate(shapes):
    what = "shape %d" % (i + 1)
    kind = str(s.get("kind") or "")
    if kind == "box":
        lo, hi = list(s.get("min_mm") or []), list(s.get("max_mm") or [])
        if len(lo) != 3 or len(hi) != 3:
            raise ValueError("%s: a box is {kind: box, min_mm: [x, y, z], max_mm: [x, y, z]}" % what)
        bounded(lo + hi, what)
        a, b = pt(lo), pt(hi)
        if b.X - a.X <= 0 or b.Y - a.Y <= 0 or b.Z - a.Z <= 0:
            raise ValueError("%s: max_mm must be above min_mm on x, y and z" % what)
        corners = [XYZ(a.X, a.Y, 0), XYZ(b.X, a.Y, 0), XYZ(b.X, b.Y, 0), XYZ(a.X, b.Y, 0)]
        geometry.Add(extrusion(corners, a.Z, b.Z - a.Z, what))
        summary.append({"kind": kind, "size_mm": [round((b.X - a.X) * MM, 1), round((b.Y - a.Y) * MM, 1), round((b.Z - a.Z) * MM, 1)]})
    elif kind == "extrusion":
        profile = s.get("profile_mm") or []
        if len(profile) < 3 or len(profile) > 1000:
            raise ValueError("%s: profile_mm needs between 3 and 1000 points [x, y] mm" % what)
        bounded([c for p in profile for c in p], what)
        base = float(s.get("base_mm", 0.0) or 0.0)
        height = float(s.get("height_mm") or 0.0)
        geometry.Add(extrusion(pts(profile), base / MM, height / MM, what))
        summary.append({"kind": kind, "points": len(profile), "base_mm": base, "height_mm": height})
    elif kind == "mesh":
        verts = s.get("vertices_mm") or []
        tris = s.get("triangles") or []
        vertices_total += len(verts)
        triangles_total += len(tris)
        if vertices_total > MAX_VERTICES or triangles_total > MAX_TRIANGLES:
            raise ValueError("meshes are capped at %d vertices and %d triangles per call" % (MAX_VERTICES, MAX_TRIANGLES))
        if len(verts) < 3 or not tris:
            raise ValueError("%s: a mesh needs vertices_mm (at least 3 [x, y, z]) and triangles ([[i, j, k], ...])" % what)
        bounded([c for v in verts for c in v], what)
        xyz = [pt(v) for v in verts]
        builder = TessellatedShapeBuilder()
        builder.OpenConnectedFaceSet(bool(s.get("solid", False)))
        for t in tris:
            if len(t) != 3 or any(int(k) < 0 or int(k) >= len(xyz) for k in t):
                raise ValueError("%s: triangle %r is three vertex indexes from 0 to %d" % (what, t, len(xyz) - 1))
            loop = List[XYZ]()
            for k in t:
                loop.Add(xyz[int(k)])
            builder.AddFace(TessellatedFace(loop, mat_id))
        builder.CloseConnectedFaceSet()
        builder.Target = TessellatedShapeBuilderTarget.AnyGeometry
        builder.Fallback = TessellatedShapeBuilderFallback.Mesh
        builder.Build()
        built = builder.GetBuildResult()
        if not built.AreObjectsAvailable:
            raise ValueError("%s: Revit could not build this mesh (outcome %s)" % (what, built.Outcome))
        for g in built.GetGeometricalObjects():
            geometry.Add(g)
        summary.append({"kind": kind, "vertices": len(verts), "triangles": len(tris), "outcome": str(built.Outcome)})
    else:
        raise ValueError("%s: kind must be box, extrusion or mesh, not '%s'" % (what, kind))

with tx("create_direct_shape"):
    ds = DirectShape.CreateElement(doc, cat.Id)
    if not ds.IsValidShape(geometry):
        raise ValueError("Revit refuses this geometry for a DirectShape (open or self-intersecting solids?)")
    ds.SetShape(geometry)
    ds.ApplicationId = "RIFT"
    ds.ApplicationDataId = "create_direct_shape"
    if name:
        ds.SetName(name)
    doc.Regenerate()

bb = ds.get_BoundingBox(None)
volume = 0.0
for g in geometry:
    if isinstance(g, Solid):
        volume += g.Volume
result = {"id": iid(ds.Id), "category": cat.Name, "name": name, "material": name_of(material) if material is not None else None,
          "shapes": summary[:MAX_SHAPES], "volume_m3": round(volume * 0.0283168466, 4),
          "min_mm": pt_mm(bb.Min) if bb is not None else None, "max_mm": pt_mm(bb.Max) if bb is not None else None}
