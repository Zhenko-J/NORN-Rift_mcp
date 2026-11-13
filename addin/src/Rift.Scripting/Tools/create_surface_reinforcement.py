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
if kind == "area":
    rtype, bar = pick(AreaReinforcementType, arg("type"), "area reinforcement type"), pick(RebarBarType, arg("bar_type"), "rebar bar type")
elif kind == "path":
    rtype, bar = pick(PathReinforcementType, arg("type"), "path reinforcement type"), pick(RebarBarType, arg("bar_type"), "rebar bar type")
elif kind == "fabric_area":
    rtype, bar = pick(FabricAreaType, arg("type"), "fabric area type"), pick(FabricSheetType, arg("fabric_sheet_type"), "fabric sheet type")
else:
    rtype, bar = pick(FabricSheetType, arg("type") or arg("fabric_sheet_type"), "fabric sheet type"), None
flip = bool(arg("flip", False))
with tx("create_surface_reinforcement"):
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
            # to check in Revit: a single sheet created by FabricSheet.Create(doc, host, type) lies inside the host
            made = FabricSheet.Create(doc, host, rtype.Id)
            parts = []
    except Exception as e:
        raise ValueError("Revit could not create the %s reinforcement in host %d: %s" % (kind, iid(host.Id), getattr(e, "Message", e)))
    if made is None:
        raise ValueError("Revit created no %s reinforcement" % kind)
    doc.Regenerate()
    part_ids = sorted(iid(i) for i in parts)
result = {"id": iid(made.Id), "kind": kind, "host": {"id": iid(host.Id), "category": cat_name(host)},
          "type": {"id": iid(rtype.Id), "name": name_of(rtype)},
          "bar_type": {"id": iid(bar.Id), "name": name_of(bar)} if bar is not None else None,
          "boundary_mm": [pt_mm(p) for p in points] if points else "host boundary",
          "major_direction": [round(major.X, 4), round(major.Y, 4), round(major.Z, 4)], "parts": listed(part_ids)}
