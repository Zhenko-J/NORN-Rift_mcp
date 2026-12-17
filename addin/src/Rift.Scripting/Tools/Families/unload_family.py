# rift-tool: write deletes
# Unload a family. Revit has no unload: the family is deleted with its types, every placed instance and what Revit deletes
# with them (tags, hosted elements); load_family brings the family back, not its placements. In-place and system families
# are refused. With expected_instances, nothing is done unless the family has exactly that many placed instances. The
# counts come back in the receipt before anything is kept (dry run by default; in Heimdall the server asks the user's
# agreement in the chat before keeping, ADR-037).
# inputs: family (id or name), category (to disambiguate a name), expected_instances
families = list(collect(Family))
if arg("category"):
    cat = category(arg("category"))
    families = [f for f in families if f.FamilyCategory is not None and iid(f.FamilyCategory.Id) == iid(cat.Id)]
try:
    f = find_one(families, arg("family", required=True), "family")
except ValueError as e:
    raise reworded(e, "%s (loadable families only: system families such as walls or floors cannot be unloaded)" % e)
if f.IsInPlace:
    raise ValueError("'%s' is an in-place family: it is part of the model, delete its element instead" % f.Name)
symbols = [doc.GetElement(s) for s in f.GetFamilySymbolIds()]
per_type = dict((iid(s.Id), [name_of(s), 0]) for s in symbols)
places = {}
instances = 0
for fi in collect(FamilyInstance):
    t = iid(fi.GetTypeId())
    if t not in per_type:
        continue
    instances += 1
    per_type[t][1] += 1
    where = None
    try:
        if iid(fi.OwnerViewId) > 0:
            where = "view: " + doc.GetElement(fi.OwnerViewId).Name
        elif iid(fi.LevelId) > 0:
            where = "level: " + doc.GetElement(fi.LevelId).Name
    except Exception:
        pass
    where = where or "(no level)"
    places[where] = places.get(where, 0) + 1
expected = arg("expected_instances")
if expected is not None and int(expected) != instances:
    raise ValueError("'%s' has %d placed instances, not %d: nothing was deleted" % (f.Name, instances, int(expected)))
name = f.Name
fam_cat = f.FamilyCategory.Name if f.FamilyCategory is not None else None
fam_id = iid(f.Id)
with tx("unload_family"):
    # a sub-transaction rolled back gives the full list Revit would delete, while the elements still exist to be described
    probe = SubTransaction(doc)
    probe.Start()
    try:
        ids = list(doc.Delete(f.Id))
    except Exception as e:
        probe.RollBack()
        raise ValueError("Revit refused to delete family '%s': %s" % (name, e))
    probe.RollBack()
    by_category, other_families = {}, []
    for i in ids:
        el = doc.GetElement(i)
        if el is None:
            continue
        if isinstance(el, Family) and iid(el.Id) != fam_id:
            other_families.append(el.Name)
        key = cat_name(el) or el.GetType().Name
        by_category[key] = by_category.get(key, 0) + 1
    deleted = doc.Delete(f.Id)
result = {
    "family": name, "id": fam_id, "category": fam_cat,
    "types": sorted([{"type": n, "instances": c} for n, c in per_type.values()], key=lambda x: str(x["type"])),
    "instances": instances, "instances_by_place": places,
    "elements_deleted": deleted.Count, "deleted_by_category": by_category,
    "other_families_deleted": sorted(other_families, key=str), "reload_with": "load_family",
}
