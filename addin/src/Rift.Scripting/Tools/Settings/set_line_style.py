# rift-tool: write
# Create a line style (a subcategory of Lines) or change one: weight, colour, pattern (M8, ADR-043).
# inputs: name, create=true (create it when missing), weight (1-16), color (#RRGGBB or [r, g, b]),
# pattern (line pattern name, or "Solid")
name = clean_text(arg("name", required=True), 250).strip()
create = bool(arg("create", True))
weight = arg("weight")
if weight is not None and not (1 <= int(weight) <= 16):
    raise ValueError("weight is a line weight number from 1 to 16")
col = color(arg("color"))
pattern_ref = arg("pattern")
pattern_id = None
if pattern_ref:
    if str(pattern_ref).lower() == "solid":
        pattern_id = LinePatternElement.GetSolidPatternId()
    else:
        pattern_id = find_one(collect(LinePatternElement), pattern_ref, "line pattern").Id
lines_cat = Category.GetCategory(doc, BuiltInCategory.OST_Lines)
existing = None
for s in lines_cat.SubCategories:
    if s.Name == name:
        existing = s
if existing is None and not create:
    raise ValueError("line style '%s' does not exist (pass create true)" % name)
if existing is None and not lines_cat.CanAddSubcategory:
    raise ValueError("Revit cannot add a line style in this document")

with tx("set_line_style"):
    style = existing if existing is not None else doc.Settings.Categories.NewSubcategory(lines_cat, name)
    if weight is not None:
        style.SetLineWeight(int(weight), GraphicsStyleType.Projection)
    if col is not None:
        style.LineColor = col
    if pattern_id is not None:
        style.SetLinePatternId(pattern_id, GraphicsStyleType.Projection)

pid = style.GetLinePatternId(GraphicsStyleType.Projection)
result = {"id": iid(style.Id), "name": style.Name, "created": existing is None,
          "weight": style.GetLineWeight(GraphicsStyleType.Projection), "color": rgb(style.LineColor),
          "pattern": "Solid" if pid is None or iid(pid) <= 0 else name_of(doc.GetElement(pid))}
