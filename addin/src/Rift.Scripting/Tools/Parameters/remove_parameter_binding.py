# rift-tool: write deletes
# Remove a project or shared parameter from its categories (Manage > Project Parameters). Without categories the whole
# binding goes: the values the elements carried, the schedule columns and the filter rules that use it are lost; a shared
# parameter stays in the shared parameter file. With categories, only those are removed, through a rebinding: Revit 2026
# drops the schedule columns of a rebound parameter, so the tool refuses when a schedule of a kept category would lose
# one. The counts come back in the receipt before anything is kept (dry run by default; in Heimdall the server asks the user's
# agreement in the chat before keeping, ADR-037).
# inputs: parameter (name or shared parameter GUID), categories [..] (optional)
ref = str(arg("parameter", required=True)).strip()
guids = {}
for spe in collect(SharedParameterElement):
    try:
        guids[iid(spe.GetDefinition().Id)] = str(spe.GuidValue)
    except Exception:
        pass
bound = []
it = doc.ParameterBindings.ForwardIterator()
it.Reset()
while it.MoveNext():
    bound.append((it.Key, it.Current))
want = ref.strip("{}").lower()
found = [(d, b) for d, b in bound if (guids.get(iid(d.Id)) or "").lower() == want]
if not found:
    found = [(d, b) for d, b in bound if d.Name == ref]
if not found:
    found = [(d, b) for d, b in bound if d.Name.lower() == ref.lower()]
if not found:
    raise ValueError("parameter '%s' is not bound in this model (list_project_parameters)" % ref)
if len(found) > 1:
    raise refusal("ambiguous", "parameter '%s' is ambiguous (%d bindings share the name; pass the GUID)" % (ref, len(found)))
dfn, binding = found[0]
guid = guids.get(iid(dfn.Id))
kind = "type" if isinstance(binding, TypeBinding) else "instance"
cats = [c for c in binding.Categories]
names = arg("categories")
if names:
    drop = []
    for c in names:
        cat = category(c)
        if not any(iid(b.Id) == iid(cat.Id) for b in cats):
            raise ValueError("'%s' is not bound to category '%s'" % (dfn.Name, cat.Name))
        if not any(iid(d.Id) == iid(cat.Id) for d in drop):
            drop.append(cat)
else:
    drop = list(cats)
drop_ids = set(iid(c.Id) for c in drop)
keep = [c for c in cats if iid(c.Id) not in drop_ids]
whole = not keep


def elements_of(cat):
    coll = FilteredElementCollector(doc).OfCategoryId(cat.Id)
    return coll.WhereElementIsElementType() if kind == "type" else coll.WhereElementIsNotElementType()


def carries(p):
    if not p.HasValue:
        return False
    if p.StorageType == StorageType.String:
        return bool(p.AsString())
    return True


elements, with_value = {}, {}
for c in drop:
    n = v = 0
    for e in elements_of(c):
        p = e.get_Parameter(dfn)
        if p is None:
            continue
        n += 1
        if carries(p):
            v += 1
    elements[c.Name] = n
    with_value[c.Name] = v


def schedule_fields():
    out = {}
    for s in collect(ViewSchedule):
        if s.IsTemplate or s.Definition is None:
            continue
        out[iid(s.Id)] = (s.Name, iid(s.Definition.CategoryId), s.Definition.GetFieldCount())
    return out


using = []
for s in collect(ViewSchedule):
    if s.IsTemplate or s.Definition is None:
        continue
    d = s.Definition
    if any(iid(d.GetField(i).ParameterId) == iid(dfn.Id) for i in range(d.GetFieldCount())):
        using.append(s.Name)
filters = []
for pf in collect(ParameterFilterElement):
    try:
        if any(iid(i) == iid(dfn.Id) for i in pf.GetElementFilterParameters()):
            filters.append(name_of(pf))
    except Exception:
        pass
before = schedule_fields()
with tx("remove_parameter_binding"):
    if whole:
        ok = doc.ParameterBindings.Remove(dfn)
    else:
        rest = doc.Application.Create.NewCategorySet()
        for c in keep:
            rest.Insert(c)
        nb = doc.Application.Create.NewTypeBinding(rest) if kind == "type" else doc.Application.Create.NewInstanceBinding(rest)
        ok = doc.ParameterBindings.ReInsert(dfn, nb, dfn.GetGroupTypeId())
    if not ok:
        raise ValueError("Revit refused to remove the binding of '%s'" % dfn.Name)
    doc.Regenerate()
    after = schedule_fields()
    removed, unexpected = {}, []
    for sid, (sname, scat, count) in before.items():
        lost = count - after.get(sid, (sname, scat, count))[2]
        if lost <= 0:
            continue
        removed[sname] = lost
        if not whole and scat not in drop_ids:
            unexpected.append(sname)
    if unexpected:
        # Revit 2026: ReInsert drops the schedule fields of a rebound parameter, kept categories included (2026-10-16)
        raise ValueError("removing '%s' from %s would also remove its columns from schedules %s of the kept categories; remove the categories in Revit (Manage > Project Parameters) instead" % (dfn.Name, ", ".join(sorted(c.Name for c in drop)), ", ".join(sorted(unexpected))))
    definition_kept = doc.GetElement(dfn.Id) is not None
result = {
    "parameter": dfn.Name, "guid": guid, "shared": guid is not None, "binding": kind, "whole_binding": whole,
    "categories_removed": sorted([c.Name for c in drop], key=str), "categories_kept": sorted([c.Name for c in keep], key=str),
    "elements": elements, "elements_total": sum(elements.values()),
    "elements_with_value": with_value, "elements_with_value_total": sum(with_value.values()),
    "schedules_using_it": sorted(using, key=str), "schedule_columns_removed": removed,
    "filters_using_it": sorted(filters, key=str), "definition_kept": definition_kept,
}
