# rift-tool: read
# Elements visible in a view, counted by category, with one page of them. inputs: view (default active), category
# (optional), limit=200, offset=0
v = view(arg("view"))
col = FilteredElementCollector(doc, v.Id).WhereElementIsNotElementType()
if arg("category"):
    col = col.OfCategoryId(category(arg("category")).Id)
by_cat = {}
seen = []
for el in col:
    c = cat_name(el) or "(no category)"
    by_cat[c] = by_cat.get(c, 0) + 1
    seen.append(el)
# offset=0: one page of the elements, sorted by id
result = page(seen, key=lambda e: iid(e.Id), order="id", name="elements")
result["elements"] = [summary(el) for el in result["elements"]]
result["view"] = v.Name
result["by_category"] = dict(sorted(by_cat.items()))
