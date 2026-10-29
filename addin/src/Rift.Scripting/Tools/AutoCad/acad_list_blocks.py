# rift-tool: read
# Block definitions with their attribute definitions and their insertions in model space and paper spaces.
# External references are listed by acad_list_xrefs; anonymous blocks (*U…, *D…) only with include_anonymous.
pattern = inputs.get("name_like")
anonymous = bool(inputs.get("include_anonymous", False))
inserts = {}
for space, layout, ent in entities():
    if isinstance(ent, BlockReference):
        name = block_name(ent)
        per = inserts.setdefault(name, {"model": 0, "paper": 0})
        per[space] += 1
rows = []
for oid in block_table():
    btr = get(oid)
    if btr.IsLayout or btr.IsFromExternalReference or btr.IsDependent:
        continue
    if btr.IsAnonymous and not anonymous:
        continue
    if not like(btr.Name, pattern):
        continue
    attdefs = []
    if btr.HasAttributeDefinitions:
        for eid in btr:
            o = get(eid)
            if isinstance(o, AttributeDefinition):
                attdefs.append({"tag": o.Tag, "prompt": o.Prompt, "constant": o.Constant})
    per = inserts.get(btr.Name, {"model": 0, "paper": 0})
    rows.append({
        "name": btr.Name,
        "handle": hexh(btr),
        "dynamic": btr.IsDynamicBlock,
        "anonymous": btr.IsAnonymous,
        "attributes": attdefs,
        "inserts": per["model"] + per["paper"],
        "inserts_model": per["model"],
        "inserts_paper": per["paper"],
    })
result = sorted(rows, key=lambda r: r["name"].upper())
