# rift-tool: write
# Place a loadable family instance at a point: on a level, in a wall or on a host face, or in a view for 2D families
# (rvt-mcp's create_point_based_element, create_lighting_fixture, create_air_terminal). inputs: type, family, at_mm,
# level, host, face=auto, view, rotation_deg, flip_hand, flip_facing, structural
from Autodesk.Revit.DB.Structure import StructuralType

sym = type_of(arg("type", required=True), family=arg("family"), cls=FamilySymbol, what="family type")
if not isinstance(sym, FamilySymbol):
    # an id may name any type: a system type (model text, wall...) has no family to place
    raise ValueError("type %d is a %s, not a loadable family type: it cannot be placed as an instance" % (iid(sym.Id), sym.GetType().Name))
fam = sym.Family
placement = str(fam.FamilyPlacementType)
at = list(arg("at_mm", required=True))
if len(at) == 2:
    at.append(0.0)
if len(at) != 3:
    raise ValueError("at_mm is [x, y] or [x, y, z] in mm, not %r" % (at,))
x, y, z = float(at[0]) / MM, float(at[1]) / MM, float(at[2]) / MM
level_ref = arg("level")
host_ref = arg("host")
face_mode = str(arg("face", "auto") or "auto")
if face_mode not in ("auto", "top", "bottom", "nearest"):
    raise ValueError("face must be auto, top, bottom or nearest, not '%s'" % face_mode)
view_ref = arg("view")
rotation = float(arg("rotation_deg", 0.0) or 0.0)
flip_hand = bool(arg("flip_hand", False))
flip_facing = bool(arg("flip_facing", False))
structural = bool(arg("structural", False))
warnings = []

cid = iid(sym.Category.Id) if sym.Category is not None else None
doors_windows = cid in (category_id(BuiltInCategory.OST_Doors), category_id(BuiltInCategory.OST_Windows))
if cid == category_id(BuiltInCategory.OST_StructuralColumns) or (structural and cid == category_id(BuiltInCategory.OST_Columns)):
    st = StructuralType.Column
elif cid == category_id(BuiltInCategory.OST_StructuralFoundation):
    st = StructuralType.Footing
else:
    st = StructuralType.NonStructural

if placement in ("CurveBased", "CurveBasedDetail", "CurveDrivenStructural", "Adaptive"):
    raise ValueError("family '%s' is placed along a line or by adaptive points (%s), not at one point"
                     % (name_of(fam), placement))

host = element(host_ref, "host") if host_ref is not None and host_ref != "" else None
lv = None
v = None
face_ref = None
ref_dir = None
snapped = None
point = None

if placement == "ViewBased":
    v = require_document_view(view_ref)
    if isinstance(v, (View3D, ViewSchedule)):
        raise ValueError("view '%s' cannot hold a 2D family: use a plan, section, elevation, drafting view, legend or sheet"
                         % v.Name)
    point = XYZ(x, y, 0.0)
    mode = "view"
elif placement == "OneLevelBasedHosted":
    if host is None:
        raise ValueError("family '%s' is hosted: pass host (a wall, floor, ceiling or roof id)" % name_of(fam))
    if isinstance(host, Wall):
        loc = host.Location
        if not isinstance(loc, LocationCurve):
            raise ValueError("wall %d has no location line" % iid(host.Id))
        lv = level(level_ref) if level_ref else doc.GetElement(host.LevelId)
        ir = loc.Curve.Project(XYZ(x, y, loc.Curve.GetEndPoint(0).Z))
        if ir is None:
            raise ValueError("at_mm does not project onto wall %d" % iid(host.Id))
        on = ir.XYZPoint
        snapped = round(XYZ(on.X - x, on.Y - y, 0).GetLength() * MM, 1)
        if doors_windows:
            # A door or window is placed at the elevation of its host's level, else Revit cannot cut it out of the wall.
            zz = lv.ProjectElevation
            if abs(z) > 1e-6:
                warnings.append("z ignored for a door or window: the sill or head height comes from its parameters")
        else:
            zz = lv.ProjectElevation + z if level_ref else (z if abs(z) > 1e-6 else lv.ProjectElevation)
        point = XYZ(on.X, on.Y, zz)
        if abs(rotation) > 1e-9:
            raise ValueError("an instance hosted by a wall follows the wall: use flip_hand or flip_facing, not rotation_deg")
        mode = "wall"
    else:
        bb = host.get_BoundingBox(None)
        if bb is None:
            raise ValueError("host %d has no geometry" % iid(host.Id))
        # to check in Revit: a ceiling- or floor-hosted family placed by (point, symbol, host, structural type)
        zz = bb.Min.Z if isinstance(host, Ceiling) else bb.Max.Z
        point = XYZ(x, y, zz)
        mode = "host"
elif placement == "WorkPlaneBased" and host is not None:
    if not isinstance(host, HostObject):
        raise ValueError("host %d is not a wall, floor, ceiling or roof: a face-based family needs one" % iid(host.Id))
    mode_face = face_mode
    if mode_face == "auto":
        mode_face = "bottom" if isinstance(host, Ceiling) else ("nearest" if isinstance(host, Wall) else "top")
    refs = []
    # Revit gives a wall no top or bottom faces (GetTopFaces throws): a wall is hosted on its sides
    if isinstance(host, Wall) and mode_face != "nearest":
        raise ValueError("a wall has no %s face to host on: use face 'nearest' (or 'auto'), it takes the wall's side nearest to at_mm" % mode_face)
    if mode_face in ("top", "nearest") and not isinstance(host, Wall):
        refs.extend(list(HostObjectUtils.GetTopFaces(host)))
    if mode_face in ("bottom", "nearest") and not isinstance(host, Wall):
        refs.extend(list(HostObjectUtils.GetBottomFaces(host)))
    if mode_face == "nearest" and isinstance(host, Wall):
        refs.extend(list(HostObjectUtils.GetSideFaces(host, ShellLayerType.Exterior)))
        refs.extend(list(HostObjectUtils.GetSideFaces(host, ShellLayerType.Interior)))
    lv = level(level_ref) if level_ref else (doc.GetElement(host.LevelId) if iid(host.LevelId) > 0 else level(None, z * MM))
    probe = XYZ(x, y, lv.ProjectElevation + z if level_ref else z)
    best = None
    for r in refs:
        f = host.GetGeometryObjectFromReference(r)
        if not isinstance(f, Face):
            continue
        ir = f.Project(probe)
        if ir is not None and (best is None or ir.Distance < best[2].Distance):
            best = (r, f, ir)
    if best is None:
        raise ValueError("at_mm is not over a %s face of host %d" % (mode_face, iid(host.Id)))
    face_ref, f, ir = best
    point = ir.XYZPoint
    normal = f.ComputeNormal(ir.UVPoint)
    ref_dir = XYZ.BasisX if abs(normal.Z) > 0.999 else XYZ.BasisZ.CrossProduct(normal).Normalize()
    snapped = round(probe.DistanceTo(point) * MM, 1)
    mode = "face"
else:
    if host is not None:
        raise ValueError("family '%s' is not hosted (%s): omit host" % (name_of(fam), placement))
    # to check in Revit: a work-plane-based family without host placed by (point, symbol, level) lands on the level
    lv =level(level_ref) if level_ref else level(None, z * MM)
    point = XYZ(x, y, lv.ProjectElevation + z if level_ref else z)
    mode = "level"

with tx("place_family_instance"):
    activate(sym)
    if mode == "view":
        inst = doc.Create.NewFamilyInstance(point, sym, v)
    elif mode == "wall":
        inst = doc.Create.NewFamilyInstance(point, sym, host, lv, st)
    elif mode == "host":
        inst = doc.Create.NewFamilyInstance(point, sym, host, st)
    elif mode == "face":
        inst = doc.Create.NewFamilyInstance(face_ref, point, ref_dir, sym)
    else:
        inst = doc.Create.NewFamilyInstance(point, sym, lv, st)
    doc.Regenerate()
    if abs(rotation) > 1e-9:
        here = inst.Location.Point if isinstance(inst.Location, LocationPoint) else point
        ElementTransformUtils.RotateElement(doc, inst.Id, Line.CreateUnbound(here, XYZ.BasisZ), math.radians(rotation))
    if flip_hand:
        if inst.CanFlipHand:
            inst.flipHand()
        else:
            warnings.append("this instance cannot flip hand")
    if flip_facing:
        if inst.CanFlipFacing:
            inst.flipFacing()
        else:
            warnings.append("this instance cannot flip facing")
    doc.Regenerate()

where = inst.Location
host_now = inst.Host
lv_now = doc.GetElement(inst.LevelId) if iid(inst.LevelId) > 0 else lv
result = {"id": iid(inst.Id), "type": name_of(sym), "type_id": iid(sym.Id), "family": name_of(fam),
          "category": cat_name(inst), "placement": placement, "placed_by": mode,
          "level": name_of(lv_now) if lv_now is not None else None,
          "host": iid(host_now.Id) if host_now is not None else None, "view": v.Name if v is not None else None,
          "location_mm": pt_mm(where.Point) if isinstance(where, LocationPoint) else pt_mm(point),
          "rotation_deg": round(math.degrees(where.Rotation), 3) if isinstance(where, LocationPoint) else None,
          "hand_flipped": inst.HandFlipped, "facing_flipped": inst.FacingFlipped, "snapped_mm": snapped,
          "structural_type": str(st), "warnings": warnings}
