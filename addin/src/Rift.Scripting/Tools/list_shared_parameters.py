# rift-tool: read
# Shared parameters present in the model (project parameters and those embedded in loaded families), unique by GUID;
# or (source=file) the definitions of the shared parameter file Revit is set to, read only (rvt-mcp's
# list_shared_parameters and export_shared_parameter_file). inputs: source=model|file, group (file), contains, limit, offset
source = str(arg("source", "model") or "model")
if source not in ("model", "file"):
    raise ValueError("source must be 'model' or 'file', not %r" % source)
group_ref = arg("group")
contains = arg("contains")


def keep(name):
    return contains is None or contains == "" or str(contains).lower() in str(name or "").lower()


if source == "model":
    seen = {}
    for spe in collect(SharedParameterElement):
        try:
            d = spe.GetDefinition()
            g = str(spe.GuidValue)
            if g in seen:
                continue
            item = {"id": iid(spe.Id), "name": d.Name, "guid": g}
            try:
                item["data_type"] = LabelUtils.GetLabelForSpec(d.GetDataType())
                item["data_type_id"] = d.GetDataType().TypeId
            except Exception:
                pass
            try:
                item["group"] = LabelUtils.GetLabelForGroup(d.GetGroupTypeId())
            except Exception:
                pass
            seen[g] = item
        except Exception:
            pass
    rows = [x for x in seen.values() if keep(x["name"])]
    result = page(rows, key=lambda x: (str(x["name"]).lower(), x["guid"]), order="name", name="parameters")
    result["source"] = "model"
else:
    df = app.OpenSharedParameterFile()
    if df is None:
        raise ValueError("no shared parameter file is configured (or the file is missing or empty): set one in "
                         "Manage > Shared Parameters")
    groups = list(df.Groups)
    if group_ref is not None and group_ref != "":
        groups = [g for g in groups if g.Name == str(group_ref)] or \
                 [g for g in groups if g.Name.lower() == str(group_ref).lower()]
        if not groups:
            raise ValueError("group '%s' is not in the shared parameter file" % group_ref)
    rows = []
    for grp in groups:
        for d in grp.Definitions:
            try:
                if not keep(d.Name):
                    continue
                item = {"name": d.Name, "guid": str(d.GUID), "group": grp.Name}
                try:
                    item["data_type_id"] = d.GetDataType().TypeId
                    item["data_type"] = LabelUtils.GetLabelForSpec(d.GetDataType())
                except Exception:
                    pass
                for key, member in (("visible", "Visible"), ("description", "Description"),
                                    ("user_modifiable", "UserModifiable"), ("hide_when_no_value", "HideWhenNoValue")):
                    try:
                        item[key] = getattr(d, member)
                    except Exception:
                        pass
                rows.append(item)
            except Exception:
                pass
    result = page(rows, key=lambda x: (str(x["group"]).lower(), str(x["name"]).lower(), x["guid"]), order="group,name",
                  name="parameters")
    result["source"] = "file"
    result["groups"] = sorted(g.Name for g in df.Groups)
    try:
        result["file"] = df.Filename
    except Exception:
        result["file"] = None
