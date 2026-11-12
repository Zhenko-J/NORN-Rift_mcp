# rift-tool: write
# Cut an opening (M8 modelling): a shaft between two levels, an opening by boundary in a floor, roof or ceiling, a
# rectangular opening in a straight wall, or an opening in a beam or column. inputs: kind, boundary_mm, host,
# base_level, top_level, perpendicular, along_mm, width_mm, bottom_mm, height_mm, face
from Autodesk.Revit.Creation import eRefFace

KINDS = ("shaft", "host", "wall", "structural")
kind = str(arg("kind", required=True))
if kind not in KINDS:
    raise ValueError("kind must be one of %s, not '%s'" % (", ".join(KINDS), kind))
host_ref = arg("host")
host = element(host_ref, "host") if host_ref is not None and host_ref != "" else None


def profile_at(z):
    raw = arg("boundary_mm", required=True)
    if len(raw) < 3 or len(raw) > 500:
        raise ValueError("boundary_mm needs between 3 and 500 points [x, y] mm")
    points = [XYZ(p.X, p.Y, z) for p in pts(raw)]
    if len(points) > 3 and points[0].DistanceTo(points[-1]) < 1e-6:
        points = points[:-1]
    arr = CurveArray()
    for c in lines(points, True):
        arr.Append(c)
    return arr


base = top = None
profile = None
corners = None
face = None
perpendicular = False
if kind == "shaft":
    if host is not None:
        raise ValueError("a shaft has no host: omit host")
    base = level(arg("base_level", required=True))
    top = level(arg("top_level", required=True))
    if top.ProjectElevation <= base.ProjectElevation:
        raise ValueError("top_level '%s' must be above base_level '%s'" % (name_of(top), name_of(base)))
    profile = profile_at(base.ProjectElevation)
elif kind == "host":
    if not isinstance(host, (Floor, RoofBase, Ceiling)):
        raise ValueError("kind host cuts a floor, roof or ceiling: host %s is a %s"
                         % (host_ref, cat_name(host) if host is not None else "missing element"))
    bb = host.get_BoundingBox(None)
    profile = profile_at(bb.Min.Z if isinstance(host, Ceiling) else bb.Max.Z)
    perpendicular = bool(arg("perpendicular", False))
elif kind == "wall":
    if not isinstance(host, Wall) or host.WallType.Kind != WallKind.Basic:
        raise ValueError("kind wall cuts a basic wall: host %s is not one (a curtain wall takes a panel instead)" % host_ref)
    curve = host.Location.Curve
    if not isinstance(curve, Line):
        raise ValueError("wall %d is curved: a rectangular wall opening needs a straight wall" % iid(host.Id))
    along = float(arg("along_mm", required=True)) / MM
    width = float(arg("width_mm", required=True)) / MM
    bottom = float(arg("bottom_mm", 0.0) or 0.0) / MM
    height = float(arg("height_mm", required=True)) / MM
    if along < 0 or width <= 0 or height <= 0 or along + width > curve.Length + 1e-6:
        raise ValueError("the opening (along_mm %s, width_mm %s) must lie on the wall's %s mm length, width and height positive"
                         % (round(along * MM, 1), round(width * MM, 1), round(curve.Length * MM, 1)))
    lv = doc.GetElement(host.LevelId)
    offset = host.get_Parameter(BuiltInParameter.WALL_BASE_OFFSET)
    zb = lv.ProjectElevation + (offset.AsDouble() if offset is not None else 0.0) + bottom
    a, d = curve.GetEndPoint(0), curve.Direction
    p0 = a + d * along
    p1 = a + d * (along + width)
    corners = (XYZ(p0.X, p0.Y, zb), XYZ(p1.X, p1.Y, zb + height))
else:
    if not isinstance(host, FamilyInstance) or host.Category is None or iid(host.Category.Id) not in (
            category_id(BuiltInCategory.OST_StructuralFraming), category_id(BuiltInCategory.OST_StructuralColumns)):
        raise ValueError("kind structural cuts a beam or a structural column: host %s is not one" % host_ref)
    raw = arg("boundary_mm", required=True)
    if len(raw) < 3 or len(raw) > 500:
        raise ValueError("boundary_mm needs between 3 and 500 points [x, y, z] mm in the plane of the face")
    arr = CurveArray()
    for c in lines(pts(raw), True):
        arr.Append(c)
    profile = arr
    face_name = str(arg("face", "z") or "z")
    faces = {"x": eRefFace.CenterX, "y": eRefFace.CenterY, "z": eRefFace.CenterZ}
    if face_name not in faces:
        raise ValueError("face must be x, y or z, not '%s'" % face_name)
    face = faces[face_name]

with tx("create_opening"):
    if kind == "shaft":
        o = doc.Create.NewOpening(base, top, profile)
    elif kind == "host":
        o = doc.Create.NewOpening(host, profile, perpendicular)
    elif kind == "wall":
        o = doc.Create.NewOpening(host, corners[0], corners[1])
    else:
        o = doc.Create.NewOpening(host, profile, face)
    doc.Regenerate()

bb = o.get_BoundingBox(None)
result = {"id": iid(o.Id), "kind": kind, "category": cat_name(o), "host": iid(host.Id) if host is not None else None,
          "base_level": name_of(base) if base is not None else None, "top_level": name_of(top) if top is not None else None,
          "perpendicular": perpendicular if kind == "host" else None,
          "min_mm": pt_mm(bb.Min) if bb is not None else None, "max_mm": pt_mm(bb.Max) if bb is not None else None}
