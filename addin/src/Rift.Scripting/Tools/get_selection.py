# rift-tool: read
# The elements selected in Revit in the document read (rvt-mcp's get_selected_elements).
# inputs: include_parameters=false, limit, offset
if uidoc is None or not uidoc.Document.Equals(doc):
    raise ValueError("the selection belongs to the document shown in Revit; this document is not shown")
include = bool(arg("include_parameters", False))
out = []
for i in uidoc.Selection.GetElementIds():
    el = doc.GetElement(i)
    if el is None:
        continue
    d = summary(el)
    if include:
        d["parameters"] = parameters(el)
    out.append(d)
result = page(out, name="elements")
