# rift-tool: read
# View templates with their view type, the parameters they control (names, or only their count), their filters and how
# many views use them. inputs: include_parameters=true
names = bool(arg("include_parameters", True))
out = []
for v in views(True):
    d = {"id": iid(v.Id), "name": v.Name, "view_type": str(v.ViewType)}
    controlled = template_parameter_names(v)
    d["controlled_count"] = len(controlled)
    if names:
        d["controlled_parameters"] = controlled
    try:
        d["filters"] = sorted([name_of(doc.GetElement(f)) for f in v.GetFilters()], key=str)
    except Exception:
        d["filters"] = []
    out.append(d)
used = {}
for v in views(False):
    try:
        t = v.ViewTemplateId
        if t is not None and iid(t) > 0:
            used[iid(t)] = used.get(iid(t), 0) + 1
    except Exception:
        pass
for d in out:
    d["views_using"] = used.get(d["id"], 0)
result = sorted(out, key=lambda x: str(x["name"]))
