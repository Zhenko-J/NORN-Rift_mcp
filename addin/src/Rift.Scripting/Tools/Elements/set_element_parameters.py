# rift-tool: write
# Set instance parameter values. inputs: items [{id, parameter, value}] — text as is, numbers in mm for lengths,
# "12 mm"-style strings through Revit's value parser, element ids for element parameters, true/false for yes/no.
# parameter may be "GUID:<guid>" (a shared parameter by GUID); {sheet, parameter, value} sets the title block placed
# on a sheet (number, name or id): its instance parameter, else its type's (rvt-mcp's set_parameter_value_by_guid and
# set_titleblock_parameters).


def lookup(el, name):
    text = str(name or "")
    if text.upper().startswith("GUID:"):
        try:
            g = System.Guid(text[5:].strip())
        except Exception:
            raise ValueError("'%s' is not a GUID (GUID:xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx)" % text[5:].strip())
        p = el.get_Parameter(g)
        if p is None:
            raise refusal("not_found", "shared parameter %s not found on element %d" % (g, iid(el.Id)))
        return p
    return find_param(el, text)


def sheet_of(ref):
    sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
    by_number = [s for s in sheets if s.SheetNumber == str(ref)]
    if len(by_number) == 1:
        return by_number[0]
    return find_one(sheets, ref, "sheet")


def titleblock_param(ref, name):
    sh = sheet_of(ref)
    tbs = sorted(FilteredElementCollector(doc, sh.Id).OfCategory(BuiltInCategory.OST_TitleBlocks)
                 .WhereElementIsNotElementType(), key=lambda e: iid(e.Id))
    if not tbs:
        raise ValueError("sheet %s has no title block" % sh.SheetNumber)
    if len(tbs) > 1:
        raise ValueError("sheet %s has %d title blocks: pass the id of the one to change" % (sh.SheetNumber, len(tbs)))
    tb = tbs[0]
    try:
        return sh, tb, lookup(tb, name), "instance"
    except ValueError:
        t = doc.GetElement(tb.GetTypeId())
        if t is None:
            raise
        try:
            return sh, t, lookup(t, name), "type"
        except ValueError:
            raise refusal("not_found", "parameter '%s' not found on the title block of sheet %s (instance or type)" % (name, sh.SheetNumber))


todo = []
for item in arg("items", required=True):
    if item.get("sheet") is not None and item.get("sheet") != "":
        sh, el, p, level = titleblock_param(item.get("sheet"), item.get("parameter"))
        todo.append((el, p, item.get("value"), {"sheet": sh.SheetNumber, "target": level}))
    else:
        el = element(item.get("id"))
        todo.append((el, lookup(el, item.get("parameter")), item.get("value"), None))
done = []
with tx("set_element_parameters"):
    for el, p, value, extra in todo:
        before = param_value(p).get("display")
        set_param(p, value)
        d = {"id": iid(el.Id), "parameter": p.Definition.Name, "before": before, "after": param_value(p).get("display")}
        if extra is not None:
            d.update(extra)
        done.append(d)
result = {"set": done}
