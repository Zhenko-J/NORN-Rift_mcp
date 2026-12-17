# rift-tool: write agent
# Edit a family of the model (family) or a .rfa of the library (path) with `body` (IronPython inside the family document,
# rift_family as F), flex it, save it (save_to; or over `path` with overwrite=true; staged and moved only when the run is
# kept, ADR-050) and reload it into the model under its own name: the placed instances follow (ADR-041). The family document is opened during the run, owned by it and closed by the guard.
# inputs: family (name or id in the model) or path (absolute .rfa), body (optional), save_to (folder or .rfa path),
# overwrite=false, reload=true, overwrite_parameters=false, flex=true
import rift_family as F

app = doc.Application
ref = arg("family")
path = arg("path")
body = arg("body")
save_to = arg("save_to")
overwrite = bool(arg("overwrite", False))
reload_it = bool(arg("reload", True))
overwrite_parameters = bool(arg("overwrite_parameters", False))
do_flex = bool(arg("flex", True))
if not ref and not path:
    raise ValueError("pass family (a family of the model) or path (a .rfa file)")
if arg("language", "python") != "python":
    raise ValueError("body is IronPython only for now")

family = None
if ref:
    family = find_one(collect(Family), ref, "family")
    if family.IsInPlace:
        raise refusal("api_limit", "'%s' is an in-place family: Revit's API cannot edit it; build a loadable family with create_family" % family.Name,
                      alternative="build a loadable family with create_family")
    if not family.IsEditable:
        raise ValueError("'%s' is a system family: it has no family document; duplicate and set its types instead" % family.Name)
    fdoc = F.open_family(doc, family)
    instances_before = 0
    for sid in family.GetFamilySymbolIds():
        instances_before += len(list(FilteredElementCollector(doc).OfClass(FamilyInstance).WherePasses(FamilyInstanceFilter(doc, sid))))
else:
    fdoc = F.open_family(doc, str(path).strip().strip('"'))
    instances_before = 0
name = fdoc.Title[:-4] if fdoc.Title.lower().endswith(".rfa") else fdoc.Title
out = {"family": name, "family_document": fdoc.Title, "category": F.family_category(fdoc), "source": "model" if family is not None else "file"}

target_path = None
if save_to:
    s = str(save_to).strip().strip('"')
    target_path = s if s.lower().endswith(".rfa") else s.rstrip("\\/") + "\\" + name + ".rfa"
elif path and overwrite and body:
    target_path = str(path).strip().strip('"')

with F.family_tx(fdoc, "edit_family: build"):
    if body:
        ns = {"fdoc": fdoc, "doc": fdoc, "project": doc, "app": app, "F": F, "rift_family": F, "MM": MM,
              "print": print, "report_progress": report_progress, "inputs": inputs}
        exec(str(body), ns)
    fdoc.Regenerate()
out["types"] = F.types(fdoc)
out["parameters"] = F.parameters(fdoc)
if do_flex:
    out["flex"] = F.flex(fdoc)   # its own transactions, always rolled back (R18)
    failed = dict((k, v) for k, v in out["flex"].items() if v != "ok")
    if failed:
        raise ValueError("the family does not flex: %s" % "; ".join("%s: %s" % (k, ", ".join(v)) for k, v in failed.items()))
if target_path:
    out["file"] = F.save_as(fdoc, target_path, overwrite=overwrite or target_path.lower() == str(path or "").strip().strip('"').lower())
if reload_it:
    already = [f for f in collect(Family) if f.Name == name]
    if already and family is None and not overwrite:
        raise ValueError("a family named '%s' is already in the model: pass overwrite=true to reload over it" % name)
    fam = F.load(fdoc, doc, overwrite=True, overwrite_parameters=overwrite_parameters, name=name)
    with tx("edit_family"):
        doc.Regenerate()
    out["id"] = iid(fam.Id)
    out["replaced"] = bool(already)
    out["loaded_types"] = sorted([name_of(doc.GetElement(s)) for s in fam.GetFamilySymbolIds()], key=str)
    symbols = list(fam.GetFamilySymbolIds())
    after = 0
    for sid in symbols:
        after += len(list(FilteredElementCollector(doc).OfClass(FamilyInstance).WherePasses(FamilyInstanceFilter(doc, sid))))
    out["instances"] = {"before": instances_before, "after": after}
result = out
