# rift-tool: read
# Types of a family, with their instance count; or, with category only, every loadable type of the category grouped
# by family (rvt-mcp's get_available_family_types). inputs: family (optional), category (optional), limit=500, offset=0
fam_ref = arg("family")
cat_ref = arg("category")
if (fam_ref is None or fam_ref == "") and (cat_ref is None or cat_ref == ""):
    raise ValueError("pass family (id or name) or category (every loadable type of the category)")
counts = {}
for fi in collect(FamilyInstance):
    try:
        counts[iid(fi.Symbol.Id)] = counts.get(iid(fi.Symbol.Id), 0) + 1
    except Exception:
        pass
if fam_ref is not None and fam_ref != "":
    f = find_one(collect(Family), fam_ref, "family")
    out = []
    for sid in f.GetFamilySymbolIds():
        s = doc.GetElement(sid)
        out.append({"id": iid(sid), "name": name_of(s), "active": s.IsActive, "instances": counts.get(iid(sid), 0)})
    result = page(out, key=lambda x: str(x["name"]), order="name", name="types")
    result["family"] = f.Name
else:
    cat = category(cat_ref)
    out = []
    by_family = {}
    for s in collect(FamilySymbol):
        try:
            if s.Category is None or iid(s.Category.Id) != iid(cat.Id):
                continue
            fam = s.Family
            fname = name_of(fam)
            out.append({"id": iid(s.Id), "name": name_of(s), "family": fname, "family_id": iid(fam.Id),
                        "active": s.IsActive, "instances": counts.get(iid(s.Id), 0)})
            by_family[fname] = by_family.get(fname, 0) + 1
        except Exception:
            pass
    result = page(out, key=lambda x: (str(x["family"]).lower(), str(x["name"]).lower(), x["id"]), order="family,name",
                  name="types")
    result["family"] = None
    result["category"] = cat.Name
    result["by_family"] = dict(sorted(by_family.items()))
