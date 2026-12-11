# rift-tool: write agent
# Create a loadable family from a family template (.rft), build it with `body` (IronPython run inside the family
# document, with rift_family as F), flex every type, save it (save_to, declared path only, never during a dry run; staged, moved to save_to only when the run
# is kept, ADR-050), load it under `name`
# into the model and place one instance on request (ADR-041). The family document is created during the run, so the run
# owns it and the guard closes it without saving. The body runs with the assistant's trust: in Heimdall the script
# policy applies to it.
# inputs: template (installed template name or .rft path), name, body (optional), save_to (folder or .rfa path),
# load=true, overwrite=false (replace a loaded family or an existing file), overwrite_parameters=false,
# place ({type, level, at_mm, view} or true), flex=true
import rift_family as F

app = doc.Application
template = str(arg("template", required=True)).strip()
name = str(arg("name", required=True)).strip()
body = arg("body")
save_to = arg("save_to")
load_it = bool(arg("load", True))
overwrite = bool(arg("overwrite", False))
overwrite_parameters = bool(arg("overwrite_parameters", False))
placement = arg("place")
do_flex = bool(arg("flex", True))
if not name or re.search(r'[\\/:*?"<>|{}\[\];`~]', name):
    raise ValueError("name must be a family name without \\ / : * ? \" < > | { } [ ] ; ` ~")
if arg("language", "python") != "python":
    raise ValueError("body is IronPython only for now")
existing = [f for f in collect(Family) if f.Name == name]
if existing and load_it and not overwrite:
    raise ValueError("a family named '%s' is already in the model: pass overwrite=true to reload over it, or another name" % name)

target_path = None
if save_to:
    s = str(save_to).strip().strip('"')
    target_path = s if s.lower().endswith(".rfa") else s.rstrip("\\/") + "\\" + name + ".rfa"

fdoc = F.new_family(app, template)
out = {"family": name, "template": F.template_path(app, template).split("\\")[-1], "family_document": fdoc.Title,
       "category": F.family_category(fdoc)}
with F.family_tx(fdoc, "create_family: build"):
    fm = fdoc.FamilyManager
    # A family needs a current type to take values; the body may create the real types, so the placeholder is
    # named after the family, renamed when the template's only type is blank, and dropped once other types exist.
    placeholder = None
    if fm.Types.Size == 0:
        placeholder = fm.NewType(name)
    elif fm.Types.Size == 1 and not fm.CurrentType.Name.strip():
        fm.RenameCurrentType(name)
    if body:
        ns = {"fdoc": fdoc, "doc": fdoc, "project": doc, "app": app, "F": F, "rift_family": F, "MM": MM,
              "print": print, "report_progress": report_progress, "inputs": inputs}
        exec(str(body), ns)
    if placeholder is not None and fm.Types.Size > 1 and any(t.Name == name for t in fm.Types):
        fm.CurrentType = placeholder
        fm.DeleteCurrentType()
    fdoc.Regenerate()
out["types"] = F.types(fdoc)
out["parameters"] = F.parameters(fdoc)
if do_flex:
    with F.family_tx(fdoc, "create_family: flex"):
        out["flex"] = F.flex(fdoc)
    failed = dict((k, v) for k, v in out["flex"].items() if v != "ok")
    if failed:
        raise ValueError("the family does not flex: %s" % "; ".join("%s: %s" % (k, ", ".join(v)) for k, v in failed.items()))
if target_path:
    out["file"] = F.save_as(fdoc, target_path, overwrite=overwrite)
if load_it:
    fam = F.load(fdoc, doc, overwrite=overwrite, overwrite_parameters=overwrite_parameters, name=name)
    with tx("create_family"):
        if fam.Name != name:
            fam.Name = name
    out["id"] = iid(fam.Id)
    out["replaced"] = bool(existing)
    out["loaded_types"] = sorted([name_of(doc.GetElement(s)) for s in fam.GetFamilySymbolIds()], key=str)
    if placement:
        p = placement if isinstance(placement, dict) else {}
        view = None
        if p.get("view"):
            view = find_one(views(), p.get("view"), "view")
        with tx("create_family"):
            inst = F.place(doc, fam, p.get("type"), p.get("level"), p.get("at_mm") or (0, 0, 0), view)
        out["placed"] = {"id": iid(inst.Id), "type": name_of(inst.Symbol), "bbox_mm": F.bbox_mm(inst)}
result = out
