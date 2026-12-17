# rift-tool: write
# Add a calculated column to a schedule (M8, ADR-043): a combined parameter (several parameters in one column, with
# prefix, suffix and separator; the last part has no separator unless one is given). Revit's API cannot create a
# calculated value: kinds formula (no formula setter) and percentage (Revit refuses the field type) are refused first,
# before the schedule is even looked up, as an API limit (kind api_limit) with what to do instead.
# inputs: schedule, kind=percentage|combined|formula, heading, percentage_of (field), percentage_by (field), parts
# [{parameter (a schedulable field name), prefix, suffix, separator}], index (column position, default: last)
KINDS = ("percentage", "combined", "formula")
kind = arg("kind", required=True)
if kind not in KINDS:
    raise bad_argument("kind must be one of %s, not %r" % (", ".join(KINDS), kind), "kind")
if kind == "formula":
    raise api_limit("Revit's API cannot write a schedule formula (a calculated field's formula has no setter)",
                    "add it in Revit (Schedule Properties > Fields > Calculated Value), or compute the value into a "
                    "parameter (a global parameter with a formula, set_global_parameter) and add that field")
if kind == "percentage":
    # Revit answers "fieldType is not a schedulable field type" to InsertField(ScheduleFieldType.Percentage, ...): a
    # percentage is a calculated value, which the API cannot create.
    raise api_limit("Revit's API cannot create a percentage column (it is a calculated value; Revit refuses the field "
                    "type)", "add it in Revit (Schedule Properties > Fields > Calculated Value > Percentage), or add "
                    "the field itself with add_schedule_field")
vs = schedule(arg("schedule", required=True))
defn = vs.Definition
heading = clean_text(arg("heading"), 250) if arg("heading") else None
index = arg("index")
count = defn.GetFieldCount()
if index is not None and not (0 <= int(index) <= count):
    raise ValueError("index must be between 0 and %d" % count)
parts = arg("parts", required=True)
available = {}
for sf in defn.GetSchedulableFields():
    available.setdefault(sf.GetName(doc), sf)


def combined_part(part, last):
    """One part of a combined parameter (a description object, not an element of the model). The separator goes after
    the part: the last part has none unless one is given (Revit's default ' / ' would trail every value)."""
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
    default_separator = "" if last else " / "
    d.Separator = clean_text(part.get("separator") if part.get("separator") is not None else default_separator, 20)
    return d


if not parts:
    raise ValueError("parts lists at least one parameter")
data = List[TableCellCombinedParameterData]()
for i, part in enumerate(parts):
    data.Add(combined_part(part, i == len(parts) - 1))
if not defn.IsValidCombinedParameters(data):
    raise ValueError("Revit refuses this combination of parameters (each must be schedulable on this schedule)")

with tx("add_schedule_calculated_field"):
    at = int(index) if index is not None else defn.GetFieldCount()
    f = defn.InsertCombinedParameterField(data, heading or "Combined", at)
    if heading:
        f.ColumnHeading = heading

result = {"schedule": vs.Name, "kind": kind, "field": f.GetName(), "heading": f.ColumnHeading, "index": f.FieldIndex,
          "percentage_of": None, "percentage_by": None}
