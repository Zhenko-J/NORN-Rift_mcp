# rift-tool: read
# Elements whose bounding box intersects, or lies inside, a box given by two corners or by a room's bounding box
# (rvt-mcp's find_elements_in_volume). inputs: min_mm, max_mm, room, categories [..], mode intersects | inside, limit, offset
room_ref = arg("room")
lo_in, hi_in = arg("min_mm"), arg("max_mm")
mode = str(arg("mode", "intersects") or "intersects")
if mode not in ("intersects", "inside"):
    raise ValueError("mode is intersects or inside, not %r" % mode)
cats = [category(c) for c in (arg("categories") or [])]

room = None
if room_ref is not None and room_ref != "":
    if lo_in is not None or hi_in is not None:
        raise ValueError("pass either room or min_mm and max_mm, not both")
    rooms = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType())
    if is_id(room_ref):
        room = element(room_ref, "room")
    else:
        text = str(room_ref)
        by_number = [r for r in rooms if getattr(r, "Number", None) == text]
        by_name = [r for r in rooms if (r.get_Parameter(BuiltInParameter.ROOM_NAME).AsString() if r.get_Parameter(BuiltInParameter.ROOM_NAME) else None) == text]
        found = by_number or by_name
        if len(found) > 1:
            raise refusal("ambiguous", "room '%s' is ambiguous (%d rooms): pass the id" % (text, len(found)),
                          candidates=candidate_rows(found))
        if not found:
            raise refusal("not_found", "room '%s' not found (by number or name)" % text)
        room = found[0]
    if room.Category is None or iid(room.Category.Id) != iid(Category.GetCategory(doc, BuiltInCategory.OST_Rooms).Id):
        raise ValueError("element %d is not a room" % iid(room.Id))
    bb = room.get_BoundingBox(None)
    if bb is None or getattr(room, "Area", 0) <= 0:
        raise ValueError("room %d is not placed or not enclosed: it has no volume to search" % iid(room.Id))
    lo, hi = bb.Min, bb.Max
else:
    if lo_in is None or hi_in is None:
        raise ValueError("pass min_mm and max_mm (two opposite corners [x, y, z] in mm), or room")
    p, q = pt(lo_in), pt(hi_in)
    lo = XYZ(min(p.X, q.X), min(p.Y, q.Y), min(p.Z, q.Z))
    hi = XYZ(max(p.X, q.X), max(p.Y, q.Y), max(p.Z, q.Z))
if hi.X - lo.X < 1e-6 or hi.Y - lo.Y < 1e-6 or hi.Z - lo.Z < 1e-6:
    raise ValueError("the box is flat: give it a size along x, y and z")

outline = Outline(lo, hi)
box_filter = BoundingBoxIntersectsFilter(outline) if mode == "intersects" else BoundingBoxIsInsideFilter(outline)
col = FilteredElementCollector(doc).WhereElementIsNotElementType()
if cats:
    cat_ids = List[ElementId]()
    for c in cats:
        cat_ids.Add(c.Id)
    col = col.WherePasses(ElementMulticategoryFilter(cat_ids))
col = col.WherePasses(box_filter)

rows = []
for el in col:
    if el.Category is None or (room is not None and iid(el.Id) == iid(room.Id)):
        continue
    if isinstance(el, View):
        continue
    rows.append(summary(el))
result = page(rows, name="elements")
result.update({"mode": mode, "min_mm": pt_mm(lo), "max_mm": pt_mm(hi),
               "room": summary(room) if room is not None else None,
               "categories": [c.Name for c in cats] or None,
               "method": "bounding boxes in model coordinates (BoundingBox%sFilter); an element's box may intersect while its "
                         "solid does not" % ("Intersects" if mode == "intersects" else "IsInside")})
