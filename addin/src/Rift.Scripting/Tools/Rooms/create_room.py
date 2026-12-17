# rift-tool: write
# Create a room (or an MEP space) at a point, or one in every enclosed circuit of a level that has none (rvt-mcp's
# create_room, create_space, auto_create_rooms_from_walls). inputs: level, at_mm, name, number, phase, kind=room,
# all_enclosed=false, max_created=500
from Autodesk.Revit.DB.Architecture import Room
from Autodesk.Revit.DB.Mechanical import Space

SQM = 0.09290304
lv = level(arg("level", required=True))
kind = arg("kind", "room") or "room"
if kind not in ("room", "space"):
    raise ValueError("kind must be 'room' or 'space', not '%s'" % kind)
all_enclosed = bool(arg("all_enclosed", False))
at = arg("at_mm")
if all_enclosed and at is not None:
    raise ValueError("pass either at_mm (one %s) or all_enclosed (one per enclosed circuit), not both" % kind)
if not all_enclosed and at is None:
    raise bad_argument("at_mm is required (or pass all_enclosed true)")
name = clean_text(arg("name"), 200) if arg("name") else None
number = clean_text(arg("number"), 100) if arg("number") else None
if all_enclosed and number:
    raise ValueError("number cannot be given with all_enclosed: every %s needs its own number" % kind)
max_created = int(arg("max_created", 500) or 500)
if max_created < 1:
    raise ValueError("max_created must be 1 or more")
explicit_phase = phase(arg("phase")) if arg("phase") else None
cls = Room if kind == "room" else Space
bic = BuiltInCategory.OST_Rooms if kind == "room" else BuiltInCategory.OST_MEPSpaces
existing = [e for e in FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType() if isinstance(e, cls)]
if number and any(e.Number == number for e in existing):
    raise ValueError("a %s numbered '%s' already exists" % (kind, number))


def plan_phase(lv):
    """The phase of a floor plan of the level (the active view first), else the last phase of the project."""
    candidates = []
    av = doc.ActiveView
    if isinstance(av, ViewPlan):
        candidates.append(av)
    candidates += [x for x in collect(ViewPlan) if not x.IsTemplate and x.ViewType == ViewType.FloorPlan]
    for x in candidates:
        try:
            if x.GenLevel is None or iid(x.GenLevel.Id) != iid(lv.Id):
                continue
            p = x.get_Parameter(BuiltInParameter.VIEW_PHASE)
            if p is not None and iid(p.AsElementId()) > 0:
                return doc.GetElement(p.AsElementId())
        except Exception:
            pass
    phases = list(doc.Phases)
    if not phases:
        raise ValueError("the document has no phase")
    return phases[-1]


ph = explicit_phase if explicit_phase is not None else plan_phase(lv)
uv = UV(float(at[0]) / MM, float(at[1]) / MM) if at is not None else None
if at is not None and len(list(at)) not in (2, 3):
    raise ValueError("at_mm is [x, y] in mm, not %r" % (at,))


def element_phase_id(e):
    p = e.get_Parameter(BuiltInParameter.ROOM_PHASE)
    return p.AsElementId() if p is not None else None


def name_it(e, text):
    p = e.get_Parameter(BuiltInParameter.ROOM_NAME)
    if p is not None and not p.IsReadOnly:
        p.Set(text)
    else:
        e.Name = text


def row(e):
    return {"id": iid(e.Id), "number": e.Number, "name": e.get_Parameter(BuiltInParameter.ROOM_NAME).AsString(),
            "area_m2": round(e.Area * SQM, 3), "enclosed": e.Area > 0}


warnings = []
created = []
skipped_occupied = 0
with tx("create_room"):
    if all_enclosed:
        # PlanTopology needs an open transaction even to read; circuits are counted before anything is created.
        topo = doc.get_PlanTopology(lv, ph)
        free = []
        z = lv.ProjectElevation + 1.0
        for c in topo.Circuits:
            if kind == "room":
                if c.IsRoomLocated:
                    skipped_occupied += 1
                    continue
            else:
                # to check in Revit: the room topology gives the circuits of spaces too (space separators aside)
                inside = c.GetPointInside()
                if doc.GetSpaceAtPoint(XYZ(inside.U, inside.V, z), ph) is not None:
                    skipped_occupied += 1
                    continue
            free.append(c)
        if len(free) > max_created:
            raise ValueError("%d enclosed circuits have no %s on level '%s' in phase '%s', more than max_created %d: "
                             "raise max_created or place them one by one" % (len(free), kind, lv.Name, name_of(ph), max_created))
        for c in free:
            if kind == "room":
                e = doc.Create.NewRoom(ph)
                doc.Create.NewRoom(e, c)
            else:
                e = doc.Create.NewSpace(lv, ph, c.GetPointInside())
            if name:
                name_it(e, name)
            created.append(e)
        if not free:
            warnings.append("no enclosed circuit without a %s on level '%s' in phase '%s'" % (kind, lv.Name, name_of(ph)))
    else:
        if kind == "room":
            e = doc.Create.NewRoom(lv, uv)
            got = element_phase_id(e)
            if got is not None and iid(got) != iid(ph.Id):
                # to check in Revit: the phase NewRoom(Level, UV) gives the room, and whether ROOM_PHASE can be set
                p = e.get_Parameter(BuiltInParameter.ROOM_PHASE)
                if explicit_phase is None:
                    warnings.append("Revit placed the room in phase '%s'" % name_of(doc.GetElement(got)))
                elif p is not None and not p.IsReadOnly:
                    p.Set(ph.Id)
                else:
                    raise ValueError("Revit places this room in phase '%s', not '%s': use all_enclosed with that phase, "
                                     "or place it from a plan of phase '%s'" % (name_of(doc.GetElement(got)), name_of(ph), name_of(ph)))
        else:
            e = doc.Create.NewSpace(lv, ph, uv)
        if name:
            name_it(e, name)
        if number:
            e.Number = number
        created.append(e)
    doc.Regenerate()
    rows = [row(e) for e in created]
    got = element_phase_id(created[0]) if created else None
    phase_name = name_of(doc.GetElement(got)) if got is not None and iid(got) > 0 else name_of(ph)
    for r in rows:
        if not r["enclosed"]:
            warnings.append("%s %s is not in an enclosed region (area 0)" % (kind, r["number"]))
result = {"kind": kind, "level": lv.Name, "phase": phase_name, "created": listed(ids_of(created)),
          "rooms": rows[:50], "skipped_occupied": skipped_occupied, "warnings": warnings[:50]}
