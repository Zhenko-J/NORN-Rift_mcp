# rift-tool: write
# The view Revit opens the project on (Manage > Starting View) (M8, ADR-043). inputs: view (id or name; null: "Last
# Viewed")
ref = arg("view")
v = None
if ref is not None and ref != "":
    v = find_one([x for x in collect(View) if not x.IsTemplate], ref, "view")
svs = StartingViewSettings.GetStartingViewSettings(doc)
if v is not None and not svs.IsAcceptableStartingView(v.Id):
    raise ValueError("view '%s' cannot be the starting view" % v.Name)
old = svs.ViewId
before = name_of(doc.GetElement(old)) if old is not None and iid(old) > 0 else None
with tx("set_starting_view"):
    svs.ViewId = v.Id if v is not None else ElementId.InvalidElementId
result = {"before": before or "Last Viewed", "after": v.Name if v is not None else "Last Viewed",
          "id": iid(v.Id) if v is not None else None}
