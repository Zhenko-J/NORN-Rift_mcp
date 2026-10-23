# rift-tool: write
# Give the instances of one type another type of the same category (family or system types); both types are kept.
# inputs: from_type, to_type (ids or names), family / to_family (to disambiguate the names), element_ids (only these
# instances; default: every instance of from_type), limit_listed=200


def find_type(ref, family_ref, what):
    if family_ref:
        f = find_one(collect(Family), family_ref, "family")
        return find_one([doc.GetElement(s) for s in f.GetFamilySymbolIds()], ref, what)
    if is_id(ref):
        t = element(ref, what)
        if not isinstance(t, ElementType):
            raise ValueError("%s %s is not a type" % (what, ref))
        return t
    return find_one(FilteredElementCollector(doc).WhereElementIsElementType(), ref, what)


src = find_type(arg("from_type", required=True), arg("family"), "type")
dst = find_type(arg("to_type", required=True), arg("to_family") or arg("family"), "target type")
if iid(src.Id) == iid(dst.Id):
    raise ValueError("from_type and to_type are the same type")
if src.Category is None or dst.Category is None or iid(src.Category.Id) != iid(dst.Category.Id):
    raise ValueError("'%s' and '%s' are not of the same category" % (name_of(src), name_of(dst)))
ids = arg("element_ids")
if ids:
    targets = [element(i) for i in ids]
    for e in targets:
        if iid(e.GetTypeId()) != iid(src.Id):
            raise ValueError("element %d is not of type '%s'" % (iid(e.Id), name_of(src)))
else:
    targets = [e for e in FilteredElementCollector(doc).OfCategoryId(src.Category.Id).WhereElementIsNotElementType()
               if iid(e.GetTypeId()) == iid(src.Id)]
if not targets:
    raise ValueError("no instance of '%s' to change" % name_of(src))
changed, skipped = [], []
with tx("replace_family_type"):
    if isinstance(dst, FamilySymbol) and not dst.IsActive:
        dst.Activate()
    for e in targets:
        try:
            if iid(e.GroupId) > 0:
                skipped.append({"id": iid(e.Id), "reason": "in a group"})
                continue
        except Exception:
            pass
        try:
            e.ChangeTypeId(dst.Id)
            changed.append(iid(e.Id))
        except Exception as ex:
            skipped.append({"id": iid(e.Id), "reason": str(ex)[:200]})
limit = int(arg("limit_listed", 200))
result = {
    "from": name_of(src), "to": name_of(dst), "category": src.Category.Name,
    "changed": len(changed), "ids": changed[:limit], "skipped": skipped[:limit],
}
