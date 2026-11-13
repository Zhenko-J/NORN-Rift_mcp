# rift-tool: write
# Add a calculated column to a schedule (M8, ADR-043): a percentage of a field (optionally by a grouping field), or a
# combined parameter (several parameters in one column, with prefix, suffix and separator). Revit's API cannot write a
# formula into a schedule field (ScheduleField has no formula setter): kind formula is refused with what to do instead.
# inputs: schedule, kind=percentage|combined|formula, heading, percentage_of (field), percentage_by (field), parts
# [{parameter (a schedulable field name), prefix, suffix, separator}], index (column position, default: last)
KINDS = ("percentage", "combined", "formula")
vs = schedule(arg("schedule", required=True))
defn = vs.Definition
kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be one of %s, not %r" % (", ".join(KINDS), kind))
if kind == "formula":
    raise ValueError("Revit's API cannot write a schedule formula (a calculated field's formula has no setter): add it in "
                     "Revit (Schedule Properties > Fields > Calculated Value), or compute the value into a parameter "
                     "(a global parameter with a formula, set_global_parameter) and add that field")
heading = clean_text(arg("heading"), 250) if arg("heading") else None
index = arg("index")
count = defn.GetFieldCount()
if index is not None and not (0 <= int(index) <= count):
    raise ValueError("index must be between 0 and %d" % count)
of_field = by_field = None
data = None
if kind == "percentage":
    of_field = schedule_field(vs, arg("percentage_of", required=True))
    if not of_field.CanTotal():
        raise ValueError("field '%s' is not numeric: a percentage needs a field Revit can total" % of_field.GetName())
    if arg("percentage_by"):
        by_field = schedule_field(vs, arg("percentage_by"))
else:
    parts = arg("parts", required=True)
    available = {}
    for sf in defn.GetSchedulableFields():
        available.setdefault(sf.GetName(doc), sf)
    def combined_part(part):
        """One part of a combined parameter (a description object, not an element of the model)."""
        if not isinstance(part, dict) or not part.get("parameter"):
            raise ValueError("each part is {parameter, prefix, suffix, separator}, not %r" % (part,))
        sf = available.get(part["parameter"])
        if sf is None:
            raise ValueError("parameter '%s' is not schedulable here (get_schedulable_fields)" % part["parameter"])
        d = TableCellCombinedParameterData.Create()
        d.ParamId = sf.ParameterId
        d.CategoryId = defn.CategoryId
        d.Prefix = clean_text(part.get("prefix") or "", 100)
        d.Suffix = clean_text(part.get("suffix") or "", 100)
        d.Separator = clean_text(part.get("separator") if part.get("separator") is not None else " / ", 20)
        return d

    data = List[TableCellCombinedParameterData]()
    for part in parts:
        data.Add(combined_part(part))
    if data.Count < 1:
        raise ValueError("parts lists at least one parameter")
    if not defn.IsValidCombinedParameters(data):
        raise ValueError("Revit refuses this combination of parameters (each must be schedulable on this schedule)")

with tx("add_schedule_calculated_field"):
    at = int(index) if index is not None else defn.GetFieldCount()
    if kind == "percentage":
        f = defn.InsertField(ScheduleFieldType.Percentage, at)
        f.PercentageOf = of_field.FieldId
        if by_field is not None:
            f.PercentageBy = by_field.FieldId
    else:
        f = defn.InsertCombinedParameterField(data, heading or "Combined", at)
    if heading:
        f.ColumnHeading = heading

result = {"schedule": vs.Name, "kind": kind, "field": f.GetName(), "heading": f.ColumnHeading, "index": f.FieldIndex,
          "percentage_of": of_field.GetName() if of_field is not None else None,
          "percentage_by": by_field.GetName() if by_field is not None else None}
