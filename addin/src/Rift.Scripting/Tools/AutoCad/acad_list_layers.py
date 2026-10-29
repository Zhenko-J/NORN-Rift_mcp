# rift-tool: read
# Layers with colour, linetype, lineweight, states and the number of objects on each (model and paper spaces).
pattern = inputs.get("name_like")
counts = {}
for space, layout, ent in entities():
    counts[ent.Layer] = counts.get(ent.Layer, 0) + 1
rows = []
for oid in layer_table():
    rec = get(oid)
    if not like(rec.Name, pattern):
        continue
    try:
        linetype = get(rec.LinetypeObjectId).Name
    except Exception:
        linetype = None
    rows.append({
        "name": rec.Name,
        "handle": hexh(rec),
        "color": color_of(rec.Color),
        "linetype": linetype,
        "lineweight": str(rec.LineWeight),
        "on": not rec.IsOff,
        "frozen": rec.IsFrozen,
        "locked": rec.IsLocked,
        "plottable": rec.IsPlottable,
        "objects": counts.get(rec.Name, 0),
    })
result = sorted(rows, key=lambda r: r["name"].upper())
