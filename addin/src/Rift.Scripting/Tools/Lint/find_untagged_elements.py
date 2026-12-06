# rift-tool: read
# Elements of a category visible in a view that no tag in that view points to. inputs: view (default active), category,
# limit=500, offset=0
v = view(arg("view"))
cat = category(arg("category", required=True))
tagged = set()
for tag in FilteredElementCollector(doc, v.Id).OfClass(IndependentTag):
    try:
        for i in tag.GetTaggedLocalElementIds():
            tagged.add(iid(i))
    except Exception:
        try:
            tagged.add(iid(tag.TaggedLocalElementId))
        except Exception:
            pass
for tag in FilteredElementCollector(doc, v.Id).OfClass(SpatialElementTag):
    try:
        if isinstance(tag, Architecture.RoomTag):
            tagged.add(iid(tag.TaggedLocalRoomId))
        elif isinstance(tag, AreaTag):
            tagged.add(iid(tag.Area.Id))
    except Exception:
        pass
found = []
for el in FilteredElementCollector(doc, v.Id).OfCategoryId(cat.Id).WhereElementIsNotElementType():
    if iid(el.Id) in tagged:
        continue
    found.append(el)
# offset=0: one page of the untagged elements, sorted by id
result = page(found, key=lambda e: iid(e.Id), order="id", name="elements")
result["elements"] = [summary(el) for el in result["elements"]]
result["view"] = v.Name
result["category"] = cat.Name
result["untagged"] = len(found)
