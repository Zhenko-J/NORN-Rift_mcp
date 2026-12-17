# rift-tool: write
# Create a fill pattern (M8, ADR-043): simple parallel lines, a crosshatch, or any pattern given as grids like the lines
# of a .pat definition (the definition is data passed here, never a file read). Lengths in mm: on paper for drafting
# patterns, real size for model patterns. inputs: name, target=drafting|model, kind=lines|crosshatch|grids,
# angle_deg, spacing_mm, spacing2_mm (crosshatch), grids [{angle_deg, origin_mm [u, v], shift_mm, offset_mm,
# segments_mm [dash, space, ...]}], orientation=to_view|to_host|as_text (drafting), overwrite=false
name = clean_text(arg("name", required=True), 250).strip()
TARGETS = {"drafting": FillPatternTarget.Drafting, "model": FillPatternTarget.Model}
ORIENT = {"to_view": FillPatternHostOrientation.ToView, "to_host": FillPatternHostOrientation.ToHost,
          "as_text": FillPatternHostOrientation.AsText}
target_key = arg("target", "drafting") or "drafting"
if target_key not in TARGETS:
    raise ValueError("target is drafting or model, not %r" % target_key)
orient_key = arg("orientation", "to_view") or "to_view"
if orient_key not in ORIENT:
    raise ValueError("orientation is to_view, to_host or as_text, not %r" % orient_key)
kind = arg("kind", "lines") or "lines"
if kind not in ("lines", "crosshatch", "grids"):
    raise ValueError("kind is lines, crosshatch or grids, not %r" % kind)
angle = math.radians(float(arg("angle_deg", 0.0) or 0.0))
spacing = arg("spacing_mm")
spacing2 = arg("spacing2_mm")
grid_items = arg("grids") or []
overwrite = bool(arg("overwrite", False))
if kind in ("lines", "crosshatch") and (spacing is None or float(spacing) <= 0):
    raise bad_argument("spacing_mm (positive) is required for kind %s" % kind)
if kind == "grids" and not grid_items:
    raise bad_argument("grids is required for kind grids: [{angle_deg, origin_mm, shift_mm, offset_mm, segments_mm}]")
grids = List[FillGrid]()
for g in grid_items:
    if not isinstance(g, dict) or g.get("offset_mm") is None or float(g["offset_mm"]) == 0:
        raise ValueError("each grid needs a non-zero offset_mm (the distance between its lines), not %r" % (g,))
    fg = FillGrid()
    fg.Angle = math.radians(float(g.get("angle_deg", 0.0) or 0.0))
    o = g.get("origin_mm") or [0.0, 0.0]
    fg.Origin = UV(float(o[0]) / MM, float(o[1]) / MM)
    fg.Shift = float(g.get("shift_mm", 0.0) or 0.0) / MM
    fg.Offset = float(g["offset_mm"]) / MM
    segs = g.get("segments_mm") or []
    if len(segs) % 2:
        raise ValueError("segments_mm alternates dash and space lengths (an even count, or none for a continuous line)")
    if segs:
        values = List[float]()
        for s in segs:
            values.Add(abs(float(s)) / MM)
        fg.SetSegments(values)
    grids.Add(fg)
target = TARGETS[target_key]
existing = FillPatternElement.GetFillPatternElementByName(doc, target, name)
if existing is not None and not overwrite:
    raise ValueError("%s fill pattern '%s' exists: pass overwrite true to redefine it" % (target_key, name))

with tx("create_fill_pattern"):
    if kind == "lines":
        fp = FillPattern(name, target, ORIENT[orient_key], angle, float(spacing) / MM)
    elif kind == "crosshatch":
        fp = FillPattern(name, target, ORIENT[orient_key], angle, float(spacing) / MM, float(spacing2 or spacing) / MM)
    else:
        fp = FillPattern(name, target, ORIENT[orient_key])
        fp.SetFillGrids(grids)
    if existing is not None:
        existing.SetFillPattern(fp)
        el = existing
    else:
        el = FillPatternElement.Create(doc, fp)

p = el.GetFillPattern()
result = {"id": iid(el.Id), "name": p.Name, "target": target_key, "redefined": existing is not None,
          "grid_count": p.GridCount, "orientation": str(p.HostOrientation)}
