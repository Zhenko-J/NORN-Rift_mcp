# rift-tool: read
# Typed element filter. inputs: category, view (limit to what the view shows; optional), type (type name or id;
# optional), rules [{parameter, operator, value}] on instance parameters (equals, not_equals, contains, begins_with,
# greater, less, has_value, has_no_value; numbers in mm for lengths), limit=500, offset=0, link (search the document
# of a Revit link: instance or type id or name; ids returned are the link's, with link_instance). rvt-mcp's
# ai_element_filter and get_link_elements.
cat = category(arg("category", required=True))
v = view(arg("view")) if arg("view") else None
link_ref = arg("link")
if v is not None and link_ref is not None and link_ref != "":
    raise ValueError("view and link cannot be combined: a host view does not filter a link's document (pass one of them)")


def link_instance(ref):
    """A RevitLinkInstance by id or name, or the first instance of a RevitLinkType given by id or name."""
    instances = list(collect(RevitLinkInstance))
    try:
        return find_one(instances, ref, "Revit link instance")
    except ValueError:
        pass
    lt = find_one(collect(RevitLinkType), ref, "Revit link")
    placed = sorted([i for i in instances if iid(i.GetTypeId()) == iid(lt.Id)], key=lambda i: iid(i.Id))
    if not placed:
        raise ValueError("Revit link '%s' has no instance placed in this document" % name_of(lt))
    return placed[0]


link = link_instance(link_ref) if link_ref is not None and link_ref != "" else None
src = doc
if link is not None:
    src = link.GetLinkDocument()
    if src is None:
        raise ValueError("Revit link '%s' is not loaded (reload it in Manage Links, then search again)" % name_of(link))
col = (FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(src)).OfCategoryId(cat.Id).WhereElementIsNotElementType()
type_ref = arg("type")
rules = arg("rules") or []
limit = int(arg("limit", 500))


def number(p):
    v = p.AsDouble() if p.StorageType == StorageType.Double else p.AsInteger()
    return v * MM if p.StorageType == StorageType.Double and is_length(p) else v


def match(el):
    if type_ref is not None:
        t = src.GetElement(el.GetTypeId())
        if t is None or not (str(iid(t.Id)) == str(type_ref) or name_of(t) == str(type_ref)):
            return False
    for r in rules:
        p = el.LookupParameter(r.get("parameter", ""))
        op = r.get("operator", "equals")
        if op == "has_value":
            if p is None or not p.HasValue:
                return False
            continue
        if op == "has_no_value":
            if p is not None and p.HasValue:
                return False
            continue
        if p is None:
            return False
        want = r.get("value")
        if p.StorageType in (StorageType.Double, StorageType.Integer) and isinstance(want, (int, float)) and not isinstance(want, bool):
            got = number(p)
            ok = {"equals": abs(got - want) < 1e-6, "not_equals": abs(got - want) >= 1e-6, "greater": got > want, "less": got < want}.get(op)
        else:
            got = (p.AsString() if p.StorageType == StorageType.String else p.AsValueString()) or ""
            w = str(want)
            ok = {"equals": got == w, "not_equals": got != w, "contains": w in got, "begins_with": got.startswith(w)}.get(op)
        if ok is None:
            raise ValueError("operator '%s' is not available here" % op)
        if not ok:
            return False
    return True


found = [el for el in col if match(el)]
result = page(found, key=lambda e: iid(e.Id), order="id", name="elements")
rows = []
for el in result["elements"]:
    d = summary(el)
    if link is not None:
        d["link_instance"] = iid(link.Id)
    rows.append(d)
result["elements"] = rows
result["category"] = cat.Name
result["view"] = v.Name if v is not None else None
result["link"] = {"instance_id": iid(link.Id), "name": name_of(link), "document": src.Title} if link is not None else None
