# rift-tool: read
# The extents of the drawing in drawing units: those recorded in the drawing header (model space EXTMIN/EXTMAX and the
# current paper space, as last updated by AutoCAD) and those computed from the objects of each space, with the number
# of objects counted and the units.
# inputs: (none)
computed = {}
counted = {}
for space, layout, ent in entities("all"):
    try:
        e = ent.GeometricExtents
    except Exception:
        continue
    key = layout
    counted[key] = counted.get(key, 0) + 1
    box = computed.get(key)
    if box is None:
        computed[key] = [e.MinPoint.X, e.MinPoint.Y, e.MinPoint.Z, e.MaxPoint.X, e.MaxPoint.Y, e.MaxPoint.Z]
    else:
        box[0] = min(box[0], e.MinPoint.X)
        box[1] = min(box[1], e.MinPoint.Y)
        box[2] = min(box[2], e.MinPoint.Z)
        box[3] = max(box[3], e.MaxPoint.X)
        box[4] = max(box[4], e.MaxPoint.Y)
        box[5] = max(box[5], e.MaxPoint.Z)
by_layout = []
for name in sorted(computed):
    b = computed[name]
    by_layout.append({"layout": name, "objects": counted[name], "min": [round(v, 6) for v in b[0:3]],
                      "max": [round(v, 6) for v in b[3:6]], "size": [round(b[3] - b[0], 6), round(b[4] - b[1], 6)]})
result = {
    "units": str(db.Insunits),
    "header": {"model": {"min": xyz(db.Extmin), "max": xyz(db.Extmax)}, "paper": {"min": xyz(db.Pextmin), "max": xyz(db.Pextmax)}},
    "computed": by_layout,
}
