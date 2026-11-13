# rift-tool: read
# The grid of a curtain wall (M8 modelling): counts, then one page of its grid lines (U and V, with their position along
# the wall or height above its base), its panels (type, family, the grid lines they sit between) or its mullions.
# inputs: wall, part=lines, limit, offset

from System.Runtime.CompilerServices import StrongBox

wall = element(arg("wall", required=True), "wall")
if not isinstance(wall, Wall) or wall.CurtainGrid is None:
    raise ValueError("element %d is not a curtain wall (no curtain grid)" % iid(wall.Id))
part = str(arg("part", "lines") or "lines")
if part not in ("lines", "panels", "mullions"):
    raise ValueError("part must be lines, panels or mullions, not '%s'" % part)
grid = wall.CurtainGrid
curve = wall.Location.Curve
lv = doc.GetElement(wall.LevelId)
offset = wall.get_Parameter(BuiltInParameter.WALL_BASE_OFFSET)
base_z = lv.ProjectElevation + (offset.AsDouble() if offset is not None else 0.0)


def along(p):
    """Distance along the wall's location line from its start to the projection of p, mm."""
    ir = curve.Project(XYZ(p.X, p.Y, curve.GetEndPoint(0).Z))
    if ir is None:
        return None
    return round(curve.ComputeNormalizedParameter(ir.Parameter) * curve.Length * MM, 1)


def line_row(gl, family):
    full = gl.FullCurve
    a, b = full.GetEndPoint(0), full.GetEndPoint(1)
    horizontal = abs(a.Z - b.Z) < 1e-6
    mid = full.Evaluate(0.5, True)
    return {"id": iid(gl.Id), "grid": family, "orientation": "horizontal" if horizontal else "vertical",
            "position_mm": round((mid.Z - base_z) * MM, 1) if horizontal else along(mid),
            "measured_from": "wall base" if horizontal else "wall start", "locked": gl.Lock,
            "segments": gl.AllSegmentCurves.Size, "existing_segments": gl.ExistingSegmentCurves.Size,
            "skipped_segments": gl.SkippedSegmentCurves.Size}


def ref_lines(panel):
    """The U and V grid lines a panel sits on. Panel.GetRefGridLines(ref ElementId, ref ElementId) takes its two by-ref
    arguments as StrongBoxes in IronPython 3.4 (the call without them raises "takes exactly 2 arguments")."""
    u_box = StrongBox[ElementId](ElementId.InvalidElementId)
    v_box = StrongBox[ElementId](ElementId.InvalidElementId)
    try:
        panel.GetRefGridLines(u_box, v_box)
    except Exception:
        return [None, None]
    found = []
    for box in (u_box, v_box):
        value = box.Value
        found.append(iid(value) if value is not None and iid(value) > 0 else None)
    return found


summary = {"wall": iid(wall.Id), "type": name_of(wall.WallType), "u_lines": grid.NumULines, "v_lines": grid.NumVLines,
           "panels": grid.NumPanels, "mullions": len(list(grid.GetMullionIds())), "cells": len(list(grid.GetCurtainCells())),
           "length_mm": round(curve.Length * MM, 1), "base_elevation_mm": round(base_z * MM, 1)}
rows = []
if part == "lines":
    for family, ids in (("u", grid.GetUGridLineIds()), ("v", grid.GetVGridLineIds())):
        for i in ids:
            rows.append(line_row(doc.GetElement(i), family))
elif part == "panels":
    for i in grid.GetPanelIds():
        p = doc.GetElement(i)
        sym = doc.GetElement(p.GetTypeId())
        u, v = ref_lines(p) if isinstance(p, Panel) else [None, None]
        bb = p.get_BoundingBox(None)
        rows.append({"id": iid(p.Id), "type": name_of(sym), "family": name_of(family_of(sym)) if family_of(sym) is not None else None,
                     "category": cat_name(p), "class": p.GetType().Name, "u_line": u, "v_line": v, "pinned": p.Pinned,
                     "center_mm": pt_mm((bb.Min + bb.Max) * 0.5) if bb is not None else None})
else:
    for i in grid.GetMullionIds():
        m = doc.GetElement(i)
        c = m.LocationCurve if isinstance(m, Mullion) else None
        rows.append({"id": iid(m.Id), "type": name_of(doc.GetElement(m.GetTypeId())),
                     "from_mm": pt_mm(c.GetEndPoint(0)) if c is not None else None,
                     "to_mm": pt_mm(c.GetEndPoint(1)) if c is not None else None,
                     "locked": m.Lock if isinstance(m, Mullion) and m.Lockable else None})

# The counts come first and the page after: with part panels or mullions the paged list has the same key as the count
# ("panels", "mullions") and must win; every count stays readable under "counts".
result = dict(summary)
result["counts"] = {"u_lines": summary["u_lines"], "v_lines": summary["v_lines"], "panels": summary["panels"],
                    "mullions": summary["mullions"], "cells": summary["cells"]}
result.update(page(rows, order="id", name=part))
result["part"] = part
