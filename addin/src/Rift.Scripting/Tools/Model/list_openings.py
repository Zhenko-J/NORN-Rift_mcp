# rift-tool: read
# Openings cut by sketch (shafts, floor, roof and ceiling openings, rectangular wall openings, beam and column
# openings) with their host and extents in mm, paged (M8 modelling). Openings that are door or window families are not
# Opening elements: find_elements lists them. inputs: kind, host, limit, offset
KIND_BY_CATEGORY = {
    "OST_ShaftOpening": "shaft", "OST_FloorOpening": "floor", "OST_RoofOpening": "roof",
    "OST_CeilingOpening": "ceiling", "OST_SWallRectOpening": "wall", "OST_StructuralFramingOpening": "beam",
    "OST_ColumnOpening": "column",
}
kinds = dict((category_id(getattr(BuiltInCategory, k)), v) for k, v in KIND_BY_CATEGORY.items())
want_kind = arg("kind")
if want_kind and want_kind not in KIND_BY_CATEGORY.values():
    raise ValueError("kind must be one of %s, not '%s'" % (", ".join(sorted(set(KIND_BY_CATEGORY.values()))), want_kind))
host_ref = arg("host")
want_host = iid(element(host_ref, "host").Id) if host_ref is not None and host_ref != "" else None


def level_of(el, bip):
    p = el.get_Parameter(bip)
    if p is None:
        return None
    lid = p.AsElementId()
    return name_of(doc.GetElement(lid)) if lid is not None and iid(lid) > 0 else None


rows = []
for o in collect(Opening):
    k = kinds.get(iid(o.Category.Id)) if o.Category is not None else None
    k = k or "other"
    if want_kind and k != want_kind:
        continue
    h = o.Host
    if want_host is not None and (h is None or iid(h.Id) != want_host):
        continue
    d = {"id": iid(o.Id), "kind": k, "category": cat_name(o), "host": iid(h.Id) if h is not None else None,
         "host_category": cat_name(h) if h is not None else None, "rectangular": o.IsRectBoundary}
    if k == "shaft":
        d["base_level"] = level_of(o, BuiltInParameter.WALL_BASE_CONSTRAINT)
        d["top_level"] = level_of(o, BuiltInParameter.WALL_HEIGHT_TYPE)
    if o.IsRectBoundary:
        d["corners_mm"] = [pt_mm(p) for p in o.BoundaryRect]
    else:
        d["boundary_curves"] = o.BoundaryCurves.Size if o.BoundaryCurves is not None else None
    bb = o.get_BoundingBox(None)
    if bb is not None:
        d["min_mm"] = pt_mm(bb.Min)
        d["max_mm"] = pt_mm(bb.Max)
    rows.append(d)

result = page(rows, order="id", name="openings")
