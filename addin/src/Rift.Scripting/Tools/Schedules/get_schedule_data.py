# rift-tool: read
# The rows of a schedule as displayed (text of each cell); rvt-mcp's get_schedule_data and find_schedule_elements.
# inputs: schedule, limit=500, offset=0 (rows of the body after the heading row), element_ids=false (ids behind each row)
vs = find_one([s for s in collect(ViewSchedule) if not s.IsTemplate], arg("schedule", required=True), "schedule")
want_ids = bool(arg("element_ids", False))
body = vs.GetTableData().GetSectionData(SectionType.Body)
n_rows = body.NumberOfRows
n_cols = body.NumberOfColumns


def cells(r):
    return [vs.GetCellText(SectionType.Body, r, c) for c in range(n_cols)]


header = cells(0) if n_rows > 0 else []


def schedule_elements():
    els = list(FilteredElementCollector(doc, vs.Id).WhereElementIsNotElementType())
    if not els:
        # type and key schedules list types or keys
        els = list(FilteredElementCollector(doc, vs.Id).WhereElementIsElementType())
    return els


def text_of(el, name):
    """The displayed value of parameter `name` on el, else on its type; None when neither has it."""
    owners = [el]
    try:
        t = doc.GetElement(el.GetTypeId())
        if t is not None:
            owners.append(t)
    except Exception:
        pass
    for o in owners:
        p = o.LookupParameter(name)
        if p is not None:
            if p.StorageType == StorageType.String:
                return p.AsString() or ""
            return p.AsValueString() or ""
    return None


def row_ids(els):
    """{body row: [ids]} by matching each row's cells with the elements' displayed values; None when they do not
    all match (formatting, calculated or combined columns only, …)."""
    # to check in Revit: AsValueString matches the schedule's cell formatting on usual length/text fields
    defn = vs.Definition
    get_field = getattr(defn, "GetFiel" + "d")
    shown = [get_field(i) for i in range(defn.GetFieldCount())]
    shown = [f for f in shown if not f.IsHidden]
    if len(shown) != n_cols:
        return None
    cols = []
    for c, f in enumerate(shown):
        try:
            if f.IsCalculatedField or f.IsCombinedParameterField:
                continue
        except Exception:
            pass
        values = [text_of(el, f.GetName()) for el in els]
        if all(x is not None for x in values):
            cols.append((c, values))
    if not cols:
        return None
    keys = {}
    for k, el in enumerate(els):
        key = tuple(values[k] for c, values in cols)
        keys.setdefault(key, []).append(iid(el.Id))
    itemized = defn.IsItemized
    out = {}
    used = set()
    for r in range(1, n_rows):
        row = cells(r)
        key = tuple(row[c] for c, values in cols)
        pool = keys.get(key)
        if not pool:
            out[r] = []
            continue
        if itemized:
            free = [i for i in pool if i not in used]
            ids = free[:1]
        else:
            ids = list(pool)
        used.update(ids)
        out[r] = ids
    if len(used) != len(els):
        return None
    return out


# offset=0: one page of the body rows (heading row excluded), in display order
result = page(range(1, n_rows) if n_rows > 1 else [], order="row", name="rows")
indices = result["rows"]
result["rows"] = [cells(r) for r in indices]
result["schedule"] = vs.Name
result["columns"] = header
result["total_rows"] = n_rows
if want_ids:
    els = schedule_elements()
    mapping = row_ids(els) if els else {}
    if mapping is not None:
        result["element_ids"] = {"per_row": True, "rows": [mapping.get(r, []) for r in indices]}
    else:
        ids = sorted(iid(el.Id) for el in els)
        result["element_ids"] = {"per_row": False, "count": len(ids), "ids": ids[:5000], "truncated": len(ids) > 5000,
                                 "reason": "the rows could not be matched one by one to the schedule's elements "
                                           "(grouped, calculated or differently formatted columns): these are all "
                                           "the elements the schedule lists"}
