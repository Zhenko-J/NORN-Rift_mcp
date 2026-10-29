# rift-tool: read
# Entities filtered by layer (wildcards), DXF class (LINE, LWPOLYLINE, INSERT, TEXT, MTEXT, DIMENSION…), space
# (model, paper, all) and a window {min: [x, y], max: [x, y]} the extents must fall inside. At most `limit` rows.
layer = inputs.get("layer")
cls = (inputs.get("dxf_class") or "").upper()
space_filter = inputs.get("space") or "all"
if space_filter not in ("model", "paper", "all"):
    raise ValueError("space must be model, paper or all")
window = inputs.get("within")
limit = max(1, min(int(inputs.get("limit", 500)), 5000))
if window is not None:
    try:
        wx0, wy0 = float(window["min"][0]), float(window["min"][1])
        wx1, wy1 = float(window["max"][0]), float(window["max"][1])
    except Exception:
        raise ValueError("within must be {min: [x, y], max: [x, y]}")
rows = []
total = 0
for space, layout, ent in entities(space_filter):
    if not like(ent.Layer, layer):
        continue
    if cls and dxf(ent).upper() != cls:
        continue
    ext = extents(ent)
    if window is not None:
        if ext is None or ext["min"][0] < wx0 or ext["min"][1] < wy0 or ext["max"][0] > wx1 or ext["max"][1] > wy1:
            continue
    total += 1
    if len(rows) < limit:
        row = summary(space, layout, ent)
        row["extents"] = ext
        rows.append(row)
result = {"count": total, "returned": len(rows), "truncated": total > len(rows), "entities": rows}
