# rift-tool: read
# Rooms of the document with status, level, phase, number, name, area, perimeter and volume (rvt-mcp's list_rooms and
# export_room_data). inputs: level, phase, status=all, include_parameters=false, names, limit, offset
from Autodesk.Revit.DB.Architecture import Room

SQM = 0.09290304
CUM = 0.028316846592
STATUSES = ("all", "placed", "unplaced", "not_enclosed", "redundant")
lv = level(arg("level")) if arg("level") else None
ph = phase(arg("phase")) if arg("phase") else None
status = arg("status", "all") or "all"
if status not in STATUSES:
    raise ValueError("status must be one of %s, not '%s'" % (", ".join(STATUSES), status))
include = bool(arg("include_parameters", False))
names = set(str(n) for n in (arg("names") or []))


def failure_guid(member):
    try:
        return str(getattr(BuiltInFailures.RoomFailures, member).Guid)
    except Exception:
        return None


# A placed room of area 0 is either outside every enclosed region or a second room in an occupied region: Revit says
# which in its warnings (definition ids first, English text as a fallback since the text follows the UI language).
# to check in Revit: BuiltInFailures.RoomFailures.RoomsInSameRegionRooms is the 'multiple rooms in one region' warning
NOT_ENCLOSED = failure_guid("RoomNotEnclosed")
REDUNDANT = failure_guid("RoomsInSameRegionRooms")
not_enclosed = set()
redundant = set()
for w in doc.GetWarnings():
    try:
        g = str(w.GetFailureDefinitionId().Guid)
        text = (w.GetDescriptionText() or "").lower()
        failing = [iid(i) for i in w.GetFailingElements()]
    except Exception:
        continue
    if (REDUNDANT is not None and g == REDUNDANT) or "same enclosed region" in text:
        redundant.update(failing)
    elif (NOT_ENCLOSED is not None and g == NOT_ENCLOSED) or "not in a properly enclosed region" in text:
        not_enclosed.update(failing)


def room_status(r):
    if r.Location is None:
        return "unplaced"
    if r.Area > 0:
        return "placed"
    if iid(r.Id) in redundant:
        return "redundant"
    return "not_enclosed"


def text_param(el, bip):
    try:
        p = el.get_Parameter(bip)
        return p.AsString() if p is not None else None
    except Exception:
        return None


def room_phase_id(r):
    try:
        p = r.get_Parameter(BuiltInParameter.ROOM_PHASE)
        return p.AsElementId() if p is not None else None
    except Exception:
        return None


def room_row(r):
    pid = room_phase_id(r)
    lev = doc.GetElement(r.LevelId) if iid(r.LevelId) > 0 else None
    pel = doc.GetElement(pid) if pid is not None and iid(pid) > 0 else None
    row = {"id": iid(r.Id), "unique_id": r.UniqueId, "number": r.Number, "name": text_param(r, BuiltInParameter.ROOM_NAME),
           "status": room_status(r),
           "level": name_of(lev) if lev is not None else None, "level_id": iid(lev.Id) if lev is not None else None,
           "phase": name_of(pel) if pel is not None else None,
           "area_m2": round(r.Area * SQM, 3), "perimeter_mm": round(r.Perimeter * MM, 1),
           "volume_m3": round(r.Volume * CUM, 3), "unbounded_height_mm": round(r.UnboundedHeight * MM, 1),
           "location_mm": pt_mm(r.Location.Point) if r.Location is not None else None,
           "department": text_param(r, BuiltInParameter.ROOM_DEPARTMENT)}
    if include:
        ps = parameters(r)
        row["parameters"] = [p for p in ps if p["name"] in names] if names else ps
    return row


found = []
for r in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType():
    if not isinstance(r, Room):
        continue
    if lv is not None and iid(r.LevelId) != iid(lv.Id):
        continue
    if ph is not None:
        pid = room_phase_id(r)
        if pid is None or iid(pid) != iid(ph.Id):
            continue
    if status != "all" and room_status(r) != status:
        continue
    found.append(r)
# The page is cut first: only its rooms are read in full.
result = page(found, key=lambda r: iid(r.Id), name="rooms")
result["rooms"] = [room_row(r) for r in result["rooms"]]
