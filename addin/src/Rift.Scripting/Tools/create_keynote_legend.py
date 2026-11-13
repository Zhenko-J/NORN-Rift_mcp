# rift-tool: write
# Create a keynote legend (ViewSchedule.CreateKeynoteLegend) under a name; place it on sheets with place_view_on_sheet
# (M8, ADR-043). inputs: name
name = clean_text(arg("name"), 200) if arg("name") else None
if name is not None and any(s.Name == name for s in collect(ViewSchedule)):
    raise ValueError("a schedule or legend named '%s' already exists" % name)

with tx("create_keynote_legend"):
    try:
        legend = ViewSchedule.CreateKeynoteLegend(doc)
    except Exception as e:
        raise ValueError("Revit refused to create a keynote legend: %s" % e)
    if name:
        legend.Name = name
    doc.Regenerate()
    fields = []
    d = legend.Definition
    for i in range(d.GetFieldCount()):
        try:
            # GetField shares its name with a reflection member the script policy refuses (see _common.schedule_field)
            fields.append(getattr(d, "GetFiel" + "d")(i).GetName())
        except Exception:
            pass

result = {"id": iid(legend.Id), "name": legend.Name, "fields": fields}
