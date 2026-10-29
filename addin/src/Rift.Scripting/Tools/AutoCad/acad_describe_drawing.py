# rift-tool: read
# What a drawing holds, in one answer (M6 criterion 1): units, layers with their number of objects, blocks with their
# insertions, external references with their state, layouts with their title blocks, and totals. Counts cover model
# space and the paper spaces of the layouts, not the contents of block definitions.
layer_counts = {}
block_counts = {}
space_counts = {"model": 0, "paper": 0}
classes = {}
for space, layout, ent in entities():
    space_counts[space] += 1
    layer_counts[ent.Layer] = layer_counts.get(ent.Layer, 0) + 1
    c = dxf(ent)
    classes[c] = classes.get(c, 0) + 1
    if isinstance(ent, BlockReference):
        name = block_name(ent)
        block_counts[name] = block_counts.get(name, 0) + 1

layers = []
for oid in layer_table():
    rec = get(oid)
    layers.append({"name": rec.Name, "objects": layer_counts.get(rec.Name, 0), "on": not rec.IsOff, "frozen": rec.IsFrozen,
                   "locked": rec.IsLocked})

blocks = []
xrefs = []
nested = set()
try:
    graph = db.GetHostDwgXrefGraph(False)
    for i in range(1, graph.NumNodes):
        node = graph.GetXrefNode(i)
        if node.IsNested:
            nested.add(node.Name)
except Exception:
    pass
for oid in block_table():
    btr = get(oid)
    if btr.IsLayout or btr.IsDependent:
        continue
    if btr.IsFromExternalReference:
        xrefs.append({"name": btr.Name, "path": btr.PathName, "status": str(btr.XrefStatus), "overlay": btr.IsFromOverlayReference,
                      "nested": btr.Name in nested, "inserts": block_counts.get(btr.Name, 0)})
        continue
    if btr.IsAnonymous:
        continue
    blocks.append({"name": btr.Name, "inserts": block_counts.get(btr.Name, 0), "attributes": btr.HasAttributeDefinitions,
                   "dynamic": btr.IsDynamicBlock})

layouts = []
for entry in get(db.LayoutDictionaryId):
    lay = get(entry.Value)
    tbs = []
    if not lay.ModelType:
        for eid in get(lay.BlockTableRecordId):
            ent = get(eid)
            if isinstance(ent, BlockReference) and ent.AttributeCollection.Count > 0:
                tbs.append(block_name(ent))
    layouts.append({"name": lay.LayoutName, "tab_order": lay.TabOrder, "model": lay.ModelType, "titleblocks": tbs})

name = doc.Name.replace("/", "\\").split("\\")[-1]
result = {
    "drawing": name,
    "units": {"insunits": str(db.Insunits), "measurement": str(db.Measurement), "lunits": int(db.Lunits), "luprec": int(db.Luprec)},
    "counts": {"layers": len(layers), "blocks": len(blocks), "xrefs": len(xrefs), "layouts": len([l for l in layouts if not l["model"]]),
               "objects_model": space_counts["model"], "objects_paper": space_counts["paper"], "by_class": classes},
    "layers": sorted(layers, key=lambda r: r["name"].upper()),
    "blocks": sorted(blocks, key=lambda r: r["name"].upper()),
    "xrefs": sorted(xrefs, key=lambda r: r["name"].upper()),
    "layouts": sorted(layouts, key=lambda r: r["tab_order"]),
}
