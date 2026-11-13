# rift-tool: write
# Create an HVAC zone on a level (Document.NewZone), or add or remove MEP spaces in a zone (Zone.AddSpaces,
# RemoveSpaces; M8). Spaces are placed by create_room kind space. inputs: operation (create | add | remove), zone, level,
# phase, name, space_ids
from Autodesk.Revit.DB.Mechanical import Space, SpaceSet, Zone

# Document.NewZone is gone from the 2027 API (zones come with zone equipment there): read by name, create refused there
new_zone = getattr(doc.Create, "NewZone", None)


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def state(z):
    spaces = sorted(iid(s.Id) for s in (safe(lambda: list(z.Spaces), []) or []))
    lv = safe(lambda: doc.GetElement(z.LevelId))
    return {"id": iid(z.Id), "name": name_of(z), "level": name_of(lv) if lv is not None else None,
            "space_ids": spaces, "area_m2": safe(lambda: round(z.Area * MM * MM / 1e6, 2))}


operation = arg("operation", required=True)
if operation not in ("create", "add", "remove"):
    raise ValueError("operation must be create, add or remove")
spaces = []
for ref in arg("space_ids") or []:
    s = element(ref, "space")
    if not isinstance(s, Space):
        raise ValueError("element %d (%s) is not an MEP space" % (iid(s.Id), cat_name(s)))
    if all(iid(x.Id) != iid(s.Id) for x in spaces):
        spaces.append(s)
zone = lvl = ph = None
name = clean_text(arg("name"), 255) if arg("name") else None
if operation == "create":
    if new_zone is None:
        raise ValueError("this Revit year has no Document.NewZone: create the zone in Revit, then use add or remove")
    lvl = level(arg("level", required=True))
    ph = phase(arg("phase")) if arg("phase") else list(doc.Phases)[-1]
    if name is not None and any(name_of(z) == name for z in collect(Zone)):
        raise ValueError("a zone named '%s' exists already" % name)
else:
    zone = find_one(collect(Zone), arg("zone", required=True), "zone")
    if not spaces:
        raise ValueError("%s needs space_ids" % operation)
    inside = set(iid(s.Id) for s in (safe(lambda: list(zone.Spaces), []) or []))
    if operation == "remove":
        missing = [iid(s.Id) for s in spaces if iid(s.Id) not in inside]
        if missing:
            raise ValueError("spaces %s are not in zone '%s'" % (missing, name_of(zone)))
before = state(zone) if zone is not None else None
ss = SpaceSet()
for s in spaces:
    ss.Insert(s)
with tx("edit_mep_zone"):
    try:
        if operation == "create":
            zone = new_zone(lvl, ph)
            if name is not None:
                zone.Name = name
            ok = zone.AddSpaces(ss) if spaces else True
        elif operation == "add":
            ok = zone.AddSpaces(ss)
        else:
            ok = zone.RemoveSpaces(ss)
    except Exception as e:
        raise ValueError("Revit refused %s on the zone: %s" % (operation, getattr(e, "Message", e)))
    if not ok:
        raise ValueError("Revit refused to %s the spaces (a space must be on the zone's level and phase)" % operation)
    doc.Regenerate()
    after = state(zone)
result = {"operation": operation, "before": before, "zone": after}
