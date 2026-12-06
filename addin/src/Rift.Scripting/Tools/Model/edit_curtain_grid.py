# rift-tool: write
# Edit the grid of a curtain wall (M8 modelling): add horizontal or vertical grid lines at positions, add mullions on
# grid lines, remove or restore grid line segments, change panel types (a curtain panel, or a door or window panel
# family). A whole grid line or mullion is removed with delete_elements (ids from get_curtain_grid). inputs: wall,
# operation, direction, positions_mm, grid_lines, near_mm, mullion_type, panels, panel_type
OPERATIONS = ("add_grid_lines", "add_mullions", "remove_segments", "add_segments", "set_panel_types")
wall = element(arg("wall", required=True), "wall")
if not isinstance(wall, Wall) or wall.CurtainGrid is None:
    raise ValueError("element %d is not a curtain wall (no curtain grid)" % iid(wall.Id))
grid = wall.CurtainGrid
operation = str(arg("operation", required=True))
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s, not '%s'" % (", ".join(OPERATIONS), operation))
curve = wall.Location.Curve
bb = wall.get_BoundingBox(None)
lv = doc.GetElement(wall.LevelId)
offset = wall.get_Parameter(BuiltInParameter.WALL_BASE_OFFSET)
base_z = lv.ProjectElevation + (offset.AsDouble() if offset is not None else 0.0)
mid_z = (bb.Min.Z + bb.Max.Z) / 2.0


def grid_line_ids():
    return set(iid(i) for i in grid.GetUGridLineIds()) | set(iid(i) for i in grid.GetVGridLineIds())


def nearest(curves, p):
    best, best_d = None, None
    for c in curves:
        d = c.Distance(p)
        if best_d is None or d < best_d:
            best, best_d = c, d
    return best


positions = []
direction = None
targets = []
near = None
mtype = None
panels = []
sym = None
if operation == "add_grid_lines":
    direction = str(arg("direction", required=True))
    if direction not in ("horizontal", "vertical"):
        raise ValueError("direction must be horizontal or vertical, not '%s'" % direction)
    values = [float(v) for v in arg("positions_mm", required=True)]
    if len(values) > 200:
        raise ValueError("%d positions: at most 200 grid lines per call" % len(values))
    limit_mm = (bb.Max.Z - base_z) * MM if direction == "horizontal" else curve.Length * MM
    for v in values:
        if v <= 0 or v >= limit_mm:
            raise ValueError("position %s mm is outside the wall (0 to %s mm %s)"
                             % (v, round(limit_mm, 1), "above its base" if direction == "horizontal" else "along it"))
        if direction == "horizontal":
            m = curve.Evaluate(0.5, True)
            positions.append((v, XYZ(m.X, m.Y, base_z + v / MM)))
        else:
            m = curve.Evaluate(v / MM / curve.Length, True)
            positions.append((v, XYZ(m.X, m.Y, mid_z)))
elif operation == "set_panel_types":
    own = set(iid(i) for i in grid.GetPanelIds())
    raw = arg("panels", required=True)
    if len(raw) > 2000:
        raise ValueError("%d panels: at most 2000 per call" % len(raw))
    for ref in raw:
        p = element(ref, "panel")
        if iid(p.Id) not in own:
            raise ValueError("element %d is not a panel of this curtain wall's grid" % iid(p.Id))
        panels.append(p)
    p_ref = arg("panel_type", required=True)
    try:
        sym = type_of(p_ref, cls=FamilySymbol, what="panel type")
    except ValueError as e:
        # "Family:Type" (the form Revit shows) names the type within its family.
        if is_id(p_ref) or ":" not in str(p_ref):
            raise e
        fam_name, type_name = [s.strip() for s in str(p_ref).split(":", 1)]
        sym = type_of(type_name, family=fam_name, cls=FamilySymbol, what="panel type")
    allowed = [category_id(BuiltInCategory.OST_CurtainWallPanels), category_id(BuiltInCategory.OST_Doors),
               category_id(BuiltInCategory.OST_Windows)]
    if sym.Category is None or iid(sym.Category.Id) not in allowed:
        raise ValueError("type '%s' is a %s: a curtain panel takes a curtain panel, door or window family type"
                         % (name_of(sym), cat_name(sym)))
else:
    own = grid_line_ids()
    raw = arg("grid_lines")
    if not raw:
        if operation != "add_mullions":
            raise ValueError("%s needs grid_lines (ids from get_curtain_grid)" % operation)
        raw = sorted(own)
    for ref in raw:
        gl = element(ref, "grid line")
        if iid(gl.Id) not in own:
            raise ValueError("element %d is not a grid line of this curtain wall" % iid(gl.Id))
        targets.append(gl)
    if operation == "add_mullions":
        m_ref = arg("mullion_type")
        if m_ref:
            mtype = type_of(m_ref, cls=MullionType, what="mullion type")
        else:
            found = list(collect(MullionType))
            if not found:
                raise ValueError("the document has no mullion type: load one first")
            mtype = found[0]
    elif operation == "remove_segments":
        near = pt(arg("near_mm", required=True))
        # Revit deletes the mullions that run along a removed segment and reports it as an error ("The Mullions between
        # the Panels being joined will be deleted."), which rolls the whole change back: refuse first, naming them.
        carried = []
        for gl in targets:
            seg = nearest(list(gl.ExistingSegmentCurves), near)
            if seg is None:
                continue
            for mid in grid.GetMullionIds():
                m = doc.GetElement(mid)
                mc = safe(lambda: m.LocationCurve) if isinstance(m, Mullion) else None
                if mc is not None and seg.Distance(mc.Evaluate(0.5, True)) * MM < 1.0:
                    carried.append(iid(m.Id))
        if carried:
            raise ValueError("the segments to remove carry mullions %s: Revit would delete them with the segment. Remove "
                             "those mullions first (delete_elements), then call again" % sorted(set(carried))[:50])
    elif arg("near_mm") is not None:
        near = pt(arg("near_mm"))

warnings = []
made = []
changed = []
with tx("edit_curtain_grid"):
    if operation == "add_grid_lines":
        # Which family (U or V) runs horizontally on this wall, read from an existing line; U when there is none.
        u_for_horizontal = True
        hints = [(True, i) for i in grid.GetUGridLineIds()] + [(False, i) for i in grid.GetVGridLineIds()]
        if hints:
            family, i = hints[0]
            fc = doc.GetElement(i).FullCurve
            horizontal = abs(fc.GetEndPoint(0).Z - fc.GetEndPoint(1).Z) < 1e-6
            u_for_horizontal = family if horizontal else not family
        want_u = u_for_horizontal if direction == "horizontal" else not u_for_horizontal
        for v, p in positions:
            gl = grid.AddGridLine(want_u, p, False)
            fc = gl.FullCurve
            horizontal = abs(fc.GetEndPoint(0).Z - fc.GetEndPoint(1).Z) < 1e-6
            if horizontal != (direction == "horizontal"):
                # A grid without lines gives no hint of which family is horizontal: the other one is.
                doc.Delete(gl.Id)
                want_u = not want_u
                gl = grid.AddGridLine(want_u, p, False)
            made.append(gl)
    elif operation == "add_mullions":
        for gl in targets:
            segments = list(gl.ExistingSegmentCurves)
            if not segments:
                warnings.append("grid line %d has no segment" % iid(gl.Id))
                continue
            for m in gl.AddMullions(segments[0], mtype, False):
                made.append(m)
    elif operation == "remove_segments":
        for gl in targets:
            seg = nearest(list(gl.ExistingSegmentCurves), near)
            if seg is None:
                warnings.append("grid line %d has no segment left" % iid(gl.Id))
                continue
            gl.RemoveSegment(seg)
            changed.append(gl)
    elif operation == "add_segments":
        for gl in targets:
            if near is None:
                gl.AddAllSegments()
            else:
                seg = nearest(list(gl.SkippedSegmentCurves), near)
                if seg is None:
                    warnings.append("grid line %d has no removed segment" % iid(gl.Id))
                    continue
                gl.AddSegment(seg)
            changed.append(gl)
    else:
        activate(sym)
        for p in panels:
            if p.Pinned:
                p.Pinned = False
                warnings.append("panel %d was pinned by the grid: unpinned to change its type" % iid(p.Id))
            try:
                changed.append(grid.ChangePanelType(p, sym))
            except Exception as e:
                raise ValueError("Revit refused type '%s' for panel %d (%s): a panel takes a curtain panel type, or a "
                                 "door or window family made for curtain walls (built on a curtain wall panel template), "
                                 "not an ordinary hosted door or window" % (name_of(sym), iid(p.Id), e))
    doc.Regenerate()

result = {"wall": iid(wall.Id), "operation": operation, "created": listed(ids_of(made)),
          "changed": listed(ids_of(changed)), "warnings": warnings[:50],
          "u_lines": grid.NumULines, "v_lines": grid.NumVLines, "panels": grid.NumPanels}
if operation == "add_grid_lines":
    result["direction"] = direction
    result["positions_mm"] = [v for v, p in positions]
if operation == "add_mullions":
    result["mullion_type"] = name_of(mtype)
if operation == "set_panel_types":
    result["panel_type"] = name_of(sym)
    result["family"] = name_of(sym.Family)
