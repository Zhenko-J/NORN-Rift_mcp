# rift-tool: write
# Create area reinforcement, path reinforcement, a fabric area or a single fabric sheet in a concrete host (floor, wall,
# foundation): AreaReinforcement.Create, PathReinforcement.Create, FabricArea.Create, FabricSheet.Create (M8). Hooks are
# left out (none). inputs: kind, host, boundary_mm, major_direction, type, bar_type, fabric_sheet_type, flip=false
from Autodesk.Revit.DB.Structure import (AreaReinforcement, AreaReinforcementType, PathReinforcement,
                                         PathReinforcementType, FabricArea, FabricAreaType, FabricSheet,
                                         FabricSheetType, RebarBarType, RebarHostData)


def first(cls, what):
    items = sorted(collect(cls), key=lambda t: iid(t.Id))
    if not items:
        raise ValueError("the document has no %s" % what)
    return items[0]


def pick(cls, ref, what):
    return find_one(collect(cls), ref, what) if ref else first(cls, what)


kind = arg("kind", required=True)
if kind not in ("area", "path", "fabric_area", "fabric_sheet"):
    raise ValueError("kind must be area, path, fabric_area or fabric_sheet")
host = element(arg("host", required=True), "host")
if not RebarHostData.IsValidHost(host):
    raise ValueError("element %d (%s) is not a valid reinforcement host (structural concrete floor, wall or foundation)"
                     % (iid(host.Id), cat_name(host)))
boundary = arg("boundary_mm")
points = pts(boundary) if boundary else []
md = arg("major_direction") or [1.0, 0.0, 0.0]
if len(md) != 3:
    raise ValueError("major_direction is [x, y, z]")
major = XYZ(float(md[0]), float(md[1]), float(md[2]))
if major.GetLength() < 1e-9:
    raise ValueError("major_direction must not be zero")
major = major.Normalize()
none = ElementId.InvalidElementId
curves = List[Curve]()
loops = List[CurveLoop]()
if kind in ("area", "fabric_area") and points:
    loop = curve_loop(points)
    for c in loop:
        curves.Add(c)
    loops.Add(loop)
if kind == "path":
    if len(points) < 2:
        raise ValueError("path needs boundary_mm: the polyline of the path, at least 2 points")
    for c in lines(points, False):
        curves.Add(c)
# M8 acceptance: a document without area or path reinforcement type refused; Revit's default type is now created
# (AreaReinforcementType.CreateDefaultAreaReinforcementType, PathReinforcementType.CreateDefaultPathReinforcementType)
# when no type is named and the document has none.
DEFAULTS = {"area": (AreaReinforcementType, "CreateDefaultAreaReinforcementType", "area reinforcement type"),
            "path": (PathReinforcementType, "CreateDefaultPathReinforcementType", "path reinforcement type")}
make_default = None
if kind in DEFAULTS:
    cls, maker, what = DEFAULTS[kind]
    if arg("type") or list(collect(cls)):
        rtype = pick(cls, arg("type"), what)
    else:
        rtype, make_default = None, (cls, maker)
    bar = pick(RebarBarType, arg("bar_type"), "rebar bar type")
elif kind == "fabric_area":
    rtype, bar = pick(FabricAreaType, arg("type"), "fabric area type"), pick(FabricSheetType, arg("fabric_sheet_type"), "fabric sheet type")
else:
    rtype, bar = pick(FabricSheetType, arg("type") or arg("fabric_sheet_type"), "fabric sheet type"), None
flip = bool(arg("flip", False))
with tx("create_surface_reinforcement"):
    if make_default is not None:
        try:
            rtype = doc.GetElement(getattr(make_default[0], make_default[1])(doc))
        except Exception as e:
            raise ValueError("the document has no %s reinforcement type and Revit could not create its default one: %s"
                             % (kind, getattr(e, "Message", e)))
    try:
        if kind == "area":
            if curves.Count:
                made = AreaReinforcement.Create(doc, host, curves, major, rtype.Id, bar.Id, none)
            else:
                made = AreaReinforcement.Create(doc, host, major, rtype.Id, bar.Id, none)
            parts = made.GetRebarInSystemIds()
        elif kind == "path":
            made = PathReinforcement.Create(doc, host, curves, flip, rtype.Id, bar.Id, none, none)
            parts = made.GetRebarInSystemIds()
        elif kind == "fabric_area":
            if loops.Count:
                made = FabricArea.Create(doc, host, loops, major, points[0], rtype.Id, bar.Id)
            else:
                made = FabricArea.Create(doc, host, major, rtype.Id, bar.Id)
            parts = made.GetFabricSheetElementIds()
        else:
            # Checked in Revit 2026: FabricSheet.Create alone gives a sheet without geometry and the commit is then
            # rolled back by Revit; the sheet must be placed with PlaceInHost, after a regeneration (before it Revit
            # answers 'transform defines the placement out of the host'). The sheet extends from the origin along
            # the major direction: the origin is boundary_mm[0] when given, else a corner of the host.
            made = FabricSheet.Create(doc, host, rtype.Id)
            sheet_id = made.Id
            doc.Regenerate()
            made = doc.GetElement(sheet_id)
            box = host.get_BoundingBox(None)
            if made is None or box is None:
                raise ValueError("Revit did not keep the sheet it created")
            inset = 100.0 / MM
            place = Transform.Identity
            if isinstance(host, Wall):
                along = host.Location.Curve.GetEndPoint(1).Subtract(host.Location.Curve.GetEndPoint(0)).Normalize()
                place.BasisX, place.BasisZ = along, host.Orientation
                place.BasisY = host.Orientation.CrossProduct(along)
                start = host.Location.Curve.GetEndPoint(0)
                place.Origin = XYZ(start.X, start.Y, box.Min.Z + inset).Add(along.Multiply(inset))
            else:
                flat = XYZ(major.X, major.Y, 0.0)
                flat = flat.Normalize() if flat.GetLength() > 1e-9 else XYZ.BasisX
                place.BasisX, place.BasisY, place.BasisZ = flat, XYZ.BasisZ.CrossProduct(flat), XYZ.BasisZ
                middle = (box.Min.Z + box.Max.Z) / 2.0
                place.Origin = (XYZ(points[0].X, points[0].Y, middle) if points
                                else XYZ(box.Min.X + inset, box.Min.Y + inset, middle))
            try:
                made.PlaceInHost(host, place)
            except Exception as e:
                raise ValueError("the sheet could not be placed at %s: %s (give boundary_mm: its first point is the"
                                 " corner the sheet starts from, inside the host)" % (pt_mm(place.Origin), getattr(e, "Message", e)))
            parts = []
    except Exception as e:
        raise ValueError("Revit could not create the %s reinforcement in host %d: %s" % (kind, iid(host.Id), getattr(e, "Message", e)))
    if made is None:
        raise ValueError("Revit created no %s reinforcement" % kind)
    made_id = made.Id
    doc.Regenerate()
    # M8 acceptance: the single fabric sheet was no longer valid after the regeneration ('referenced object is not
    # valid'); the element is read again by its id and a removal is reported clearly.
    made = doc.GetElement(made_id)
    if made is None or not made.IsValidObject:
        raise ValueError("Revit did not keep the %s in host %d after creating it%s" % (
            kind, iid(host.Id), " (a single sheet of this type may not fit the host: kind fabric_area with this"
                                " fabric_sheet_type covers a boundary)" if kind == "fabric_sheet" else ""))
    part_ids = sorted(iid(i) for i in parts)
result = {"id": iid(made.Id), "kind": kind, "host": {"id": iid(host.Id), "category": cat_name(host)},
          "type": {"id": iid(rtype.Id), "name": name_of(rtype), "created_default": make_default is not None},
          "bar_type": {"id": iid(bar.Id), "name": name_of(bar)} if bar is not None else None,
          "boundary_mm": [pt_mm(p) for p in points] if points else "host boundary",
          "major_direction": [round(major.X, 4), round(major.Y, 4), round(major.Z, 4)], "parts": listed(part_ids)}
