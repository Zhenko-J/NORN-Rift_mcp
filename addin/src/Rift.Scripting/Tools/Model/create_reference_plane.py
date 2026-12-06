# rift-tool: write
# Create a named reference plane (M8 modelling): through from_mm - to_mm and the vertical by default, or through a
# third point; shown in the given view (default: the active one). inputs: from_mm, to_mm, third_mm, name, view
a = pt(arg("from_mm", required=True))
b = pt(arg("to_mm", required=True))
if a.DistanceTo(b) < 1e-6:
    raise ValueError("from_mm and to_mm coincide")
third = arg("third_mm")
c = pt(third) if third is not None else None
if c is None and (b - a).Normalize().CrossProduct(XYZ.BasisZ).GetLength() < 1e-9:
    raise ValueError("from_mm - to_mm is vertical: pass third_mm, a point of the plane off that line")
if c is not None and (b - a).CrossProduct(c - a).GetLength() < 1e-9:
    raise ValueError("third_mm is on the line from_mm - to_mm: it must be off the line")
name = clean_text(arg("name"), 200) if arg("name") else None
if name and any(name_of(r) == name for r in collect(ReferencePlane)):
    raise ValueError("a reference plane is already named '%s'" % name)
v = require_document_view(arg("view"))

with tx("create_reference_plane"):
    if c is None:
        rp = doc.Create.NewReferencePlane(a, b, XYZ.BasisZ, v)
    else:
        rp = doc.Create.NewReferencePlane2(a, b, c, v)
    if name:
        rp.Name = name
    doc.Regenerate()

n = rp.Normal
result = {"id": iid(rp.Id), "name": rp.Name, "view": v.Name, "bubble_end_mm": pt_mm(rp.BubbleEnd),
          "free_end_mm": pt_mm(rp.FreeEnd), "normal": [round(n.X, 6), round(n.Y, 6), round(n.Z, 6)],
          "vertical": abs(n.Z) < 1e-6}
