# rift-tool: read
# Areas of the document with scheme, level, number, name, area and perimeter (rvt-mcp's list_areas).
# inputs: scheme, level, include_parameters=false, limit, offset
SQM = 0.09290304
schemes = list(collect(AreaScheme))
sc = find_one(schemes, arg("scheme"), "area scheme") if arg("scheme") else None
lv = level(arg("level")) if arg("level") else None
include = bool(arg("include_parameters", False))


def text_param(el, bip):
    try:
        p = el.get_Parameter(bip)
        return p.AsString() if p is not None else None
    except Exception:
        return None


rows = []
for a in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Areas).WhereElementIsNotElementType():
    if not isinstance(a, Area):
        continue
    try:
        scheme = a.AreaScheme
    except Exception:
        scheme = None
    if sc is not None and (scheme is None or iid(scheme.Id) != iid(sc.Id)):
        continue
    if lv is not None and iid(a.LevelId) != iid(lv.Id):
        continue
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
        row["parameters"] = parameters(a)
    rows.append(row)
result = page(rows, name="areas")
