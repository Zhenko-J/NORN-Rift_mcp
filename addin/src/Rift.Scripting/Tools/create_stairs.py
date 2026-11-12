# rift-tool: write
# Create stairs between two levels by component (StairsEditScope, M8 modelling, takes over rvt-mcp's revit_stairs prompt):
# one straight run, an L or a U with a landing, or runs and landings sketched from boundary, riser and path lines; the
# railings with them on request. inputs: kind, base_level, top_level, type, start_mm, direction_deg, width_mm,
# riser_count, riser_height_mm, tread_depth_mm, first_run_risers, turn, landing_depth_mm, gap_mm, runs, landings,
# railings, railing_type, railing_position
# How it nests (to check in Revit, recette/modelling.md): StairsEditScope is an edit scope, started while no transaction
# is open, inside the run's transaction group; the tool's single transaction runs inside the scope, then the scope is
# committed. A dry run rolls back the run's group, scope included. On any error the scope is cancelled (finally).
from Autodesk.Revit.DB.Architecture import Stairs, StairsType, StairsRun, StairsLanding, StairsRunJustification
from Autodesk.Revit.DB.Architecture import Railing, RailingType, RailingPlacementPosition

KINDS = ("straight", "l_shape", "u_shape", "sketched")
kind = str(arg("kind", "straight") or "straight")
if kind not in KINDS:
    raise ValueError("kind must be one of %s, not '%s'" % (", ".join(KINDS), kind))
base = level(arg("base_level", required=True))
top = level(arg("top_level", required=True))
if top.ProjectElevation <= base.ProjectElevation:
    raise ValueError("top_level '%s' must be above base_level '%s'" % (name_of(top), name_of(base)))
height_mm = (top.ProjectElevation - base.ProjectElevation) * MM
type_ref = arg("type")
stairs_type = type_of(type_ref, cls=StairsType, what="stairs type") if type_ref else None

riser_count = arg("riser_count")
riser_height = arg("riser_height_mm")
if riser_count is not None and riser_height is not None:
    raise ValueError("pass riser_count or riser_height_mm, not both")
if riser_count is not None:
    riser_count = int(riser_count)
    if riser_count < 2 or riser_count > 300:
        raise ValueError("riser_count must be between 2 and 300, not %d" % riser_count)
elif riser_height is not None:
    riser_height = float(riser_height)
    if riser_height <= 0:
        raise ValueError("riser_height_mm must be more than 0")
    riser_count = int(math.ceil(height_mm / riser_height - 1e-6))
    if riser_count < 2 or riser_count > 300:
        raise ValueError("riser_height_mm %s gives %d risers for %s mm: between 2 and 300" % (riser_height, riser_count, round(height_mm, 1)))
tread_mm = arg("tread_depth_mm")
if tread_mm is not None:
    tread_mm = float(tread_mm)
    if tread_mm <= 0:
        raise ValueError("tread_depth_mm must be more than 0")
width_mm = float(arg("width_mm", 1000.0) or 1000.0)
if width_mm <= 0:
    raise ValueError("width_mm must be more than 0")
first_risers = arg("first_run_risers")
turn = str(arg("turn", "left") or "left")
if turn not in ("left", "right"):
    raise ValueError("turn must be left or right, not '%s'" % turn)
landing_mm = arg("landing_depth_mm")
landing_mm = float(landing_mm) if landing_mm is not None else width_mm
gap_mm = float(arg("gap_mm", 0.0) or 0.0)
if landing_mm <= 0 or gap_mm < 0:
    raise ValueError("landing_depth_mm must be more than 0 and gap_mm 0 or more")

start = None
direction = None
if kind != "sketched":
    s = list(arg("start_mm", required=True))
    start = XYZ(float(s[0]) / MM, float(s[1]) / MM, 0.0)
    angle = math.radians(float(arg("direction_deg", 0.0) or 0.0))
    direction = XYZ(math.cos(angle), math.sin(angle), 0.0)


def flat(points_mm, what):
    if not points_mm or len(points_mm) < 2:
        raise ValueError("%s needs at least two points [x, y] mm" % what)
    return [XYZ(p.X, p.Y, 0.0) for p in pts(points_mm)]


sketch_runs = []
sketch_landings = []
if kind == "sketched":
    raw_runs = arg("runs") or []
    if not raw_runs:
        raise ValueError("kind sketched needs runs: [{left_mm, right_mm, risers_mm, path_mm, base_offset_mm}]")
    if len(raw_runs) > 20 or len(arg("landings") or []) > 20:
        raise ValueError("at most 20 runs and 20 landings per call")
    for i, r in enumerate(raw_runs):
        what = "run %d" % (i + 1)
        risers = r.get("risers_mm") or []
        if len(risers) < 2 or len(risers) > 300:
            raise ValueError("%s: risers_mm needs between 2 and 300 riser lines [[x, y], [x, y]]" % what)
        boundary = lines(flat(r.get("left_mm"), what + " left_mm")) + lines(flat(r.get("right_mm"), what + " right_mm"))
        riser_curves = [lines(flat(seg, what + " riser"))[0] for seg in risers]
        path = lines(flat(r.get("path_mm"), what + " path_mm"))
        sketch_runs.append((float(r.get("base_offset_mm", 0.0) or 0.0) / MM, boundary, riser_curves, path))
    for i, l in enumerate(arg("landings") or []):
        loop = curve_loop([XYZ(p.X, p.Y, 0.0) for p in pts(l.get("boundary_mm"))])
        if l.get("base_offset_mm") is None:
            raise ValueError("landing %d: base_offset_mm (height above the stairs base) is required" % (i + 1))
        sketch_landings.append((float(l["base_offset_mm"]) / MM, loop))

with_railings = bool(arg("railings", False))
railing_type = None
position = None
if with_railings:
    rt_ref = arg("railing_type")
    if rt_ref:
        railing_type = type_of(rt_ref, cls=RailingType, what="railing type")
    else:
        for group in ("RailingsTypeForStairs", "StairsRailingType"):
            tid = doc.GetDefaultElementTypeId(getattr(ElementTypeGroup, group))
            if tid is not None and iid(tid) > 0:
                railing_type = doc.GetElement(tid)
                break
        if railing_type is None:
            found = list(collect(RailingType))
            if not found:
                raise ValueError("the document has no railing type: load one or pass railings false")
            railing_type = found[0]
    pos_name = str(arg("railing_position", "treads") or "treads")
    if pos_name not in ("treads", "stringer"):
        raise ValueError("railing_position must be treads or stringer, not '%s'" % pos_name)
    position = RailingPlacementPosition.Treads if pos_name == "treads" else RailingPlacementPosition.Stringer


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


def straight(stairs_id, a, b, z, width):
    run = StairsRun.CreateStraightRun(doc, stairs_id, Line.CreateBound(XYZ(a.X, a.Y, z), XYZ(b.X, b.Y, z)),
                                      StairsRunJustification.Center)
    run.ActualRunWidth = width
    doc.Regenerate()
    return run


def landing_between(stairs_id, run1, run2, corners, z):
    if StairsLanding.CanCreateAutomaticLanding(doc, run1.Id, run2.Id):
        return list(StairsLanding.CreateAutomaticLanding(doc, run1.Id, run2.Id)), "automatic"
    loop = curve_loop([XYZ(c.X, c.Y, 0.0) for c in corners])
    return [StairsLanding.CreateSketchedLanding(doc, stairs_id, loop, z).Id], "sketched"


warnings = []
pre = _Warnings()
runs = []
landings = []
landing_kind = None
railing_ids = []
scope = StairsEditScope(doc, "rift: create_stairs")
try:
    stairs_id = scope.Start(base.Id, top.Id)
    with tx("create_stairs"):
        stairs = doc.GetElement(stairs_id)
        if stairs_type is not None:
            stairs.ChangeTypeId(stairs_type.Id)
        if riser_count is not None:
            stairs.DesiredRisersNumber = riser_count
        if tread_mm is not None:
            stairs.ActualTreadDepth = tread_mm / MM
        doc.Regenerate()
        n = stairs.DesiredRisersNumber
        t = stairs.ActualTreadDepth
        w = width_mm / MM
        if kind == "straight":
            end = start + direction * ((n - 1) * t)
            runs.append(straight(stairs_id, start, end, 0.0, w))
        elif kind in ("l_shape", "u_shape"):
            n1 = int(first_risers) if first_risers is not None else int(math.ceil(n / 2.0))
            n2 = n - n1
            if n1 < 2 or n2 < 2:
                raise ValueError("%d risers split as %d + %d: each run needs at least 2 (first_run_risers)" % (n, n1, n2))
            side = XYZ(-direction.Y, direction.X, 0.0) if turn == "left" else XYZ(direction.Y, -direction.X, 0.0)
            depth = landing_mm / MM
            e1 = start + direction * ((n1 - 1) * t)
            run1 = straight(stairs_id, start, e1, 0.0, w)
            z1 = run1.TopElevation
            if kind == "l_shape":
                s2 = e1 + direction * (depth / 2.0) + side * (w / 2.0)
                run2 = straight(stairs_id, s2, s2 + side * ((n2 - 1) * t), z1, w)
                corners = [e1 - side * (w / 2.0), e1 + direction * depth - side * (w / 2.0),
                           e1 + direction * depth + side * (w / 2.0), e1 + side * (w / 2.0)]
            else:
                across = w + gap_mm / MM
                s2 = e1 + side * across
                run2 = straight(stairs_id, s2, s2 - direction * ((n2 - 1) * t), z1, w)
                corners = [e1 - side * (w / 2.0), e1 + direction * depth - side * (w / 2.0),
                           e1 + direction * depth + side * (across + w / 2.0), e1 + side * (across + w / 2.0)]
            runs.extend([run1, run2])
            landings, landing_kind = landing_between(stairs_id, run1, run2, corners, z1)
        else:
            for z, boundary, risers, path in sketch_runs:
                bl, rl, pl = List[Curve](), List[Curve](), List[Curve]()
                for c in boundary:
                    bl.Add(c)
                for c in risers:
                    rl.Add(c)
                for c in path:
                    pl.Add(c)
                runs.append(StairsRun.CreateSketchedRun(doc, stairs_id, z, bl, rl, pl))
            for z, loop in sketch_landings:
                landings.append(StairsLanding.CreateSketchedLanding(doc, stairs_id, loop, z).Id)
            landing_kind = "sketched" if sketch_landings else None
        doc.Regenerate()
        if with_railings:
            # to check in Revit: railings created on the stairs while the edit scope is open
            try:
                railing_ids = [iid(i) for i in Railing.Create(doc, stairs_id, railing_type.Id, position)]
            except Exception as e:
                warnings.append("railings not created inside the stairs edit (%s): call create_railing with host %d"
                                % (getattr(e, "Message", str(e)), iid(stairs_id)))
    scope.Commit(pre)
finally:
    if scope.IsActive:
        scope.Cancel()

stairs = doc.GetElement(stairs_id)
run_ids = [iid(i) for i in stairs.GetStairsRuns()]
associated = [iid(i) for i in stairs.GetAssociatedRailings()]
if riser_count is not None and stairs.ActualRisersNumber != riser_count:
    warnings.append("Revit made %d risers, %d were asked" % (stairs.ActualRisersNumber, riser_count))
result = {"id": iid(stairs_id), "kind": kind, "type": name_of(doc.GetElement(stairs.GetTypeId())),
          "base_level": name_of(base), "top_level": name_of(top), "height_mm": round(stairs.Height * MM, 1),
          "risers": stairs.ActualRisersNumber, "treads": stairs.ActualTreadsNumber,
          "riser_height_mm": round(stairs.ActualRiserHeight * MM, 1),
          "tread_depth_mm": round(stairs.ActualTreadDepth * MM, 1), "width_mm": round(width_mm, 1),
          "runs": listed(run_ids), "landings": listed([iid(i) for i in stairs.GetStairsLandings()]),
          "landing": landing_kind, "railings": listed(sorted(set(railing_ids) | set(associated))),
          "warnings_removed": pre.removed[:20], "warnings": warnings}
