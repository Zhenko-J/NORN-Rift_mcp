# rift-tool: read
# Finishes of rooms: the finish parameters (floor, wall, ceiling, base) and, on request, the materials of the faces that
# bound each room with their areas in m2 (rvt-mcp's compute_room_finishes, answered in line, no file).
# inputs: rooms (ids, numbers or names; default every placed room), level, include_materials=true, limit, offset
from Autodesk.Revit.DB.Architecture import Room

SQM = 0.09290304
lv = level(arg("level")) if arg("level") else None
with_materials = bool(arg("include_materials", True))
refs = arg("rooms")
if refs is not None and not isinstance(refs, list):
    refs = [refs]
pool = [r for r in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType()
        if isinstance(r, Room)]


def room_name(r):
    p = r.get_Parameter(BuiltInParameter.ROOM_NAME)
    return p.AsString() if p is not None else None


def room_ref(ref):
    if is_id(ref):
        el = doc.GetElement(to_id(ref))
        if isinstance(el, Room):
            return el
    text = str(ref)
    for match in (lambda r: r.Number == text, lambda r: room_name(r) == text,
                  lambda r: (room_name(r) or "").lower() == text.lower()):
        found = [r for r in pool if match(r)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise refusal("ambiguous", "room '%s' is ambiguous (%d rooms match; pass the id)" % (text, len(found)),
                          candidates=candidate_rows(found))
    raise refusal("not_found", "room '%s' not found" % text)


if refs:
    rooms = {}
    for ref in refs:
        r = room_ref(ref)
        rooms[iid(r.Id)] = r
    rooms = list(rooms.values())
else:
    rooms = [r for r in pool if r.Location is not None and r.Area > 0]
if lv is not None:
    rooms = [r for r in rooms if iid(r.LevelId) == iid(lv.Id)]
rooms = sorted(rooms, key=lambda r: iid(r.Id))

# Geometry is computed for the rooms of the requested page only; page() below cuts the same slice.
limit = max(1, min(int(arg("limit", 500) or 500), 5000))
offset = max(0, int(arg("offset", 0) or 0))
on_page = set(iid(r.Id) for r in rooms[offset:offset + limit])

FINISHES = (("floor", "ROOM_FINISH_FLOOR"), ("wall", "ROOM_FINISH_WALL"), ("ceiling", "ROOM_FINISH_CEILING"),
            ("base", "ROOM_FINISH_BASE"))
opts = SpatialElementBoundaryOptions()
opts.SpatialElementBoundaryLocation = SpatialElementBoundaryLocation.Finish
calc = SpatialElementGeometryCalculator(doc, opts)
SURFACE = {"Side": "wall", "Bottom": "floor", "Top": "ceiling"}


def finish_params(r):
    d = {}
    for key, bip in FINISHES:
        try:
            p = r.get_Parameter(getattr(BuiltInParameter, bip))
            d[key] = p.AsString() if p is not None else None
        except Exception:
            d[key] = None
    return d


def materials_of(r):
    """{surface: {material: area ft2}} from the boundary faces of a placed, enclosed room."""
    acc = {}
    res = calc.CalculateSpatialElementGeometry(r)
    solid = res.GetGeometry()
    for face in solid.Faces:
        for info in res.GetBoundaryFaceInfo(face):
            surface = SURFACE.get(str(info.SubfaceType), str(info.SubfaceType).lower())
            try:
                area = info.GetSubface().Area
            except Exception:
                area = face.Area
            mat = "(none)"
            host = info.SpatialBoundaryElement
            linked = False
            try:
                linked = iid(host.LinkInstanceId) > 0
            except Exception:
                pass
            if linked:
                mat = "(linked element)"
            else:
                try:
                    bf = info.GetBoundingElementFace()
                    mid = bf.MaterialElementId if bf is not None else None
                    m = doc.GetElement(mid) if mid is not None and iid(mid) > 0 else None
                    if m is not None:
                        mat = name_of(m)
                    else:
                        hel = doc.GetElement(host.HostElementId)
                        mat = "(by category: %s)" % (cat_name(hel) or "?") if hel is not None else "(none)"
                except Exception:
                    pass
            by = acc.setdefault(surface, {})
            by[mat] = by.get(mat, 0.0) + area
    return acc


rows = []
n = len(on_page)
done = 0
for r in rooms:
    row = {"id": iid(r.Id), "number": r.Number, "name": room_name(r), "area_m2": round(r.Area * SQM, 3),
           "perimeter_mm": round(r.Perimeter * MM, 1)}
    if iid(r.Id) in on_page:
        lev = doc.GetElement(r.LevelId) if iid(r.LevelId) > 0 else None
        row["level"] = name_of(lev) if lev is not None else None
        row["finishes"] = finish_params(r)
        if with_materials:
            if r.Location is None or r.Area <= 0:
                row["materials"] = None
                row["materials_note"] = "room unplaced or not enclosed: no bounding faces"
            else:
                try:
                    acc = materials_of(r)
                    row["materials"] = dict((s, sorted([{"material": k, "area_m2": round(v * SQM, 3)} for k, v in m.items()],
                                                       key=lambda d: -d["area_m2"])) for s, m in acc.items())
                except Exception as e:
                    row["materials"] = None
                    row["materials_note"] = "Revit could not compute the room geometry: %s" % getattr(e, "Message", str(e))
        done += 1
        if n > 50 and done % 25 == 0:
            report_progress(int(100.0 * done / n), "room finishes %d/%d" % (done, n))
    rows.append(row)
result = page(rows, name="rooms")
