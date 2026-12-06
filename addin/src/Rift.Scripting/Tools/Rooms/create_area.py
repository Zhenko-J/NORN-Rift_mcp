# rift-tool: write
# Create an area at a point of an area plan (rvt-mcp's create_area). inputs: view (area plan), at_mm [x, y], name, number
SQM = 0.09290304
v = require_document_view(arg("view", required=True))
if not isinstance(v, ViewPlan) or v.ViewType != ViewType.AreaPlan:
    raise ValueError("view '%s' is a %s: an area is placed in an area plan (create_view an area plan of the scheme)" % (v.Name, v.ViewType))
at = list(arg("at_mm", required=True))
if len(at) not in (2, 3):
    raise ValueError("at_mm is [x, y] in mm, not %r" % (at,))
uv = UV(float(at[0]) / MM, float(at[1]) / MM)
name = clean_text(arg("name"), 200) if arg("name") else None
number = clean_text(arg("number"), 100) if arg("number") else None
scheme = v.AreaScheme


def same_scheme(a):
    try:
        return iid(a.AreaScheme.Id) == iid(scheme.Id)
    except Exception:
        return False


if number:
    for a in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Areas).WhereElementIsNotElementType():
        if isinstance(a, Area) and a.Number == number and same_scheme(a):
            raise ValueError("an area numbered '%s' already exists in scheme '%s'" % (number, scheme.Name))
warnings = []
with tx("create_area"):
    a = doc.Create.NewArea(v, uv)
    if name:
        p = a.get_Parameter(BuiltInParameter.ROOM_NAME)
        if p is not None and not p.IsReadOnly:
            p.Set(name)
        else:
            a.Name = name
    if number:
        a.Number = number
    doc.Regenerate()
    area_m2 = round(a.Area * SQM, 3)
    if area_m2 <= 0:
        warnings.append("the area is not enclosed (area 0): draw area boundary lines (create_room_separator kind 'area')")
lev = v.GenLevel
result = {"id": iid(a.Id), "number": a.Number, "name": a.get_Parameter(BuiltInParameter.ROOM_NAME).AsString(),
          "scheme": scheme.Name if scheme is not None else None, "level": lev.Name if lev is not None else None,
          "view": v.Name, "area_m2": area_m2, "location_mm": pt_mm(XYZ(uv.U, uv.V, 0)), "warnings": warnings}
