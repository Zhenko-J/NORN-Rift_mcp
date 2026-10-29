# rift-tool: read
# Layouts in tab order with their page setup (device, paper, scale) and their title blocks: the block references with
# attributes placed in each paper space, with the attribute values.
rows = []
layouts = get(db.LayoutDictionaryId)
for entry in layouts:
    lay = get(entry.Value)
    titleblocks = []
    objects = 0
    if not lay.ModelType:
        btr = get(lay.BlockTableRecordId)
        for eid in btr:
            ent = get(eid)
            objects += 1
            if isinstance(ent, BlockReference) and ent.AttributeCollection.Count > 0:
                titleblocks.append({"handle": hexh(ent), "block": block_name(ent), "layer": ent.Layer, "attributes": attributes(ent)})
    try:
        scale = str(lay.StdScaleType) if lay.UseStandardScale else "%s:%s" % (lay.CustomPrintScale.Numerator, lay.CustomPrintScale.Denominator)
    except Exception:
        scale = None
    rows.append({
        "name": lay.LayoutName,
        "tab_order": lay.TabOrder,
        "model": lay.ModelType,
        "device": lay.PlotConfigurationName,
        "paper": lay.CanonicalMediaName,
        "scale": scale,
        "objects": objects if not lay.ModelType else None,
        "titleblocks": titleblocks,
    })
result = sorted(rows, key=lambda r: r["tab_order"])
