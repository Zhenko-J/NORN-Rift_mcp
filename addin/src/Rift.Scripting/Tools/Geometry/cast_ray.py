# rift-tool: read
# Elements hit by a ray from a point, nearest first, in an existing 3D view (rvt-mcp's raycast_from_point).
# inputs: origin_mm, direction [dx, dy, dz], view (3D; default: the first 3D view), categories [..], max_distance_mm, limit
origin = pt(arg("origin_mm", required=True))
d = arg("direction", required=True)
if not isinstance(d, (list, tuple)) or len(d) != 3:
    raise ValueError("direction is [dx, dy, dz], not %r" % (d,))
direction = XYZ(float(d[0]), float(d[1]), float(d[2]))
if direction.GetLength() < 1e-9:
    raise ValueError("direction must not be zero")
direction = direction.Normalize()
max_mm = arg("max_distance_mm")
if max_mm is not None and float(max_mm) <= 0:
    raise ValueError("max_distance_mm must be more than 0")
cats = [category(c) for c in (arg("categories") or [])]

views3d = [x for x in collect(View3D) if not x.IsTemplate]
usable = [x for x in views3d if not x.IsPerspective]
ref = arg("view")
if ref is not None and ref != "":
    v3 = find_one(views3d, ref, "3D view")
    if v3.IsPerspective:
        raise ValueError("3D view '%s' is a perspective view: a ray needs an orthographic 3D view (%s)"
                         % (v3.Name, ", ".join(sorted(x.Name for x in usable)) or "none in this document"))
else:
    if not usable:
        raise ValueError("the document has no orthographic 3D view to cast a ray in: create one (create_view) and pass it; "
                         "3D views: %s" % (", ".join(sorted(x.Name for x in views3d)) or "none"))
    v3 = sorted(usable, key=lambda x: iid(x.Id))[0]

if cats:
    cat_ids = List[ElementId]()
    for c in cats:
        cat_ids.Add(c.Id)
    ri = ReferenceIntersector(ElementMulticategoryFilter(cat_ids), FindReferenceTarget.Element, v3)
else:
    ri = ReferenceIntersector(v3)
    ri.TargetType = FindReferenceTarget.Element
ri.FindReferencesInRevitLinks = False

nearest = {}
for rwc in ri.Find(origin, direction):
    dist = rwc.Proximity
    if max_mm is not None and dist * MM > float(max_mm):
        continue
    r = rwc.GetReference()
    key = iid(r.ElementId)
    if key in nearest and nearest[key][0] <= dist:
        continue
    nearest[key] = (dist, r)

rows = []
for key, (dist, r) in nearest.items():
    el = doc.GetElement(r.ElementId)
    if el is None:
        continue
    row = summary(el)
    row["distance_mm"] = round(dist * MM, 1)
    try:
        gp = r.GlobalPoint
    except Exception:
        gp = None
    row["point_mm"] = pt_mm(gp if gp is not None else origin.Add(direction.Multiply(dist)))
    rows.append(row)
result = page(rows, key=lambda r: (r["distance_mm"], r["id"]), order="distance_mm", name="hits")
result.update({"view": {"id": iid(v3.Id), "name": v3.Name}, "origin_mm": pt_mm(origin),
               "direction": [round(direction.X, 6), round(direction.Y, 6), round(direction.Z, 6)],
               "max_distance_mm": float(max_mm) if max_mm is not None else None,
               "categories": [c.Name for c in cats] or None,
               "method": "ReferenceIntersector.Find in the 3D view, nearest hit per element (Proximity)",
               "note": "elements hidden in the view or outside its section box are not hit; links are not searched"})
