# rift-tool: write
# Place spot elevations or spot coordinates on elements' faces in a plan, section, elevation or locked 3D view
# (Creation.Document.NewSpotElevation / NewSpotCoordinate). The face is the element's face nearest to each point (or
# its top or bottom face); spot slopes are refused first, as an API limit (kind api_limit): Revit's API has no call
# that creates one (M8, ADR-043).
# inputs: view, kind (elevation, coordinate, slope), element, at_mm (one point or a list), face=auto, leader=true,
# leader_mm=[5, 5], shoulder_mm=5, type
MAX_SPOTS = 200

kind = str(arg("kind", "elevation") or "elevation")
if kind == "slope":
    raise api_limit("Revit's API cannot create a spot slope (Creation.Document has NewSpotElevation and "
                    "NewSpotCoordinate only)", "place spot slopes in Revit; spot elevations and coordinates are available")
if kind not in ("elevation", "coordinate"):
    raise bad_argument("kind must be elevation, coordinate or slope, not '%s'" % kind, "kind")
v = require_document_view(arg("view", required=True))
if v.ViewType in (ViewType.DrawingSheet, ViewType.Schedule, ViewType.Legend, ViewType.DraftingView, ViewType.ProjectBrowser):
    raise ValueError("view '%s' is a %s: spots go in a plan, section, elevation or locked 3D view" % (v.Name, v.ViewType))
if isinstance(v, View3D) and (v.IsPerspective or not v.IsLocked):
    raise ValueError("3D view '%s' is not locked (or is a perspective): lock it (set_3d_view lock) or use a plan" % v.Name)
el = element(arg("element", required=True))
raw = arg("at_mm", required=True)
raw = list(raw)
points = [pt(p) for p in raw] if raw and isinstance(raw[0], (list, tuple)) else [pt(raw)]
if len(points) > MAX_SPOTS:
    raise ValueError("at most %d spots in one call (%d given)" % (MAX_SPOTS, len(points)))
face_mode = str(arg("face", "auto") or "auto")
if face_mode not in ("auto", "top", "bottom", "nearest"):
    raise ValueError("face must be auto, top, bottom or nearest, not '%s'" % face_mode)
if face_mode == "auto":
    face_mode = "top" if (kind == "elevation" and abs(v.ViewDirection.Z) > 0.9) else "nearest"
leader = bool(arg("leader", True))
lm = list(arg("leader_mm") or [5.0, 5.0])
if len(lm) != 2:
    raise ValueError("leader_mm is [dx, dy] on paper, mm")
shoulder = float(arg("shoulder_mm", 5.0) if arg("shoulder_mm") is not None else 5.0)
paper = float(v.Scale) / MM
style = DimensionStyleType.SpotElevation if kind == "elevation" else DimensionStyleType.SpotCoordinate
spot_type = None
if arg("type"):
    spot_type = find_one([t for t in collect(SpotDimensionType) if t.StyleType == style], arg("type"),
                         "spot %s type" % kind)


def faces_of(element_, view_):
    # (face, transform): a family instance is read through its symbol geometry, whose faces carry the references a spot
    # accepts; the faces of GetInstanceGeometry are copies Revit refuses ("Spot Dimension does not lie on its
    # reference", second M8 acceptance). transform (None for an element's own solids) takes the face to the model.
    o = Options()
    o.ComputeReferences = True
    o.View = view_
    out = []

    def walk(geo, t):
        for g in geo:
            if isinstance(g, Solid) and g.Faces.Size > 0:
                for f in g.Faces:
                    if f.Reference is not None:
                        out.append((f, t))
            elif isinstance(g, GeometryInstance):
                walk(g.GetSymbolGeometry(), g.Transform if t is None else t.Multiply(g.Transform))

    geo = element_.get_Geometry(o)
    if geo is not None:
        walk(geo, None)
    return out


faces = faces_of(el, v)
if not faces:
    raise ValueError("element %d (%s) has no face with a reference in view '%s'" % (iid(el.Id), cat_name(el), v.Name))


def pick(p):
    best = None
    for f, t in faces:
        if face_mode in ("top", "bottom"):
            if not isinstance(f, PlanarFace):
                continue
            nz = (f.FaceNormal if t is None else t.OfVector(f.FaceNormal)).Z
            if (face_mode == "top" and nz < 0.5) or (face_mode == "bottom" and nz > -0.5):
                continue
        r = f.Project(p if t is None else t.Inverse.OfPoint(p))
        if r is None:
            continue
        on = r.XYZPoint if t is None else t.OfPoint(r.XYZPoint)
        d = on.DistanceTo(p)
        if best is None or d < best[1]:
            best = (f, d, on)
    if best is None:
        raise ValueError("no %s face of element %d lies under %s" % (face_mode, iid(el.Id), pt_mm(p)))
    return best


plan = []
for p in points:
    f, dist, on = pick(p)
    bend = on.Add(v.RightDirection.Multiply(float(lm[0]) * paper)).Add(v.UpDirection.Multiply(float(lm[1]) * paper))
    end = bend.Add(v.RightDirection.Multiply(shoulder * paper))
    plan.append((f.Reference, on, bend, end, dist))

made = []
with tx("create_spot_dimension"):
    for ref, on, bend, end, dist in plan:
        try:
            if kind == "elevation":
                s = doc.Create.NewSpotElevation(v, ref, on, bend, end, on, leader)
            else:
                s = doc.Create.NewSpotCoordinate(v, ref, on, bend, end, on, leader)
        except Exception as e:
            raise ValueError("Revit refused the spot at %s: %s" % (pt_mm(on), e))
        if s is None:
            raise ValueError("Revit created no spot at %s in view '%s'" % (pt_mm(on), v.Name))
        if spot_type is not None:
            s.ChangeTypeId(spot_type.Id)
        made.append((s, on, dist))
    doc.Regenerate()
    rows = [{"id": iid(s.Id), "at_mm": pt_mm(on), "snapped_mm": round(dist * MM, 1), "value": s.ValueString}
            for s, on, dist in made[:MAX_SPOTS]]

result = {"view": v.Name, "kind": kind, "element": iid(el.Id), "face": face_mode, "spots": rows,
          "created": listed([iid(s.Id) for s, _, _ in made]),
          "type": name_of(spot_type) if spot_type is not None else None}
