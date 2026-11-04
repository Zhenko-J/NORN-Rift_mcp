# rift-tool: write
# Create a loadable family from a family template (.rft) and load it into the model (ADR-041). The family document is
# created during the run, so the run owns it and the guard closes it without saving. Tranche 1 of family authoring: the
# family gets one type and no geometry; body and save_to are not available yet.
# inputs: template (name of an installed template without .rft, or the absolute path of a .rft), name (family name)
import System.IO as IO

ref = str(arg("template", required=True)).strip().strip('"')
name = str(arg("name", required=True)).strip()
if arg("body") or arg("save_to"):
    raise ValueError("body and save_to are not available yet in create_family: it creates and loads an empty family")
if not name or re.search(r'[\\/:*?"<>|{}\[\];`~]', name):
    raise ValueError("name must be a family name without \\ / : * ? \" < > | { } [ ] ; ` ~")
if any(f.Name == name for f in collect(Family)):
    raise ValueError("a family named '%s' is already in the model: choose another name" % name)


def _template_path(ref):
    if re.match(r"^([A-Za-z]:[\\/]|\\\\)", ref):
        if not ref.lower().endswith(".rft") or not IO.File.Exists(ref):
            raise ValueError("template must be an existing family template file (.rft)")
        return ref
    root = doc.Application.FamilyTemplatePath
    found = []
    if root and IO.Directory.Exists(root):
        found = list(IO.Directory.GetFiles(root, "*.rft", IO.SearchOption.AllDirectories))
    stem = ref[:-4] if ref.lower().endswith(".rft") else ref
    hits = [p for p in found if IO.Path.GetFileNameWithoutExtension(p).lower() == stem.lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        names = sorted(set(IO.Path.GetFileNameWithoutExtension(p) for p in found), key=str)
        raise ValueError("no family template named '%s' in the family template folder of Revit; installed: %s"
                         % (ref, ", ".join(names[:80]) or "none"))
    raise ValueError("several family templates are named '%s': pass the path of one of them: %s" % (ref, ", ".join(hits[:10])))


class _NoOverwrite(IFamilyLoadOptions):
    # A family of the model is never reloaded over by a new one.
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = False
        return False

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        overwriteParameterValues.Value = False
        return False


path = _template_path(ref)
before = set(iid(f.Id) for f in collect(Family))
fdoc = doc.Application.NewFamilyDocument(path)
if fdoc is None:
    raise ValueError("Revit could not create a family from the template '%s'" % IO.Path.GetFileName(path))
ft = Transaction(fdoc, "rift: family type")
ft.Start()
try:
    fm = fdoc.FamilyManager
    if not any(t.Name == name for t in fm.Types):
        fm.NewType(name)
    ft.Commit()
except Exception:
    if ft.HasStarted() and not ft.HasEnded():
        ft.RollBack()
    raise
family = fdoc.LoadFamily(doc, _NoOverwrite())
if family is None or iid(family.Id) in before:
    raise ValueError("Revit matched the new family with one already in the model ('%s'): nothing was loaded" % fdoc.Title)
with tx("create_family"):
    family.Name = name
result = {
    "family": family.Name,
    "id": iid(family.Id),
    "category": family.FamilyCategory.Name if family.FamilyCategory is not None else None,
    "template": IO.Path.GetFileName(path),
    "types": sorted([name_of(doc.GetElement(s)) for s in family.GetFamilySymbolIds()], key=str),
    "family_document": fdoc.Title,
}
