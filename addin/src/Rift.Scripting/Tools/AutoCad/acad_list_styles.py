# rift-tool: read
# One kind of drawing resource: text styles (font, height, width factor), dimension styles (scale, text height, arrow size,
# decimals), linetypes (description, pattern length) or page setups (named page setups and each layout's own settings:
# plotter, paper, plot style table). The current one is flagged.
# inputs: kind, name_like, limit, offset
kind = arg("kind", required=True)
pattern = arg("name_like")
rows = []
if kind == "text_styles":
    current = db.Textstyle
    for oid in get(db.TextStyleTableId):
        rec = get(oid)
        if like(rec.Name, pattern):
            rows.append({"name": rec.Name, "handle": hexh(rec), "font": rec.FileName, "big_font": rec.BigFontFileName,
                         "height": round(rec.TextSize, 6), "width_factor": round(rec.XScale, 6),
                         "oblique": round(math.degrees(rec.ObliquingAngle), 6), "shape_file": rec.IsShapeFile,
                         "current": oid == current})
elif kind == "dim_styles":
    current = db.Dimstyle
    for oid in get(db.DimStyleTableId):
        rec = get(oid)
        if like(rec.Name, pattern):
            try:
                text_style = get(rec.Dimtxsty).Name
            except Exception:
                text_style = None
            rows.append({"name": rec.Name, "handle": hexh(rec), "scale": round(rec.Dimscale, 6), "text_height": round(rec.Dimtxt, 6),
                         "arrow_size": round(rec.Dimasz, 6), "decimals": int(rec.Dimdec), "text_style": text_style,
                         "current": oid == current})
elif kind == "linetypes":
    for oid in get(db.LinetypeTableId):
        rec = get(oid)
        if like(rec.Name, pattern):
            rows.append({"name": rec.Name, "handle": hexh(rec), "description": rec.AsciiDescription,
                         "pattern_length": round(rec.PatternLength, 6), "dashes": rec.NumDashes})
elif kind == "page_setups":
    for entry in get(db.PlotSettingsDictionaryId):
        ps = get(entry.Value)
        if like(ps.PlotSettingsName, pattern):
            rows.append({"name": ps.PlotSettingsName, "handle": hexh(ps), "layout": None, "model": ps.ModelType,
                         "plotter": ps.PlotConfigurationName, "paper": ps.CanonicalMediaName,
                         "plot_style_table": ps.CurrentStyleSheet, "rotation": str(ps.PlotRotation)})
    for entry in get(db.LayoutDictionaryId):
        lay = get(entry.Value)
        if like(lay.LayoutName, pattern):
            rows.append({"name": lay.PlotSettingsName or None, "handle": hexh(lay), "layout": lay.LayoutName, "model": lay.ModelType,
                         "plotter": lay.PlotConfigurationName, "paper": lay.CanonicalMediaName,
                         "plot_style_table": lay.CurrentStyleSheet, "rotation": str(lay.PlotRotation)})
else:
    raise ValueError("kind must be text_styles, dim_styles, linetypes or page_setups")
result = page(rows, key=lambda r: ((r.get("layout") or ""), (r.get("name") or "").upper()), order="name", name="items")
result["kind"] = kind
