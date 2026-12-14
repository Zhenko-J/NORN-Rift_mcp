# rift-tool: write
# Create a truss of a truss type along a line (Truss.Create), on the level's plane when the line lies at the level's
# elevation, else on a horizontal sketch plane at the line's height (M8). inputs: type, from_mm, to_mm, level
from Autodesk.Revit.DB.Structure import Truss

# M8 acceptance: Revit's collector refuses OfClass(TrussType) ("exists in the API, but not in Revit's native object
# model"); truss types are the element types of the Trusses category.
truss_types = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Truss).WhereElementIsElementType())
if not truss_types:
    raise ValueError("the document has no truss type: load a truss family (Trusses category) first")
t = find_one(truss_types, arg("type", required=True), "truss type")
p1 = pt(arg("from_mm", required=True))
p2 = pt(arg("to_mm", required=True))
if abs(p1.Z - p2.Z) * MM > 0.5:
    raise ValueError("a truss is drawn on a horizontal plane: from_mm and to_mm need the same z")
if p1.DistanceTo(p2) * MM < 1.0:
    raise ValueError("from_mm and to_mm coincide")
lvl = level(arg("level"), z_mm=p1.Z * MM)
on_level = abs(lvl.ProjectElevation - p1.Z) * MM < 0.5
with tx("create_truss"):
    if on_level:
        sp = SketchPlane.Create(doc, lvl.Id)
    else:
        sp = SketchPlane.Create(doc, Plane.CreateByNormalAndOrigin(XYZ.BasisZ, p1))
    try:
        truss = Truss.Create(doc, t.Id, sp.Id, Line.CreateBound(p1, p2))
    except Exception as e:
        raise ValueError("Revit could not create the truss: %s" % getattr(e, "Message", e))
    doc.Regenerate()
    members = sorted(iid(i) for i in truss.Members)
result = {"id": iid(truss.Id), "type": {"id": iid(t.Id), "name": name_of(t)}, "level": {"id": iid(lvl.Id), "name": lvl.Name},
          "sketch_plane": "level" if on_level else "horizontal plane at z", "from_mm": pt_mm(p1), "to_mm": pt_mm(p2),
          "length_mm": round(p1.DistanceTo(p2) * MM, 1), "members": listed(members)}
