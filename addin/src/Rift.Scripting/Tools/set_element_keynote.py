# rift-tool: write
# Set (or clear) the keynote of elements, of their types, or of a material, checked against the keynote table
# (rvt-mcp's apply_keynote_to_element). inputs: element_ids, key ('none' clears), scope=element (element, type,
# material), material
ids = arg("element_ids", required=True)
key = arg("key", required=True)
scope = arg("scope", "element") or "element"
if scope not in ("element", "type", "material"):
    raise ValueError("scope must be element, type or material, not '%s'" % scope)
clear = str(key).strip().lower() == "none"
key = "" if clear else clean_text(str(key).strip(), 200)
if not clear:
    table = KeynoteTable.GetKeynoteTable(doc)
    try:
        known = set(en.Key for en in table.GetKeyBasedTreeEntries())
    except Exception as e:
        raise ValueError("the keynote table cannot be read (%s): reload it in Revit (Keynoting Settings)" % getattr(e, "Message", str(e)))
    if key not in known:
        # Revit would accept an unknown key and show an empty keynote tag
        raise ValueError("key '%s' is not in the keynote table (list_keynotes)" % key)
elements = [element(i) for i in ids]
targets = []
if scope == "element":
    targets = elements
elif scope == "type":
    seen = set()
    for el in elements:
        t = doc.GetElement(el.GetTypeId()) if iid(el.GetTypeId()) > 0 else None
        if t is None:
            raise ValueError("element %d has no type" % iid(el.Id))
        if iid(t.Id) not in seen:
            seen.add(iid(t.Id))
            targets.append(t)
else:
    used = {}
    for el in elements:
        try:
            for mid in el.GetMaterialIds(False):
                used[iid(mid)] = mid
        except Exception:
            pass
    if arg("material"):
        mat = find_one(collect(Material), arg("material"), "material")
    elif len(used) == 1:
        mat = doc.GetElement(list(used.values())[0])
    else:
        raise ValueError("the elements carry %d materials: pass material" % len(used))
    targets = [mat]
warnings = []
if scope == "material" and arg("material") and iid(targets[0].Id) not in used:
    warnings.append("material '%s' is not among the materials of the elements given" % name_of(targets[0]))
params = []
for t in targets:
    p = t.get_Parameter(BuiltInParameter.KEYNOTE_PARAM)
    if p is None or p.IsReadOnly:
        hint = " (try scope 'type')" if scope == "element" else ""
        raise ValueError("%s %d (%s) has no writable keynote%s" % (scope, iid(t.Id), name_of(t), hint))
    params.append((t, p))
changes = []
with tx("set_element_keynote"):
    for t, p in params:
        before = p.AsString()
        p.Set(key)
        changes.append({"id": iid(t.Id), "name": name_of(t), "before": before, "after": p.AsString()})
# to check in Revit: an empty string clears the keynote (no 'unknown key' left behind)
result = {"scope": scope, "key": None if clear else key, "changed": listed([c["id"] for c in changes]),
          "changes": changes[:200], "warnings": warnings}
