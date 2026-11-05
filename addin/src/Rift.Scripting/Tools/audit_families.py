# rift-tool: read
# Audit of the loaded families, read from the project only (no family is opened): unused, in-place, near-duplicate names,
# nested (shared) families, shared families, families without types, non-standard names; oversized is not measurable
# without the .rfa file (rvt-mcp's audit_families). inputs: sections (default: all), category, limit_per_section=200,
# offset=0, budget_s=60
SECTIONS = ("unused", "in_place", "duplicates", "oversized", "nested", "shared", "missing_types", "non_standard_names")
wanted = arg("sections") or list(SECTIONS)
for s in wanted:
    if s not in SECTIONS:
        raise ValueError("section '%s' unknown (%s)" % (s, ", ".join(SECTIONS)))
cat = category(arg("category")) if arg("category") else None
per = max(1, min(int(arg("limit_per_section", 200) or 200), 5000))
skip = int(arg("offset", 0) or 0)
if skip < 0:
    raise ValueError("offset must be 0 or more")
b = Budget(arg("budget_s", 60))


def section_page(rows, key, order):
    rows = sorted(rows, key=key)
    cut = rows[skip:skip + per]
    more = skip + len(cut) < len(rows)
    return {"rows": cut, "total": len(rows), "offset": skip, "limit": per, "returned": len(cut), "truncated": more,
            "next_offset": skip + len(cut) if more else None, "order": order}


def fam_cat(f):
    try:
        return f.FamilyCategory
    except Exception:
        return None


families = []
for f in collect(Family):
    c = fam_cat(f)
    if cat is not None and (c is None or iid(c.Id) != iid(cat.Id)):
        continue
    families.append(f)

# Usage: one pass over the instances (family instances, tags, any element whose type is a family symbol).
report_progress(5, "counting instances")
type_use = {}
nested_parents = {}
for k, el in enumerate(FilteredElementCollector(doc).WhereElementIsNotElementType()):
    if k % 2000 == 0 and b.exhausted():
        break
    try:
        tid = iid(el.GetTypeId())
    except Exception:
        continue
    if tid <= 0:
        continue
    type_use[tid] = type_use.get(tid, 0) + 1
    if isinstance(el, FamilyInstance):
        try:
            sup = el.SuperComponent
        except Exception:
            sup = None
        if sup is not None:
            st = doc.GetElement(sup.GetTypeId())
            pf = family_of(st)
            nested_parents.setdefault(tid, set()).add(name_of(pf) if pf is not None else name_of(st))

base = []
n = len(families)
for k, f in enumerate(families):
    if b.exhausted():
        break
    if k % 50 == 0:
        report_progress(10 + int(60 * k / max(1, n)), "reading families %d/%d" % (k, n))
    c = fam_cat(f)
    sym_ids = [iid(x) for x in f.GetFamilySymbolIds()]
    used = [s for s in sym_ids if type_use.get(s, 0) > 0]
    shared = None
    try:
        p = f.get_Parameter(BuiltInParameter.FAMILY_SHARED)
        shared = bool(p.AsInteger()) if p is not None else None
    except Exception:
        pass
    parents = set()
    for s in sym_ids:
        parents |= nested_parents.get(s, set())
    base.append({"id": iid(f.Id), "name": f.Name, "category": c.Name if c is not None else None,
                 "annotation": c is not None and c.CategoryType == CategoryType.Annotation,
                 "types": len(sym_ids), "used_types": len(used), "instances": sum(type_use.get(s, 0) for s in sym_ids),
                 "in_place": bool(f.IsInPlace), "editable": bool(f.IsEditable), "shared": shared,
                 "nested_in": sorted(p for p in parents if p)})

by_name = lambda d: (str(d["name"]).lower(), d["id"])
out = {}
if "unused" in wanted:
    rows = [dict(d, unused_types=d["types"] - d["used_types"]) for d in base if d["instances"] == 0 and not d["nested_in"]]
    out["unused"] = section_page(rows, by_name, "name")
    out["unused"]["note"] = ("indirect use is not seen: profiles in sweeps, families chosen by a type parameter, "
                             "families only nested non-shared")
if "in_place" in wanted:
    out["in_place"] = section_page([d for d in base if d["in_place"]], by_name, "name")


def norm(name):
    s = (name or "").lower()
    s = re.sub(r"\b(copy|copie|copia|kopie)\b", " ", s)
    s = re.sub(r"[\(\[]\s*\d+\s*[\)\]]", " ", s)
    s = re.sub(r"[\s_\-\.]+\d{1,2}$", " ", s.strip())
    s = re.sub(r"[\s_\-\.]+", "", s)
    return s


if "duplicates" in wanted:
    groups = {}
    for d in base:
        if b.exhausted():
            break
        groups.setdefault((d["category"], norm(d["name"])), []).append(d)
    rows = []
    for (c, key), items in groups.items():
        if len(items) > 1 and key:
            rows.append({"category": c, "key": key, "count": len(items),
                         "families": [{"id": d["id"], "name": d["name"], "instances": d["instances"]} for d in sorted(items, key=by_name)]})
    out["duplicates"] = section_page(rows, lambda r: (str(r["category"]), r["key"]), "category,key")
if "oversized" in wanted:
    out["oversized"] = {"status": "not_checked",
                        "reason": "a loaded family keeps no file: its .rfa size is not readable from the project",
                        "equivalent": "families with the most types and instances are listed below as a proxy; "
                                      "measure the .rfa files on disk outside Revit",
                        "proxy": section_page([d for d in base if not d["in_place"]], lambda d: (-d["types"], -d["instances"], d["id"]), "types desc")}
if "nested" in wanted:
    rows = [d for d in base if d["nested_in"]]
    out["nested"] = section_page(rows, by_name, "name")
    out["nested"]["note"] = "shared nested families only: a non-shared nested family lives inside its parent and is not seen"
if "shared" in wanted:
    out["shared"] = section_page([d for d in base if d["shared"]], by_name, "name")
if "missing_types" in wanted:
    out["missing_types"] = section_page([d for d in base if d["types"] == 0], by_name, "name")
if "non_standard_names" in wanted:
    rows = []
    for d in base:
        nm = d["name"] or ""
        reasons = []
        if nm != nm.strip():
            reasons.append("leading or trailing space")
        if "  " in nm:
            reasons.append("double space")
        if re.search(r"\b(copy|copie|copia|kopie)\b", nm, re.I):
            reasons.append("copy marker")
        if re.search(r"^(family|famille)\s*\d*$", nm.strip(), re.I):
            reasons.append("default name")
        if re.search(r"[\(\[]\s*\d+\s*[\)\]]\s*$|[\s_\-]\d$", nm):
            reasons.append("numbered duplicate suffix")
        if re.search(r"[^\w\s\-\.\(\)\[\]&+,'/]", nm, re.U):
            reasons.append("unusual character")
        if any(ord(ch) < 32 for ch in nm):
            reasons.append("control character")
        if reasons:
            rows.append(dict(d, reasons=reasons))
    out["non_standard_names"] = section_page(rows, by_name, "name")

report_progress(100, "done")
result = {"families": len(base), "families_in_scope": n, "category": cat.Name if cat is not None else None,
          "sections": out}
result.update(b.state())
