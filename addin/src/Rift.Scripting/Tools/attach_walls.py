# rift-tool: write
# Attach the top or the base of walls to a roof, floor, ceiling or other wall, or detach them (Wall.AddAttachment, Revit
# 2024 and later; M8 modelling). inputs: walls, target, location=top, operation=attach
refs = arg("walls", required=True)
if len(refs) > 500:
    raise ValueError("%d walls: at most 500 per call" % len(refs))
walls = []
for ref in refs:
    w = element(ref, "wall")
    if not isinstance(w, Wall):
        raise ValueError("element %d is a %s, not a wall" % (iid(w.Id), cat_name(w)))
    walls.append(w)
target = element(arg("target", required=True), "target")
location_name = str(arg("location", "top") or "top")
if location_name not in ("top", "base"):
    raise ValueError("location must be top or base, not '%s'" % location_name)
location = AttachmentLocation.Top if location_name == "top" else AttachmentLocation.Base
operation = str(arg("operation", "attach") or "attach")
if operation not in ("attach", "detach"):
    raise ValueError("operation must be attach or detach, not '%s'" % operation)
if operation == "attach" and not Wall.IsValidTargetAttachment(doc, target.Id):
    raise ValueError("element %d (%s) is not a valid attachment target: a roof, floor, ceiling, wall or reference plane"
                     % (iid(target.Id), cat_name(target)))

changed = []
skipped = []
with tx("attach_walls"):
    for w in walls:
        attached = [iid(i) for i in w.GetAttachmentIds(location)]
        if operation == "attach":
            if iid(target.Id) in attached:
                skipped.append({"wall": iid(w.Id), "why": "already attached"})
                continue
            w.AddAttachment(target.Id, location)
        else:
            if iid(target.Id) not in attached:
                skipped.append({"wall": iid(w.Id), "why": "not attached to this target at the %s" % location_name})
                continue
            w.RemoveAttachment(target.Id, location)
        changed.append(w)
    doc.Regenerate()

heights = []
for w in changed[:200]:
    h = w.get_Parameter(BuiltInParameter.WALL_USER_HEIGHT_PARAM)
    heights.append({"wall": iid(w.Id), "height_mm": round(h.AsDouble() * MM, 1) if h is not None else None,
                    "attachments": [iid(i) for i in w.GetAttachmentIds(location)]})
result = {"operation": operation, "location": location_name, "target": iid(target.Id), "target_category": cat_name(target),
          "changed": listed(ids_of(changed)), "skipped": skipped[:200], "walls": heights}
