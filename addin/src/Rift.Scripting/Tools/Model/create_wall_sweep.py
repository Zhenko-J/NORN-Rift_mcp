# rift-tool: write
# Add a wall sweep or a wall reveal to a wall (M8 modelling), horizontal at a height or vertical at a distance along the
# wall, on its exterior or interior side. inputs: wall, kind=sweep, type, orientation=horizontal, distance_mm,
# measured_from=base, side=exterior, offset_mm, flipped
wall = element(arg("wall", required=True), "wall")
if not isinstance(wall, Wall):
    raise ValueError("element %d is a %s, not a wall" % (iid(wall.Id), cat_name(wall)))
if not WallSweep.WallAllowsWallSweep(wall):
    raise ValueError("wall %d does not take sweeps or reveals (a curtain or stacked wall?)" % iid(wall.Id))
kind = str(arg("kind", "sweep") or "sweep")
if kind not in ("sweep", "reveal"):
    raise ValueError("kind must be sweep or reveal, not '%s'" % kind)
type_ref = arg("type")
cat_name_ost = "OST_Cornices" if kind == "sweep" else "OST_Reveals"
if type_ref:
    sweep_type = type_of(type_ref, cat=cat_name_ost, what="wall %s type" % kind)
else:
    tid = doc.GetDefaultElementTypeId(ElementTypeGroup.CorniceType if kind == "sweep" else ElementTypeGroup.RevealType)
    sweep_type = doc.GetElement(tid) if tid is not None and iid(tid) > 0 else None
    if sweep_type is None:
        found = list(FilteredElementCollector(doc).WhereElementIsElementType().OfCategory(getattr(BuiltInCategory, cat_name_ost)))
        if not found:
            raise ValueError("the document has no wall %s type" % kind)
        sweep_type = found[0]
orientation = str(arg("orientation", "horizontal") or "horizontal")
if orientation not in ("horizontal", "vertical"):
    raise ValueError("orientation must be horizontal or vertical, not '%s'" % orientation)
distance = float(arg("distance_mm", required=True))
if distance < 0:
    raise ValueError("distance_mm must be 0 or more")
measured = str(arg("measured_from", "base") or "base")
if measured not in ("base", "top"):
    raise ValueError("measured_from must be base or top, not '%s'" % measured)
side = str(arg("side", "exterior") or "exterior")
if side not in ("exterior", "interior"):
    raise ValueError("side must be exterior or interior, not '%s'" % side)
offset = float(arg("offset_mm", 0.0) or 0.0)
flipped = bool(arg("flipped", False))
if orientation == "vertical" and distance > wall.Location.Curve.Length * MM:
    raise ValueError("distance_mm %s is beyond the wall's %s mm length" % (distance, round(wall.Location.Curve.Length * MM, 1)))

info = WallSweepInfo(WallSweepType.Sweep if kind == "sweep" else WallSweepType.Reveal, orientation == "vertical")
info.Distance = distance / MM
info.DistanceMeasuredFrom = DistanceMeasuredFrom.Base if measured == "base" else DistanceMeasuredFrom.Top
info.WallSide = WallSide.Exterior if side == "exterior" else WallSide.Interior
info.WallOffset = offset / MM
info.IsProfileFlipped = flipped

with tx("create_wall_sweep"):
    sweep = WallSweep.Create(wall, sweep_type.Id, info)
    doc.Regenerate()

back = sweep.GetWallSweepInfo()
result = {"id": iid(sweep.Id), "kind": kind, "type": name_of(sweep_type), "type_id": iid(sweep_type.Id),
          "wall": iid(wall.Id), "hosts": [iid(i) for i in sweep.GetHostIds()][:50], "orientation": orientation,
          "distance_mm": round(back.Distance * MM, 1), "measured_from": str(back.DistanceMeasuredFrom).lower(),
          "side": str(back.WallSide).lower(), "offset_mm": round(back.WallOffset * MM, 1)}
