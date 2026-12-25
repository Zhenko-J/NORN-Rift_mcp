# rift-tool: read
# Boundary loops of rooms (segments with their bounding element) and, on request, their doors and windows (rvt-mcp's
# get_room_boundaries and get_room_openings). inputs: rooms (ids, unique ids, numbers or names), location=finish,
# include_openings, max_points=64 (a curved segment returns points_mm; an arc also center_mm, radius_mm and mid_mm)
from Autodesk.Revit.DB.Architecture import Room

SQM = 0.09290304
LOCATIONS = {"finish": "Finish", "center": "Center", "core_center": "CoreCenter", "core_boundary": "CoreBoundary"}
refs = arg("rooms", required=True)
if not isinstance(refs, list):
    refs = [refs]
loc = arg("location", "finish") or "finish"
if loc not in LOCATIONS:
    raise ValueError("location must be one of %s, not '%s'" % (", ".join(sorted(LOCATIONS)), loc))
with_openings = bool(arg("include_openings", False))
max_points = int(arg("max_points", 64) or 64)
if max_points < 3 or max_points > 1000:
    raise ValueError("max_points must be between 3 and 1000, not %d" % max_points)
pool = [r for r in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType()
        if isinstance(r, Room)]


def room_name(r):
    p = r.get_Parameter(BuiltInParameter.ROOM_NAME)
    return p.AsString() if p is not None else None


def room_ref(ref):
    """A room by id, then by unique id, then by number, then by name (exact, then case-insensitive)."""
    if is_id(ref):
        el = doc.GetElement(to_id(ref))
        if isinstance(el, Room):
            return el
    text = str(ref)
    if "-" in text:
        try:
            el = doc.GetElement(text)
        except Exception:
            el = None
        if isinstance(el, Room):
            return el
    for match in (lambda r: r.Number == text, lambda r: room_name(r) == text,
                  lambda r: (room_name(r) or "").lower() == text.lower()):
        found = [r for r in pool if match(r)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise refusal("ambiguous", "room '%s' is ambiguous (%d rooms match; pass the id)" % (text, len(found)),
                          candidates=candidate_rows(found))
    raise refusal("not_found", "room '%s' not found" % text)


rooms = []
seen = set()
for ref in refs:
    r = room_ref(ref)
    if iid(r.Id) not in seen:
        seen.add(iid(r.Id))
        rooms.append(r)
opts = SpatialElementBoundaryOptions()
opts.SpatialElementBoundaryLocation = getattr(SpatialElementBoundaryLocation, LOCATIONS[loc])

inserts = []
if with_openings:
    for bic in (BuiltInCategory.OST_Doors, BuiltInCategory.OST_Windows):
        for fi in FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType():
            if isinstance(fi, FamilyInstance):
                inserts.append(fi)


def side_rooms(fi, ph):
    """(from_room, to_room) of a door or window in phase ph; the phase variant raises outside the element's phases."""
    out = []
    for getter, prop in (("get_FromRoom", "FromRoom"), ("get_ToRoom", "ToRoom")):
        r = None
        try:
            r = getattr(fi, getter)(ph) if ph is not None else getattr(fi, prop)
        except Exception:
            try:
                r = getattr(fi, prop)
            except Exception:
                r = None
        out.append(r)
    return out


out = []
for r in rooms:
    pid = r.get_Parameter(BuiltInParameter.ROOM_PHASE).AsElementId()
    ph = doc.GetElement(pid) if pid is not None and iid(pid) > 0 else None
    row = {"id": iid(r.Id), "unique_id": r.UniqueId, "number": r.Number, "name": room_name(r), "phase": name_of(ph) if ph is not None else None,
           "area_m2": round(r.Area * SQM, 3), "perimeter_mm": round(r.Perimeter * MM, 1), "loops": []}
    if r.Location is None:
        row["status"] = "unplaced"
    elif r.Area <= 0:
        row["status"] = "not_enclosed"
    else:
        row["status"] = "placed"
    if row["status"] == "placed":
        row["loops"] = boundary_loops(r, opts, max_points)
    if with_openings:
        walls = set(s["element_id"] for loop in row["loops"] for s in loop["segments"] if s["kind"] == "wall")
        ops = []
        for fi in inserts:
            fr, to = side_rooms(fi, ph)
            hits = [x for x in (fr, to) if x is not None and iid(x.Id) == iid(r.Id)]
            if not hits:
                continue
            host = fi.Host
            sym = fi.Symbol
            ops.append({"id": iid(fi.Id), "category": cat_name(fi), "family": name_of(sym.Family) if sym is not None else None,
                        "type": name_of(sym) if sym is not None else None, "host_id": iid(host.Id) if host is not None else None,
                        "in_bounding_wall": host is not None and iid(host.Id) in walls,
                        "from_room": iid(fr.Id) if fr is not None else None, "to_room": iid(to.Id) if to is not None else None})
        row["openings"] = sorted(ops, key=lambda d: d["id"])
    out.append(row)
result = {"location": loc, "rooms": out, "count": len(out)}
