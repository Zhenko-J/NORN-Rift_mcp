# rift-tool: write
# Fill and use a key schedule (M8, ADR-043): add key rows with their values, change the values of existing rows, or
# give elements a key (their key parameter then drives the key's values). Rows are found by their Key Name.
# inputs: schedule, operation=add_rows|set_rows|assign, rows [{key, values {parameter: value}}] (add_rows, set_rows),
# elements [ids] and key (assign; key null clears it)
OPERATIONS = ("add_rows", "set_rows", "assign")
vs = schedule(arg("schedule", required=True))
if not vs.Definition.IsKeySchedule:
    raise ValueError("schedule '%s' is not a key schedule (create_special_schedule kind key makes one)" % vs.Name)
operation = arg("operation", required=True)
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s, not %r" % (", ".join(OPERATIONS), operation))
rows_in = arg("rows") or []
element_refs = arg("elements") or []
key_ref = arg("key")


def key_rows():
    found = []
    for el in FilteredElementCollector(doc, vs.Id).WhereElementIsNotElementType():
        if iid(el.OwnerViewId) == iid(vs.Id) and el.get_Parameter(BuiltInParameter.REF_TABLE_ELEM_NAME) is not None:
            found.append(el)
    return found


def key_name(el):
    p = el.get_Parameter(BuiltInParameter.REF_TABLE_ELEM_NAME)
    return p.AsString() if p is not None else None


existing = dict((key_name(r), r) for r in key_rows())
plans = []
if operation in ("add_rows", "set_rows"):
    if not rows_in:
        raise bad_argument("rows is required: [{key, values {parameter: value}}]")
    for item in rows_in:
        if not isinstance(item, dict) or not item.get("key"):
            raise ValueError("each row is {key, values}, not %r" % (item,))
        key = clean_text(item["key"], 250)
        values = item.get("values") or {}
        if not isinstance(values, dict):
            raise ValueError("values of key '%s' is an object {parameter: value}" % key)
        clean = dict((k, clean_text(v, 2000) if isinstance(v, str) else v) for k, v in values.items())
        if operation == "add_rows" and key in existing:
            raise ValueError("key '%s' already exists in '%s' (use set_rows)" % (key, vs.Name))
        if operation == "set_rows" and key not in existing:
            raise ValueError("key '%s' is not in '%s' (use add_rows)" % (key, vs.Name))
        plans.append((key, clean))
    if operation == "add_rows" and len(set(k for k, _ in plans)) != len(plans):
        raise ValueError("a key is given twice")
else:
    if not element_refs:
        raise bad_argument("elements is required for assign")
    targets = [element(r) for r in element_refs]
    key_el = None
    if key_ref is not None and key_ref != "":
        key_el = existing.get(str(key_ref)) or (element(key_ref) if is_id(key_ref) else None)
        if key_el is None:
            raise ValueError("key '%s' is not a row of '%s'" % (key_ref, vs.Name))
    pname = vs.KeyScheduleParameterName
    for el in targets:
        p = el.LookupParameter(pname)
        if p is None:
            raise ValueError("element %d has no parameter '%s' (not of the schedule's category)" % (iid(el.Id), pname))
        plans.append((el, p))

body = vs.GetTableData().GetSectionData(SectionType.Body)
changed = []
with tx("edit_key_schedule"):
    if operation == "add_rows":
        for key, values in plans:
            before = set(iid(r.Id) for r in key_rows())
            index = body.LastRowNumber + 1
            if not body.CanInsertRow(index):
                index = body.FirstRowNumber + 1
            body.InsertRow(index)
            doc.Regenerate()
            new = [r for r in key_rows() if iid(r.Id) not in before]
            if len(new) != 1:
                raise ValueError("Revit did not add one key row (it added %d)" % len(new))
            row = new[0]
            row.get_Parameter(BuiltInParameter.REF_TABLE_ELEM_NAME).Set(key)
            for pname, value in values.items():
                set_param(find_param(row, pname), value)
            changed.append({"key": key, "id": iid(row.Id), "values": sorted(values)})
    elif operation == "set_rows":
        for key, values in plans:
            row = existing[key]
            for pname, value in values.items():
                set_param(find_param(row, pname), value)
            changed.append({"key": key, "id": iid(row.Id), "values": sorted(values)})
    else:
        for el, p in plans:
            p.Set(key_el.Id if key_el is not None else ElementId.InvalidElementId)
            changed.append({"id": iid(el.Id), "key": key_name(key_el) if key_el is not None else None})

result = {"schedule": vs.Name, "operation": operation, "key_parameter": vs.KeyScheduleParameterName,
          "changed": listed([c["id"] for c in changed]), "details": changed[:200]}
