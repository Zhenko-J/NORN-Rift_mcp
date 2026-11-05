# rift-tool: read
# Elements of a category visible in a view that no dimension of that view references (rvt-mcp's
# find_undimensioned_elements). inputs: view (default active), category, limit, offset
v = require_document_view(arg("view"))
cat = category(arg("category", required=True))
dimensioned = set()
for dim in FilteredElementCollector(doc, v.Id).OfClass(Dimension):
    try:
        for ref in dim.References:
            # the face of a wall references the wall itself: enough to say the element has a dimension
            dimensioned.add(iid(ref.ElementId))
    except Exception:
        # References raises on a dimension whose host was deleted
        pass
rows = []
for el in FilteredElementCollector(doc, v.Id).OfCategoryId(cat.Id).WhereElementIsNotElementType():
    if iid(el.Id) in dimensioned:
        continue
    d = summary(el)
    d["view"] = v.Name
    rows.append(d)
result = page(rows, name="elements")
