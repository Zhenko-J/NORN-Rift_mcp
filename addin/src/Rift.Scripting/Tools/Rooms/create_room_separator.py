# rift-tool: write
# Draw room, space or area separation lines along a polyline in a plan view (rvt-mcp's create_room_separator).
# inputs: points_mm [[x, y], ...], view (default active), kind=room (room, space, area)
kind = arg("kind", "room") or "room"
if kind not in ("room", "space", "area"):
    raise ValueError("kind must be room, space or area, not '%s'" % kind)
v = require_document_view(arg("view"))
if not isinstance(v, ViewPlan):
    raise ValueError("view '%s' is a %s: separation lines are drawn in a plan view" % (v.Name, v.ViewType))
if kind == "area" and v.ViewType != ViewType.AreaPlan:
    raise ValueError("area boundary lines need an area plan; view '%s' is a %s (create_view an area plan)" % (v.Name, v.ViewType))
if kind != "area" and v.ViewType == ViewType.AreaPlan:
    raise ValueError("view '%s' is an area plan: pass kind 'area', or a floor plan for %s separators" % (v.Name, kind))
lv = v.GenLevel
if lv is None:
    raise ValueError("view '%s' has no level" % v.Name)
raw = arg("points_mm", required=True)
if len(raw) > 1000:
    raise ValueError("%d points: at most 1000 per call" % len(raw))
# the sketch plane is the level's: every point is brought to its elevation
z_mm = lv.ProjectElevation * MM
points = [pt(list(p)[:2], z_mm) for p in raw]
segments = lines(points)
with tx("create_room_separator"):
    sp = SketchPlane.Create(doc, lv.Id)
    made = []
    if kind == "area":
        for c in segments:
            made.append(doc.Create.NewAreaBoundaryLine(sp, c, v))
    else:
        arr = CurveArray()
        for c in segments:
            arr.Append(c)
        if kind == "room":
            mca = doc.Create.NewRoomBoundaryLines(sp, arr, v)
        else:
            mca = doc.Create.NewSpaceBoundaryLines(sp, arr, v)
        made = [mc for mc in mca]
result = {"kind": kind, "view": v.Name, "level": lv.Name, "created": listed(ids_of(made)),
          "length_mm": round(sum(c.Length for c in segments) * MM, 1)}
