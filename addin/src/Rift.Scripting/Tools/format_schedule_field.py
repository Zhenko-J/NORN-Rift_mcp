# rift-tool: write
# Formatting of schedule columns: heading, hidden, alignment, width, totals, rounding. Only the keys given change.
# inputs: schedule, fields [{field, heading, hidden, alignment=left|center|right, width_mm,
# display=standard|totals|min|max|min_max, accuracy}]
vs = schedule(arg("schedule", required=True))
ALIGN = {"left": "Left", "center": "Center", "right": "Right"}
DISPLAY = {"standard": "Standard", "totals": "Totals", "min": "Min", "max": "Max", "min_max": "MinMax"}
plan = []
for item in arg("fields", required=True):
    f = schedule_field(vs, item.get("field"))
    align = item.get("alignment")
    if align is not None and align not in ALIGN:
        raise ValueError("alignment must be left, center or right, not %r" % align)
    display = item.get("display")
    if display is not None and display not in DISPLAY:
        raise ValueError("display must be one of %s, not %r" % (", ".join(sorted(DISPLAY)), display))
    if display == "totals" and not f.CanTotal():
        raise ValueError("field '%s' cannot be totalled" % f.GetName())
    if display in ("min", "max", "min_max") and not f.CanDisplayMinMax():
        raise ValueError("field '%s' cannot show a minimum or maximum" % f.GetName())
    plan.append((f, item))

changed = []
with tx("format_schedule_field"):
    for f, item in plan:
        done = []
        if item.get("heading") is not None:
            f.ColumnHeading = str(item["heading"])
            done.append("heading")
        if item.get("hidden") is not None:
            f.IsHidden = bool(item["hidden"])
            done.append("hidden")
        if item.get("alignment") is not None:
            f.HorizontalAlignment = getattr(ScheduleHorizontalAlignment, ALIGN[item["alignment"]])
            done.append("alignment")
        if item.get("width_mm") is not None:
            f.GridColumnWidth = float(item["width_mm"]) / MM
            done.append("width_mm")
        if item.get("display") is not None:
            f.DisplayType = getattr(ScheduleFieldDisplayType, DISPLAY[item["display"]])
            done.append("display")
        if item.get("accuracy") is not None:
            s = f.GetSpecTypeId()
            if not UnitUtils.IsMeasurableSpec(s):
                raise ValueError("field '%s' has no unit to round" % f.GetName())
            fo = FormatOptions(doc.GetUnits().GetFormatOptions(s).GetUnitTypeId())
            try:
                fo.Accuracy = float(item["accuracy"])
                f.SetFormatOptions(fo)
            except Exception as e:
                raise ValueError("accuracy %r refused for '%s': %s" % (item["accuracy"], f.GetName(), e))
            done.append("accuracy")
        changed.append({"field": f.GetName(), "heading": f.ColumnHeading, "changed": done})
result = {"schedule": vs.Name, "fields": changed}
