# rift-tool: write
# Load a family (.rfa) into the model. A family already loaded is only reloaded with overwrite=true, keeping the
# parameter values of its types unless overwrite_parameters=true. inputs: path (absolute .rfa), overwrite=false,
# overwrite_parameters=false
path = str(arg("path", required=True)).strip().strip('"')
if not path.lower().endswith(".rfa"):
    raise ValueError("path must be a family file (.rfa)")
if not re.match(r"^([A-Za-z]:[\\/]|\\\\)", path):
    raise ValueError("path must be absolute")
overwrite = bool(arg("overwrite", False))
overwrite_parameters = bool(arg("overwrite_parameters", False))
stem = re.split(r"[\\/]", path)[-1][:-4]
before = [f for f in collect(Family) if f.Name == stem]


class _LoadOptions(IFamilyLoadOptions):
    def OnFamilyFound(self, familyInUse, overwriteParameterValues):
        overwriteParameterValues.Value = overwrite_parameters
        return overwrite

    def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
        source.Value = FamilySource.Family
        overwriteParameterValues.Value = overwrite_parameters
        return overwrite


with tx("load_family"):
    try:
        loaded, family = doc.LoadFamily(path, _LoadOptions())
    except Exception as e:
        raise ValueError("Revit could not load '%s': %s" % (path, e))
    if family is None and before:
        family = before[0]
d = {"path": path, "loaded": bool(loaded), "replaced": bool(loaded and before)}
if not loaded:
    d["reason"] = "already loaded (pass overwrite=true to reload it)" if before else "Revit did not load the family"
if family is not None:
    d.update({
        "id": iid(family.Id), "family": family.Name,
        "category": family.FamilyCategory.Name if family.FamilyCategory is not None else None,
        "types": sorted([name_of(doc.GetElement(s)) for s in family.GetFamilySymbolIds()], key=str),
    })
result = d
