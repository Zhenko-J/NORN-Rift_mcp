# rift-tool: read
# Tags that show nothing: empty text or orphaned (tagged element gone, room tag outside its room). Deletes nothing:
# removal goes through delete_elements (rvt-mcp's wipe_empty_tags, reduced to a read). inputs: view (default every
# view), category (the tag's category or the tagged elements' category), limit, offset
v = require_document_view(arg("view")) if arg("view") else None
cat = category(arg("category")) if arg("category") else None


def collector():
    return FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)


def owner(t):
    try:
        ov = doc.GetElement(t.OwnerViewId)
        return (name_of(ov), iid(ov.Id)) if ov is not None else (None, None)
    except Exception:
        return (None, None)


def tagged_ids(t):
    try:
        return [iid(i) for i in t.GetTaggedLocalElementIds()]
    except Exception:
        return []


def matches(t, ids):
    if cat is None:
        return True
    if t.Category is not None and iid(t.Category.Id) == iid(cat.Id):
        return True
    for i in ids:
        el = doc.GetElement(to_id(i))
        if el is not None and el.Category is not None and iid(el.Category.Id) == iid(cat.Id):
            return True
    return False


rows = []
for t in collector().OfClass(IndependentTag):
    ids = tagged_ids(t)
    if not matches(t, ids):
        continue
    reason = None
    try:
        if t.IsOrphaned:
            reason = "orphaned"
    except Exception:
        pass
    if reason is None:
        try:
            if (t.TagText or "").strip() == "":
                reason = "empty_text"
        except Exception:
            # TagText raises on a tag whose element sits in an unloaded link
            reason = "unreadable"
    if reason is None:
        continue
    vn, vid = owner(t)
    rows.append({"id": iid(t.Id), "class": "IndependentTag", "category": cat_name(t), "type": name_of(doc.GetElement(t.GetTypeId())),
                 "view": vn, "view_id": vid, "tagged_ids": ids, "reason": reason})

for t in collector().OfClass(SpatialElementTag):
    target = None
    try:
        for prop in ("Room", "Space", "Area"):
            if hasattr(t, prop):
                target = getattr(t, prop)
                break
    except Exception:
        target = None
    ids = [iid(target.Id)] if target is not None else []
    if not matches(t, ids):
        continue
    reason = None
    try:
        if t.IsOrphaned:
            reason = "orphaned"
    except Exception:
        pass
    if reason is None and target is None:
        reason = "orphaned"
    if reason is None:
        try:
            if target.Location is None:
                reason = "tagged_element_unplaced"
        except Exception:
            pass
    if reason is None:
        continue
    vn, vid = owner(t)
    rows.append({"id": iid(t.Id), "class": t.GetType().Name, "category": cat_name(t), "type": name_of(doc.GetElement(t.GetTypeId())),
                 "view": vn, "view_id": vid, "tagged_ids": ids, "reason": reason})
result = page(rows, name="tags")
