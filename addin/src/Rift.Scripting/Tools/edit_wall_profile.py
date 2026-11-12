# rift-tool: write
# Edit the elevation profile of a straight wall (M8 modelling): replace its profile by a closed outline drawn along the
# wall (SketchEditScope), or reset it to a rectangle. inputs: wall, operation=set, profile_mm ([u, h]: u along the wall
# from its start, h above its base), openings_mm (inner loops, same coordinates)
# How it nests (to check in Revit, recette/modelling.md): the sketch edit scope starts while no transaction is open,
# inside the run's transaction group; the single transaction replaces the sketch lines; the scope is then committed,
# or cancelled in finally on any error. A dry run rolls back the run's group, scope included.
wall = element(arg("wall", required=True), "wall")
if not isinstance(wall, Wall):
    raise ValueError("element %d is a %s, not a wall" % (iid(wall.Id), cat_name(wall)))
operation = str(arg("operation", "set") or "set")
if operation not in ("set", "reset"):
    raise ValueError("operation must be set or reset, not '%s'" % operation)
has_sketch = iid(wall.SketchId) > 0
loops = []
if operation == "reset":
    if not has_sketch:
        raise ValueError("wall %d has no edited profile: nothing to reset" % iid(wall.Id))
else:
    if not wall.CanHaveProfileSketch():
        raise ValueError("wall %d cannot have an edited profile (curved, or a curtain or stacked wall member?)" % iid(wall.Id))
    curve = wall.Location.Curve
    if not isinstance(curve, Line):
        raise ValueError("wall %d is curved: its profile cannot be edited" % iid(wall.Id))
    lv = doc.GetElement(wall.LevelId)
    offset = wall.get_Parameter(BuiltInParameter.WALL_BASE_OFFSET)
    base_z = lv.ProjectElevation + (offset.AsDouble() if offset is not None else 0.0)
    a, d = curve.GetEndPoint(0), curve.Direction

    def on_wall(v, what):
        if len(v) != 2:
            raise ValueError("%s: a profile point is [u, h] mm (along the wall, above its base), not %r" % (what, v))
        p = a + d * (float(v[0]) / MM)
        return XYZ(p.X, p.Y, base_z + float(v[1]) / MM)

    outline = arg("profile_mm", required=True)
    if len(outline) < 3 or len(outline) > 500:
        raise ValueError("profile_mm needs between 3 and 500 points [u, h] mm")
    loops.append(list(curve_loop([on_wall(v, "profile_mm") for v in outline])))
    for i, o in enumerate(arg("openings_mm") or []):
        loops.append(list(curve_loop([on_wall(v, "opening %d" % (i + 1)) for v in o])))
    if len(loops) > 50:
        raise ValueError("at most 49 openings in a wall profile")


class _Warnings(IFailuresPreprocessor):
    """Warnings raised when the scope commits are removed and kept for the answer; errors go on to Revit's handling."""

    def __init__(self):
        self.removed = []

    def PreprocessFailures(self, accessor):
        for f in accessor.GetFailureMessages():
            if f.GetSeverity() == FailureSeverity.Warning:
                self.removed.append(f.GetDescriptionText())
                accessor.DeleteWarning(f)
        return FailureProcessingResult.Continue


pre = _Warnings()
scope = None
replaced = 0
made = []
if operation == "set":
    scope = SketchEditScope(doc, "rift: edit_wall_profile")
    if not has_sketch and not scope.IsElementWithoutSketch(wall.Id):
        raise ValueError("Revit's API cannot start a profile sketch for wall %d: use Edit Profile once in Revit, then call again"
                         % iid(wall.Id))
try:
    if scope is not None:
        if has_sketch:
            scope.Start(wall.SketchId)
        else:
            scope.StartWithNewSketch(wall.Id)
    with tx("edit_wall_profile"):
        if operation == "reset":
            wall.RemoveProfileSketch()
        else:
            sketch = doc.GetElement(wall.SketchId)
            if sketch is None:
                raise ValueError("the profile sketch of wall %d was not found inside the edit" % iid(wall.Id))
            old = List[ElementId]()
            for i in sketch.GetAllElements():
                if isinstance(doc.GetElement(i), CurveElement):
                    old.Add(i)
            replaced = old.Count
            if old.Count:
                doc.Delete(old)
            for loop in loops:
                for c in loop:
                    made.append(iid(doc.Create.NewModelCurve(c, sketch.SketchPlane).Id))
    if scope is not None:
        scope.Commit(pre)
finally:
    if scope is not None and scope.IsActive:
        scope.Cancel()

bb = wall.get_BoundingBox(None)
area = wall.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)
result = {"wall": iid(wall.Id), "operation": operation, "loops": len(loops), "sketch_lines_replaced": replaced,
          "sketch_lines": len(made), "has_profile": iid(wall.SketchId) > 0,
          "area_m2": round(area.AsDouble() * 0.09290304, 3) if area is not None else None,
          "min_mm": pt_mm(bb.Min) if bb is not None else None, "max_mm": pt_mm(bb.Max) if bb is not None else None,
          "warnings_removed": pre.removed[:20]}
