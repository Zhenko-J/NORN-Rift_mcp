# rift-tool: read
# Element ids for a list of keys, as a spreadsheet names its rows. inputs: keys [..] (at most 5000), by ("id",
# "unique_id" or "parameter"), parameter (by parameter: its name, e.g. Mark or Sheet Number), category (optional:
# only this category), include_types (by parameter: search element types too). A key matches the parameter's text
# (AsString) or its display value (AsValueString), spaces trimmed; several elements for one key are all returned.
keys = arg("keys", required=True)
if not isinstance(keys, list) and not hasattr(keys, "__iter__"):
    raise ValueError("keys is a list of texts")
keys = [str(k).strip() for k in keys if k is not None and str(k).strip() != ""]
if len(keys) > 5000:
    raise ValueError("at most 5000 keys per call")
by = str(arg("by", "id") or "id").lower()
if by not in ("id", "unique_id", "parameter"):
    raise ValueError("by is id, unique_id or parameter")
cat_ref = arg("category")
cat = category(cat_ref) if cat_ref else None
found = {}
for k in keys:
    found[k] = []


def add(key, el):
    ids = found[key]
    i = iid(el.Id)
    if i not in ids:
        ids.append(i)


def in_category(el):
    if cat is None:
        return True
    c = el.Category
    return c is not None and iid(c.Id) == iid(cat.Id)


scanned = 0
if by == "id":
    for k in keys:
        if is_id(k):
            el = doc.GetElement(to_id(k))
            if el is not None and in_category(el):
                add(k, el)
elif by == "unique_id":
    for k in keys:
        el = doc.GetElement(k)
        if el is not None and in_category(el):
            add(k, el)
else:
    pname = arg("parameter", required=True)
    wanted = set(keys)
    collector = FilteredElementCollector(doc)
    if cat is not None:
        collector = collector.OfCategoryId(cat.Id)
    if not arg("include_types", False):
        collector = collector.WhereElementIsNotElementType()
    for el in collector:
        scanned += 1
        try:
            p = find_param(el, pname)
        except ValueError:
            continue
        texts = set()
        try:
            s = p.AsString()
            if s is not None:
                texts.add(s.strip())
        except Exception:
            pass
        try:
            s = p.AsValueString()
            if s is not None:
                texts.add(s.strip())
        except Exception:
            pass
        for t in texts:
            if t in wanted:
                add(t, el)

rows = []
for k in keys:
    ids = sorted(found[k])
    row = {"key": k, "ids": ids}
    if len(ids) == 1:
        el = doc.GetElement(to_id(ids[0]))
        tid = el.GetTypeId() if el is not None else None
        if tid is not None and iid(tid) > 0:
            row["type_id"] = iid(tid)
    rows.append(row)
result = {
    "by": by,
    "parameter": arg("parameter"),
    "category": cat.Name if cat is not None else None,
    "matches": rows,
    "found": len([r for r in rows if len(r["ids"]) == 1]),
    "ambiguous": len([r for r in rows if len(r["ids"]) > 1]),
    "missing": len([r for r in rows if not r["ids"]]),
    "scanned": scanned,
}
