# rift-tool: read
# Counts of the model: instances (and types) per category, views by type, sheets, schedules, families, in-place
# families, warnings (rvt-mcp's analyze_model_statistics). inputs: categories, include_types=false, include_views=true
cat_refs = arg("categories")
include_types = bool(arg("include_types", False))
include_views = bool(arg("include_views", True))
# Elements read at most (fiche C § 1.4); not in ARGS yet: the default applies until the server passes it.
max_elements = max(1, int(arg("max_elements", 200000) or 200000))

wanted = None
wanted_names = {}
if cat_refs:
    if not isinstance(cat_refs, list):
        cat_refs = [cat_refs]
    wanted = set()
    for ref in cat_refs:
        c = category(ref)
        wanted.add(iid(c.Id))
        wanted_names[iid(c.Id)] = (c.Name, str(c.CategoryType))

KINDS = ("Model", "Annotation")
names = {}
instances = {}
uncategorised = 0
other_kinds = 0
seen = 0
truncated = False
total = FilteredElementCollector(doc).WhereElementIsNotElementType().GetElementCount()
span = max(1, min(total, max_elements))
report_progress(0, "counting %d elements" % total)
for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
    if seen >= max_elements:
        truncated = True
        break
    seen += 1
    if seen % 5000 == 0:
        report_progress(int(seen * 80 / span), "counted %d of %d elements" % (seen, span))
    try:
        c = el.Category
    except Exception:
        c = None
    if c is None:
        uncategorised += 1
        continue
    cid = iid(c.Id)
    if wanted is not None and cid not in wanted:
        continue
    if cid not in names:
        names[cid] = (c.Name, str(c.CategoryType))
    if wanted is None and names[cid][1] not in KINDS:
        other_kinds += 1
        continue
    instances[cid] = instances.get(cid, 0) + 1

types = {}
if include_types:
    report_progress(82, "counting types")
    for t in FilteredElementCollector(doc).WhereElementIsElementType():
        try:
            c = t.Category
        except Exception:
            c = None
        if c is None:
            continue
        cid = iid(c.Id)
        if wanted is not None and cid not in wanted:
            continue
        if cid not in names:
            names[cid] = (c.Name, str(c.CategoryType))
        if wanted is None and names[cid][1] not in KINDS:
            continue
        types[cid] = types.get(cid, 0) + 1

keys = set(instances) | set(types) | (wanted if wanted is not None else set())
rows = []
for cid in keys:
    label = names.get(cid) or wanted_names.get(cid) or (None, None)
    d = {"category_id": cid, "category": label[0], "category_type": label[1], "instances": instances.get(cid, 0)}
    if include_types:
        d["types"] = types.get(cid, 0)
    rows.append(d)
rows.sort(key=lambda d: (-d["instances"], (d["category"] or "").lower()))

views_info = None
families_info = None
warnings_info = None
if include_views:
    report_progress(88, "counting views, families and warnings")
    by_type = {}
    templates = 0
    sheets = 0
    schedules = 0
    for v in collect(View):
        if v.IsTemplate:
            templates += 1
            continue
        key = str(v.ViewType)
        by_type[key] = by_type.get(key, 0) + 1
        if isinstance(v, ViewSheet):
            sheets += 1
        elif isinstance(v, ViewSchedule):
            try:
                if v.IsTitleblockRevisionSchedule or v.IsInternalKeynoteSchedule:
                    continue
            except Exception:
                pass
            schedules += 1
    views_info = {"views": sum(by_type.values()), "by_type": dict(sorted(by_type.items())), "templates": templates,
                  "sheets": sheets, "schedules": schedules}
    fam_total = 0
    in_place = 0
    for f in collect(Family):
        fam_total += 1
        try:
            if f.IsInPlace:
                in_place += 1
        except Exception:
            pass
    families_info = {"families": fam_total, "in_place": in_place, "loadable": fam_total - in_place,
                     "family_types": FilteredElementCollector(doc).OfClass(FamilySymbol).GetElementCount()}
    try:
        warnings = list(doc.GetWarnings())
        by_severity = {}
        by_text = {}
        for w in warnings:
            sev = str(w.GetSeverity())
            by_severity[sev] = by_severity.get(sev, 0) + 1
            text = w.GetDescriptionText()
            by_text[text] = by_text.get(text, 0) + 1
        top = sorted(by_text.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        warnings_info = {"total": len(warnings), "by_severity": by_severity,
                         "top": [{"description": k, "count": n} for k, n in top], "kinds": len(by_text)}
    except Exception as e:
        warnings_info = {"total": None, "error": "Revit did not list the warnings: %s" % e}

report_progress(100, "done")
result = {"elements_total": total, "elements_counted": seen, "max_elements": max_elements, "truncated": truncated,
          "uncategorised": uncategorised, "other_category_kinds": other_kinds if wanted is None else None,
          "categories": rows, "category_count": len(rows), "views": views_info, "families": families_info,
          "warnings": warnings_info, "workshared": bool(doc.IsWorkshared), "revit_version": app.VersionNumber}
