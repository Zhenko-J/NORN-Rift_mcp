# rift-tool: read
# The saved selections (selection filters) of the document, or the elements of one, paged (rvt-mcp's
# list_saved_selections and load_selection; to select them in Revit: select_elements). inputs: set, limit, offset
set_ref = arg("set")
sets = list(collect(SelectionFilterElement))


def row(sf):
    return {"id": iid(sf.Id), "name": sf.Name, "element_count": sf.GetElementIds().Count}


if set_ref is not None and set_ref != "":
    sf = find_one(sets, set_ref, "saved selection")
    rows = []
    missing = 0
    for i in sf.GetElementIds():
        el = doc.GetElement(i)
        if el is None:
            missing += 1
            rows.append({"id": iid(i), "missing": True})
        else:
            rows.append(summary(el))
    list_name = "elements"
    extra = {"set": row(sf), "missing": missing}
else:
    rows = [row(sf) for sf in sets]
    list_name = "sets"
    extra = {}

result = page(rows, order="id", name=list_name)
result.update(extra)
