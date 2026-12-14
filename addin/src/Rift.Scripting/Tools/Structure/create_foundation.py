# rift-tool: write
# Create an isolated footing (at a point or under a column), a wall foundation under a wall, or a foundation slab
# from a closed polygon (rvt-mcp's create_foundation_isolated and create_foundation_wall). inputs: kind
# (isolated|wall|slab), type, at_mm, under_column, wall, boundary_mm, level, rotation_deg=0
from Autodesk.Revit.DB.Structure import StructuralType

kind = str(arg("kind", required=True))
if kind not in ("isolated", "wall", "slab"):
    raise ValueError("kind must be isolated, wall or slab, not '%s'" % kind)
type_ref = arg("type")
at = arg("at_mm")
under = arg("under_column")
wall_ref = arg("wall")
boundary = arg("boundary_mm")
level_ref = arg("level")
rotation = float(arg("rotation_deg", 0.0) or 0.0)
FOUNDATION = iid(ElementId(BuiltInCategory.OST_StructuralFoundation))


def lowest_level():
    ordered = levels_by_elevation()
    if not ordered:
        raise ValueError("the document has no level")
    return ordered[0]


def read_len(el, bip):
    try:
        p = el.get_Parameter(bip)
        return round(p.AsDouble() * MM, 1) if p is not None else None
    except Exception:
        return None


extra = {}
if kind == "isolated":
    if (at is None) == (under is None):
        raise ValueError("an isolated footing takes at_mm or under_column (one of them)")
    if wall_ref is not None or boundary:
        raise ValueError("wall and boundary_mm do not apply to an isolated footing")
    if type_ref:
        sym = type_of(type_ref, cat=BuiltInCategory.OST_StructuralFoundation, cls=FamilySymbol, what="footing type")
    else:
        syms = sorted([s for s in collect(FamilySymbol) if s.Category is not None and iid(s.Category.Id) == FOUNDATION],
                      key=lambda s: (str(s.FamilyName), str(name_of(s))))
        if not syms:
            raise ValueError("no isolated footing family is loaded: load one (load_family) or pass type")
        sym = syms[0]
    if under is not None:
        col = element(under, "column")
        if not isinstance(col, FamilyInstance) or col.Category is None or \
                iid(col.Category.Id) != iid(ElementId(BuiltInCategory.OST_StructuralColumns)):
            raise ValueError("element %s is not a structural column" % under)
        if not isinstance(col.Location, LocationPoint):
            raise ValueError("column %s is slanted: pass at_mm for its footing" % under)
        base_param = col.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_PARAM)
        col_level = doc.GetElement(base_param.AsElementId()) if base_param is not None else doc.GetElement(col.LevelId)
        off = col.get_Parameter(BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM)
        z = col_level.ProjectElevation + (off.AsDouble() if off is not None else 0.0)
        p = col.Location.Point
        point = XYZ(p.X, p.Y, z)
        lvl = level(level_ref) if level_ref else col_level
        extra["under_column"] = iid(col.Id)
    else:
        lvl = level(level_ref) if level_ref else lowest_level()
        point = pt(at, z=lvl.ProjectElevation * MM)
elif kind == "wall":
    if wall_ref is None:
        raise ValueError("a wall foundation takes wall (the wall id)")
    if at is not None or under is not None or boundary:
        raise ValueError("at_mm, under_column and boundary_mm do not apply to a wall foundation")
    w = element(wall_ref, "wall")
    if not isinstance(w, Wall):
        raise ValueError("element %s is not a wall" % wall_ref)
    if any(iid(f.WallId) == iid(w.Id) for f in collect(WallFoundation)):
        raise ValueError("wall %s already has a wall foundation" % wall_ref)
    if type_ref:
        ft = type_of(type_ref, cls=WallFoundationType, what="wall foundation type")
    else:
        types = sorted(collect(WallFoundationType), key=lambda t: str(name_of(t)))
        if not types:
            raise ValueError("the document has no wall foundation type")
        ft = types[0]
    lvl = doc.GetElement(w.LevelId)
    if level_ref:
        raise ValueError("a wall foundation follows its wall's base level: drop level")
else:
    if not boundary:
        raise ValueError("a foundation slab takes boundary_mm (a closed polygon [[x, y], ...])")
    if at is not None or under is not None or wall_ref is not None:
        raise ValueError("at_mm, under_column and wall do not apply to a foundation slab")
    if type_ref:
        ft = type_of(type_ref, cls=FloorType, what="foundation slab type")
        if not ft.IsFoundationSlab:
            raise ValueError("floor type '%s' is not a foundation slab type" % name_of(ft))
    else:
        types = sorted([t for t in collect(FloorType) if t.IsFoundationSlab], key=lambda t: str(name_of(t)))
        if not types:
            raise ValueError("the document has no foundation slab type: duplicate a floor type as a foundation slab")
        ft = types[0]
    lvl = level(level_ref) if level_ref else lowest_level()
    loops = List[CurveLoop]()
    loops.Add(curve_loop(pts(boundary, z=lvl.ProjectElevation * MM)))
    if not BoundaryValidation.IsValidHorizontalBoundary(loops):
        raise ValueError("boundary_mm is not a valid closed horizontal boundary (self-intersecting or open)")
if rotation and kind != "isolated":
    raise ValueError("rotation_deg applies to an isolated footing only")

with tx("create_foundation"):
    if kind == "isolated":
        activate(sym)
        f = doc.Create.NewFamilyInstance(point, sym, lvl, StructuralType.Footing)
        if rotation:
            ElementTransformUtils.RotateElement(doc, f.Id, Line.CreateBound(point, point + XYZ.BasisZ),
                                                math.radians(rotation))
        type_el = sym
    elif kind == "wall":
        try:
            f = WallFoundation.Create(doc, ft.Id, w.Id)
        except Exception as e:
            raise ValueError("Revit refused a wall foundation under wall %d: %s" % (iid(w.Id), getattr(e, "Message", e)))
        type_el = ft
        extra["wall"] = iid(w.Id)
    else:
        f = Floor.Create(doc, loops, ft.Id, lvl.Id, True, None, 0.0)
        type_el = ft
    doc.Regenerate()
    loc = f.Location
    if isinstance(loc, LocationPoint):
        extra["point_mm"] = pt_mm(loc.Point)
        # to check in Revit: the footing keeps the Z of the point given (column base or at_mm z) rather than the level
        if kind == "isolated" and abs(loc.Point.Z - point.Z) * MM > 1.0:
            extra["warning"] = "the footing sits at %.1f mm, not at the %.1f mm asked" % (loc.Point.Z * MM, point.Z * MM)
    if kind == "slab":
        extra["area_m2"] = round(f.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED).AsDouble() * 0.09290304, 3)
result = dict({"id": iid(f.Id), "kind": kind, "class": f.GetType().Name,
               "type": {"id": iid(type_el.Id), "name": name_of(type_el)},
               "level": {"id": iid(lvl.Id), "name": name_of(lvl)} if lvl is not None else None}, **extra)
