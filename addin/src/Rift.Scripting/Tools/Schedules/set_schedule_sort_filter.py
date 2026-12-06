# rift-tool: write
# Sorting/grouping, filters and itemization of a schedule. A list given replaces the current one (an empty list clears
# it), a list left out keeps it. Fields are the schedule's own (by name or column heading, hidden ones included).
# inputs: schedule, sort [{field, order=ascending|descending, header, footer, blank_line}],
# filters [{field, operator, value, unit}], itemized
vs = schedule(arg("schedule", required=True))
defn = vs.Definition

OPERATORS = {
    "equals": "Equal", "not_equals": "NotEqual", "greater": "GreaterThan", "greater_or_equal": "GreaterThanOrEqual",
    "less": "LessThan", "less_or_equal": "LessThanOrEqual", "contains": "Contains", "not_contains": "NotContains",
    "begins_with": "BeginsWith", "not_begins_with": "NotBeginsWith", "ends_with": "EndsWith",
    "not_ends_with": "NotEndsWith", "has_value": "HasValue", "has_no_value": "HasNoValue",
}


def spec(f):
    try:
        return f.GetSpecTypeId()
    except Exception:
        return None


def filter_value(f, value, unit):
    """Text as is; lengths in mm (unit raw: internal feet); other numbers in the project's display units."""
    if isinstance(value, bool):
        return 1 if value else 0
    s = spec(f)
    try:
        if s is not None and s == SpecTypeId.String.Text:
            return str(value)
    except Exception:
        pass
    if isinstance(value, str) or unit in ("raw", "integer"):
        return value
    if s is not None and s == SpecTypeId.Length:
        return float(value) / MM
    if isinstance(value, int) and (s is None or not UnitUtils.IsMeasurableSpec(s)):
        return value
    try:
        return UnitUtils.ConvertToInternalUnits(float(value), doc.GetUnits().GetFormatOptions(s).GetUnitTypeId())
    except Exception:
        return float(value)


def describe():
    sorts = []
    for i in range(defn.GetSortGroupFieldCount()):
        g = defn.GetSortGroupField(i)
        sorts.append({"field": defn.GetField(g.FieldId).GetName(), "order": str(g.SortOrder)})
    flts = []
    for i in range(defn.GetFilterCount()):
        flt = defn.GetFilter(i)
        flts.append({"field": defn.GetField(flt.FieldId).GetName(), "type": str(flt.FilterType)})
    return {"sort": sorts, "filters": flts, "itemized": defn.IsItemized}


sort_items = arg("sort")
new_sorts = None
if sort_items is not None:
    new_sorts = []
    for item in sort_items:
        order = str(item.get("order", "ascending")).lower()
        if order not in ("ascending", "descending"):
            raise ValueError("sort order must be ascending or descending, not %r" % order)
        g = ScheduleSortGroupField(schedule_field(vs, item.get("field")).FieldId, ScheduleSortOrder.Ascending if order == "ascending" else ScheduleSortOrder.Descending)
        g.ShowHeader = bool(item.get("header", False))
        g.ShowFooter = bool(item.get("footer", False))
        g.ShowBlankLine = bool(item.get("blank_line", False))
        new_sorts.append(g)

filter_items = arg("filters")
new_filters = None
if filter_items is not None:
    new_filters = []
    for item in filter_items:
        op = str(item.get("operator", "equals"))
        if op not in OPERATORS:
            raise ValueError("unknown filter operator %r (%s)" % (op, ", ".join(sorted(OPERATORS))))
        f = schedule_field(vs, item.get("field"))
        ftype = getattr(ScheduleFilterType, OPERATORS[op])
        if op in ("has_value", "has_no_value"):
            new_filters.append(ScheduleFilter(f.FieldId, ftype))
        elif item.get("value") is None:
            raise ValueError("filter on '%s' needs a value" % f.GetName())
        else:
            new_filters.append(ScheduleFilter(f.FieldId, ftype, filter_value(f, item.get("value"), item.get("unit"))))

itemized = arg("itemized")
if new_sorts is None and new_filters is None and itemized is None:
    raise ValueError("nothing to change: pass sort, filters or itemized")
previous = describe()
with tx("set_schedule_sort_filter"):
    if new_sorts is not None:
        defn.ClearSortGroupFields()
        for g in new_sorts:
            defn.AddSortGroupField(g)
    if new_filters is not None:
        defn.ClearFilters()
        for flt in new_filters:
            defn.AddFilter(flt)
    if itemized is not None:
        defn.IsItemized = bool(itemized)
result = {"schedule": vs.Name, "previous": previous, "now": describe()}
