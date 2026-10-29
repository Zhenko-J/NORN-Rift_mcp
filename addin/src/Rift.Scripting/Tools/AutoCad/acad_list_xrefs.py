# rift-tool: read
# External references: name, path saved in the drawing, status (Resolved, FileNotFound, Unloaded, Unreferenced…),
# attached or overlay, nested (referenced only from inside another reference) and number of insertions.
inserts = {}
for space, layout, ent in entities():
    if isinstance(ent, BlockReference):
        name = block_name(ent)
        inserts[name] = inserts.get(name, 0) + 1
nested = set()
try:
    graph = db.GetHostDwgXrefGraph(False)
    for i in range(1, graph.NumNodes):
        node = graph.GetXrefNode(i)
        if node.IsNested:
            nested.add(node.Name)
except Exception:
    graph = None
rows = []
for oid in block_table():
    btr = get(oid)
    if not btr.IsFromExternalReference:
        continue
    rows.append({
        "name": btr.Name,
        "handle": hexh(btr),
        "path": btr.PathName,
        "status": str(btr.XrefStatus),
        "overlay": btr.IsFromOverlayReference,
        "nested": btr.Name in nested,
        "inserts": inserts.get(btr.Name, 0),
    })
result = sorted(rows, key=lambda r: r["name"].upper())
