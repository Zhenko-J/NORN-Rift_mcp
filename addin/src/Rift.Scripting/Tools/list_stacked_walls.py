# rift-tool: read
# Stacked wall types with their instance count and the basic wall types they stack, bottom up, read from one of their
# instances (Revit's API does not expose a stacked type's composition itself); or, for one stacked wall, its member
# walls with type and heights (M8 modelling). inputs: wall, limit, offset
wall_ref = arg("wall")


def members_of(w):
    rows = []
    for i in w.GetStackedWallMemberIds():
        m = doc.GetElement(i)
        bb = m.get_BoundingBox(None)
        rows.append({"id": iid(m.Id), "type": name_of(m.WallType), "type_id": iid(m.WallType.Id),
                     "width_mm": round(m.Width * MM, 1),
                     "bottom_mm": round(bb.Min.Z * MM, 1) if bb is not None else None,
                     "height_mm": round((bb.Max.Z - bb.Min.Z) * MM, 1) if bb is not None else None})
    return sorted(rows, key=lambda r: (r["bottom_mm"] is None, r["bottom_mm"]))


if wall_ref is not None and wall_ref != "":
    w = element(wall_ref, "wall")
    if not isinstance(w, Wall) or not w.IsStackedWall:
        raise ValueError("element %d is not a stacked wall" % iid(w.Id))
    rows = members_of(w)
    result = page(rows, key=lambda r: (r["bottom_mm"] is None, r["bottom_mm"]), order="bottom", name="members")
    result["wall"] = iid(w.Id)
    result["type"] = name_of(w.WallType)
else:
    instances = {}
    for w in collect(Wall):
        if w.IsStackedWall:
            instances.setdefault(iid(w.WallType.Id), []).append(w)
    rows = []
    for t in collect(WallType):
        if t.Kind != WallKind.Stacked:
            continue
        mine = instances.get(iid(t.Id), [])
        d = {"id": iid(t.Id), "name": name_of(t), "instances": len(mine)}
        if mine:
            sample = min(mine, key=lambda w: iid(w.Id))
            d["read_from_wall"] = iid(sample.Id)
            d["members_bottom_up"] = [{"type": r["type"], "type_id": r["type_id"], "height_mm": r["height_mm"],
                                        "width_mm": r["width_mm"]} for r in members_of(sample)]
        else:
            d["members_bottom_up"] = None
        rows.append(d)
    result = page(rows, key=lambda r: (r["name"] or "").lower(), order="name", name="stacked_types")
