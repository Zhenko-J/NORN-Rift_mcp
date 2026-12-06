# rift-tool: read
# Colour fill schemes (rooms, areas, spaces, ducts, pipes...) with their category, parameter, by value or by range, and
# their entries (value, caption, colour, fill pattern, visible, in use); on request the views that show each scheme
# (M8, ADR-043). Paged by category then name. inputs: category, name, include_entries=true, include_views=false,
# limit, offset
cat_ref = arg("category")
cat_id = iid(category(cat_ref).Id) if cat_ref else None
name_part = (arg("name") or "").lower()
with_entries = bool(arg("include_entries", True))
with_views = bool(arg("include_views", False))


def entry_value(e):
    st = e.StorageType
    if st == StorageType.String:
        return e.GetStringValue()
    if st == StorageType.Integer:
        return e.GetIntegerValue()
    if st == StorageType.Double:
        return e.GetDoubleValue()
    if st == StorageType.ElementId:
        i = e.GetElementIdValue()
        return iid(i) if i is not None else None
    return None


users = {}
if with_views:
    for vv in views(False):
        try:
            cats = list(vv.SupportedColorFillCategoryIds())
        except Exception:
            continue
        for c in cats:
            try:
                sid = vv.GetColorFillSchemeId(c)
            except Exception:
                continue
            if sid is not None and iid(sid) > 0:
                users.setdefault(iid(sid), []).append(iid(vv.Id))

rows = []
for s in collect(ColorFillScheme):
    cid = iid(s.CategoryId) if s.CategoryId is not None else None
    if cat_id is not None and cid != cat_id:
        continue
    n = name_of(s) or ""
    if name_part and name_part not in n.lower():
        continue
    cat = Category.GetCategory(doc, s.CategoryId) if s.CategoryId is not None else None
    pdef = s.ParameterDefinition
    pname = None
    if pdef is not None and iid(pdef) != -1:
        pe = doc.GetElement(pdef)
        if pe is not None:
            pname = name_of(pe)
        else:
            try:
                pname = LabelUtils.GetLabelFor(System.Enum.ToObject(BuiltInParameter, iid(pdef)))
            except Exception:
                pname = str(iid(pdef))
    row = {"id": iid(s.Id), "name": n, "title": s.Title, "category": cat.Name if cat is not None else None,
           "category_id": cid, "parameter": pname, "by_range": bool(s.IsByRange),
           "area_scheme_id": iid(s.AreaSchemeId) if s.AreaSchemeId is not None and iid(s.AreaSchemeId) > 0 else None,
           "storage": str(s.StorageType)}
    entries = list(s.GetEntries())
    row["entry_count"] = len(entries)
    if with_entries:
        out = []
        for e in entries[:500]:
            fp = e.FillPatternId
            out.append({"value": entry_value(e), "caption": e.Caption, "color": rgb(e.Color), "visible": bool(e.IsVisible),
                        "in_use": bool(e.IsInUse), "fill_pattern": name_of(doc.GetElement(fp)) if fp is not None and iid(fp) > 0 else None})
        row["entries"] = out
        row["entries_truncated"] = len(entries) > 500
    if with_views:
        row["views"] = sorted(users.get(iid(s.Id), []))[:200]
    rows.append(row)

result = page(rows, key=lambda r: (r["category"] or "", r["name"].lower(), r["id"]), order="category,name",
              name="schemes")
