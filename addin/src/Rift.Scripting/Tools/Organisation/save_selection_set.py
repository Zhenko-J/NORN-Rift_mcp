# rift-tool: write
# Save elements (default: the current Revit selection) as a named saved selection, or replace the elements of an
# existing one with overwrite (rvt-mcp's save_selection). inputs: name, element_ids, overwrite=false
name = clean_text(arg("name", required=True), 200)
name = (name or "").strip()
if not name:
    raise bad_argument("argument 'name' is required", "name")
overwrite = bool(arg("overwrite", False))
given = arg("element_ids")
if given is None:
    if uidoc is None or not uidoc.Document.Equals(doc):
        raise ValueError("no element_ids given and this document is not the one shown in Revit: pass element_ids")
    wanted = [iid(i) for i in uidoc.Selection.GetElementIds()]
    source = "selection"
else:
    if not isinstance(given, list):
        given = [given]
    wanted = [iid(to_id(v)) for v in given]
    source = "element_ids"

ids = []
missing = []
types = []
for v in wanted:
    if v in ids:
        continue
    el = doc.GetElement(to_id(v))
    if el is None:
        missing.append(v)
    elif isinstance(el, ElementType):
        types.append(v)
    else:
        ids.append(v)
if missing:
    raise refusal("not_found", "elements not found: %s" % ", ".join(str(m) for m in missing[:20]))
if types:
    raise ValueError("a saved selection holds elements, not types: %s" % ", ".join(str(t) for t in types[:20]))
if not ids:
    raise ValueError("nothing to save: the Revit selection is empty (select elements or pass element_ids)"
                     if source == "selection" else "nothing to save: element_ids is empty")

target = None
before = None
same = [f for f in collect(FilterElement) if (name_of(f) or "").lower() == name.lower()]
if same:
    f = same[0]
    if not isinstance(f, SelectionFilterElement):
        raise ValueError("a rule-based view filter is already named '%s' (id %d): filters share their names, choose another"
                         % (name_of(f), iid(f.Id)))
    if not overwrite:
        raise ValueError("a saved selection named '%s' already exists (id %d, %d elements): pass overwrite true to replace its elements"
                         % (name_of(f), iid(f.Id), f.GetElementIds().Count))
    target = f
    before = sorted(iid(i) for i in f.GetElementIds())

created = target is None
with tx("save_selection_set"):
    if target is None:
        try:
            target = SelectionFilterElement.Create(doc, name)
        except Exception as e:
            raise ValueError("Revit refused the name '%s': %s" % (name, e))
    target.SetElementIds(id_list(ids))

after = sorted(iid(i) for i in target.GetElementIds())
result = {"id": iid(target.Id), "name": target.Name, "created": created, "replaced": not created, "source": source,
          "elements": listed(after), "before": listed(before) if before is not None else None,
          "added": len(set(after) - set(before)) if before is not None else len(after),
          "removed": len(set(before) - set(after)) if before is not None else 0}
