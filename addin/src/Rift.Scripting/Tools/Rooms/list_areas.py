# rift-tool: read
# Areas of the document with scheme, level, number, name, area and perimeter (rvt-mcp's list_areas) and, on request, their
# boundary loops, as get_room_boundaries gives them. inputs: scheme, level, include_parameters=false, names,
# include_boundaries=false, limit, offset
SQM = 0.09290304
schemes = list(collect(AreaScheme))
sc = find_one(schemes, arg("scheme"), "area scheme") if arg("scheme") else None
lv = level(arg("level")) if arg("level") else None
include = bool(arg("include_parameters", False))
names = set(str(n) for n in (arg("names") or []))
with_boundaries = bool(arg("include_boundaries", False))


def text_param(el, bip):
    try:
        p = el.get_Parameter(bip)
        return p.AsString() if p is not None else None
    except Exception:
        return None


def scheme_of(a):
    try:
        return a.AreaScheme
    except Exception:
        return None


def area_row(a):
    scheme = scheme_of(a)
    lev = doc.GetElement(a.LevelId) if iid(a.LevelId) > 0 else None
    if a.Location is None:
        st = "unplaced"
    elif a.Area > 0:
        st = "placed"
    else:
        st = "not_enclosed"
    row = {"id": iid(a.Id), "unique_id": a.UniqueId, "number": a.Number, "name": text_param(a, BuiltInParameter.ROOM_NAME), "status": st,
           "scheme": name_of(scheme) if scheme is not None else None,
           "gross_building_area": bool(scheme.IsGrossBuildingArea) if scheme is not None else None,
           "level": name_of(lev) if lev is not None else None, "level_id": iid(lev.Id) if lev is not None else None,
           "area_m2": round(a.Area * SQM, 3), "perimeter_mm": round(a.Perimeter * MM, 1),
           "location_mm": pt_mm(a.Location.Point) if a.Location is not None else None}
    if include:
        ps = parameters(a)
        row["parameters"] = [p for p in ps if p["name"] in names] if names else ps
    if with_boundaries:
        row["loops"] = boundary_loops(a, opts) if st == "placed" else []
    return row


opts = SpatialElementBoundaryOptions()
found = []
for a in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Areas).WhereElementIsNotElementType():
    if not isinstance(a, Area):
        continue
    if sc is not None:
        scheme = scheme_of(a)
        if scheme is None or iid(scheme.Id) != iid(sc.Id):
            continue
    if lv is not None and iid(a.LevelId) != iid(lv.Id):
        continue
    found.append(a)
# The page is cut first: only its areas are read in full.
result = page(found, key=lambda a: iid(a.Id), name="areas")
result["areas"] = [area_row(a) for a in result["areas"]]
