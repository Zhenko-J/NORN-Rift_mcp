# rift-tool: read
# Scope boxes with their name and extents in mm (bounding box minimum, maximum, size), paged by name; on request the
# views, levels and grids that use each one (M8, ADR-043). inputs: name (part of the name, case ignored),
# include_users=false, limit, offset
name_part = (arg("name") or "").strip().lower()
include_users = bool(arg("include_users", False))
cap = max(1, min(int(arg("limit", 500) or 500), 5000))


def box_of(el, bip):
    p = el.get_Parameter(bip)
    if p is None:
        return None
    eid = p.AsElementId()
    if eid is None or iid(eid) <= 0:
        return None
    return iid(eid)


def users_by_box():
    found = {}

    def add(box, kind, el):
        found.setdefault(box, {"views": [], "levels": [], "grids": []})[kind].append(iid(el.Id))

    for v in collect(View):
        if v.IsTemplate:
            continue
        box = box_of(v, BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP)
        if box is not None:
            add(box, "views", v)
    for cls, kind in ((Level, "levels"), (Grid, "grids")):
        for d in collect(cls):
            box = box_of(d, BuiltInParameter.DATUM_VOLUME_OF_INTEREST)
            if box is not None:
                add(box, kind, d)
    return found


def rotation_deg(box):
    """Angle of the box's horizontal edges in [0, 90) degrees; None when its geometry has no line."""
    try:
        for g in box.get_Geometry(Options()):
            if isinstance(g, Line) and abs(g.Direction.Z) < 1e-6:
                a = math.degrees(math.atan2(g.Direction.Y, g.Direction.X)) % 90.0
                return round(0.0 if min(a, 90.0 - a) < 1e-3 else a, 3)
    except Exception:
        return None
    return None


users = users_by_box() if include_users else {}
rows = []
boxes = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_VolumeOfInterest).WhereElementIsNotElementType()
for b in boxes:
    n = name_of(b) or ""
    if name_part and name_part not in n.lower():
        continue
    d = {"id": iid(b.Id), "name": n}
    bb = b.get_BoundingBox(None)
    if bb is not None:
        d["min_mm"] = pt_mm(bb.Min)
        d["max_mm"] = pt_mm(bb.Max)
        d["size_mm"] = [round((bb.Max.X - bb.Min.X) * MM, 1), round((bb.Max.Y - bb.Min.Y) * MM, 1),
                        round((bb.Max.Z - bb.Min.Z) * MM, 1)]
    angle = rotation_deg(b)
    d["rotation_deg"] = angle
    d["rotated"] = bool(angle)
    if include_users:
        mine = users.get(d["id"], {"views": [], "levels": [], "grids": []})
        d["used_by"] = dict((k, {"count": len(v), "ids": sorted(v)[:cap], "truncated": len(v) > cap})
                            for k, v in mine.items())
    rows.append(d)

result = page(rows, key=lambda r: (r["name"].lower(), r["id"]), order="name", name="scope_boxes")
result["include_users"] = include_users
