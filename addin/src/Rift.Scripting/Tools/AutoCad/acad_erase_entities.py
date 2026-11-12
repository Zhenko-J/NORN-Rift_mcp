# rift-tool: write deletes
# Erases objects given by handle (drawing objects only; layers and styles go through acad_purge). Objects on locked
# layers are refused. A dry run lists what would be erased; Heimdall asks the user before keeping. One undo entry.
# inputs: handles
ids = handles_arg("handles")
targets = [writable(oid) for oid in ids]

erased = []
by_class = {}
for ent in targets:
    row = {"handle": hexh(ent), "class": dxf(ent), "layer": ent.Layer}
    ent.Erase()
    erased.append(row)
    by_class[row["class"]] = by_class.get(row["class"], 0) + 1
result = {"erased": erased[:500], "count": len(erased), "by_class": by_class, "truncated": len(erased) > 500}
