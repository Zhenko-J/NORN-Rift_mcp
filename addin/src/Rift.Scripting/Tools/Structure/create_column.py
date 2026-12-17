# rift-tool: write
# Place a structural (or architectural) column from a base level to a top level or a height, vertical or slanted
# (rvt-mcp's create_structural_column). inputs: type, family, at_mm [x, y], level, top_level, height_mm,
# base_offset_mm=0, top_offset_mm=0, rotation_deg=0, structural=true, slanted_to_mm [x, y, z]
from Autodesk.Revit.DB.Structure import StructuralType

structural = bool(arg("structural", True))
want_cat = BuiltInCategory.OST_StructuralColumns if structural else BuiltInCategory.OST_Columns
other_cat = BuiltInCategory.OST_Columns if structural else BuiltInCategory.OST_StructuralColumns
type_ref = arg("type", required=True)
family = arg("family")
try:
    sym = type_of(type_ref, family=family, cat=want_cat, cls=FamilySymbol, what="column type")
except ValueError:
    try:
        type_of(type_ref, family=family, cat=other_cat, cls=FamilySymbol, what="column type")
    except ValueError:
        raise refusal("not_found", "column type '%s' not found among %s columns" % (type_ref, "structural" if structural else "architectural"))
    raise ValueError("column type '%s' is %s column: pass structural %s" % (
        type_ref, "an architectural" if structural else "a structural", "false" if structural else "true"))

at = arg("at_mm", required=True)
if len(list(at)) not in (2, 3):
    raise ValueError("at_mm is [x, y] in mm, not %r" % (at,))
base = level(arg("level", required=True))
base_offset = float(arg("base_offset_mm", 0.0) or 0.0)
top_offset = float(arg("top_offset_mm", 0.0) or 0.0)
rotation = float(arg("rotation_deg", 0.0) or 0.0)
height = arg("height_mm")
slanted_to = arg("slanted_to_mm")
top_ref = arg("top_level")

base_z_mm = base.ProjectElevation * MM
base_point = XYZ(float(at[0]) / MM, float(at[1]) / MM, base.ProjectElevation)

if slanted_to is not None:
    if not structural:
        raise ValueError("an architectural column cannot be slanted: pass structural true")
    if rotation:
        raise ValueError("rotation_deg does not apply to a slanted column")
    if top_ref or height is not None or top_offset:
        raise ValueError("a slanted column takes its top from slanted_to_mm: drop top_level, height_mm and top_offset_mm")
    if len(list(slanted_to)) != 3:
        raise ValueError("slanted_to_mm is [x, y, z] in mm")
    top_point = pt(slanted_to)
    start = XYZ(base_point.X, base_point.Y, (base_z_mm + base_offset) / MM)
    if top_point.Z <= start.Z + 1e-6:
        raise ValueError("the top point of a slanted column must be above its base (%.1f mm)" % (start.Z * MM))
    axis = Line.CreateBound(start, top_point)
    top = None
else:
    if top_ref and height is not None:
        raise ValueError("pass top_level or height_mm, not both")
    if top_ref:
        top = level(top_ref)
    elif height is not None:
        if top_offset:
            raise ValueError("with height_mm the top is base level + base_offset_mm + height_mm: drop top_offset_mm")
        if float(height) <= 0:
            raise ValueError("height_mm must be greater than 0")
        top = base
        top_offset = base_offset + float(height)
    else:
        above = [l for l in levels_by_elevation() if l.ProjectElevation > base.ProjectElevation + 1e-6]
        if not above:
            raise ValueError("no level above '%s': pass top_level or height_mm" % name_of(base))
        top = above[0]
    if top.ProjectElevation * MM + top_offset <= base_z_mm + base_offset + 0.5:
        raise ValueError("the top (%.1f mm) must be above the base (%.1f mm)" % (
            top.ProjectElevation * MM + top_offset, base_z_mm + base_offset))


def set_bip(el, name, value):
    p = el.get_Parameter(getattr(BuiltInParameter, name))
    if p is None or p.IsReadOnly:
        raise ValueError("parameter %s cannot be set on this column" % name)
    if not p.Set(value):
        raise ValueError("Revit refused %s" % name)


def read_len(el, name):
    p = el.get_Parameter(getattr(BuiltInParameter, name))
    return round(p.AsDouble() * MM, 1) if p is not None else None


with tx("create_column"):
    activate(sym)
    if slanted_to is not None:
        # to check in Revit: NewFamilyInstance(Curve, symbol, level, StructuralType.Column) builds a slanted column
        col = doc.Create.NewFamilyInstance(axis, sym, base, StructuralType.Column)
    else:
        kind = StructuralType.Column if structural else StructuralType.NonStructural
        col = doc.Create.NewFamilyInstance(base_point, sym, base, kind)
        set_bip(col, "FAMILY_TOP_LEVEL_PARAM", top.Id)
        set_bip(col, "FAMILY_TOP_LEVEL_OFFSET_PARAM", top_offset / MM)
        set_bip(col, "FAMILY_BASE_LEVEL_OFFSET_PARAM", base_offset / MM)
        if rotation:
            ElementTransformUtils.RotateElement(doc, col.Id, Line.CreateBound(base_point, base_point + XYZ.BasisZ),
                                                math.radians(rotation))
    doc.Regenerate()
    top_param = col.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM)
    top_level_id = top_param.AsElementId() if top_param is not None else None
    loc = col.Location
    if isinstance(loc, LocationPoint):
        location = {"point_mm": pt_mm(loc.Point), "rotation_deg": round(math.degrees(loc.Rotation), 4)}
    elif isinstance(loc, LocationCurve):
        location = {"start_mm": pt_mm(loc.Curve.GetEndPoint(0)), "end_mm": pt_mm(loc.Curve.GetEndPoint(1))}
    else:
        location = None
result = {"id": iid(col.Id), "type": {"id": iid(sym.Id), "name": name_of(sym), "family": sym.FamilyName},
          "structural": structural, "slanted": slanted_to is not None,
          "base_level": {"id": iid(base.Id), "name": name_of(base)},
          "top_level": {"id": iid(top_level_id), "name": name_of(doc.GetElement(top_level_id))}
          if top_level_id is not None and iid(top_level_id) > 0 else None,
          "base_offset_mm": read_len(col, "FAMILY_BASE_LEVEL_OFFSET_PARAM"),
          "top_offset_mm": read_len(col, "FAMILY_TOP_LEVEL_OFFSET_PARAM"), "location": location}
