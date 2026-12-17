# rift-tool: read
# The assemblies of the document, or the members of one assembly, paged (rvt-mcp's list_assemblies and
# get_assembly_members). inputs: assembly, include_members=false, limit, offset
assembly_ref = arg("assembly")
include_members = bool(arg("include_members", False))
cap = max(1, min(int(arg("limit", 500) or 500), 5000))


def naming_category(ai):
    try:
        c = Category.GetCategory(doc, ai.NamingCategoryId)
        return c.Name if c is not None else None
    except Exception:
        return None


def row(ai, members=False):
    ids = sorted(iid(i) for i in ai.GetMemberIds())
    d = {"id": iid(ai.Id), "name": ai.AssemblyTypeName, "type_id": iid(ai.GetTypeId()),
         "naming_category": naming_category(ai), "member_count": len(ids)}
    try:
        d["origin_mm"] = pt_mm(ai.GetTransform().Origin)
    except Exception:
        pass
    if members:
        d["member_ids"] = ids[:cap]
        d["members_truncated"] = len(ids) > cap
    return d


assemblies = list(collect(AssemblyInstance))

if assembly_ref is not None and assembly_ref != "":
    target = None
    instances = []
    if is_id(assembly_ref):
        el = doc.GetElement(to_id(assembly_ref))
        if isinstance(el, AssemblyInstance):
            target = el
        elif isinstance(el, AssemblyType):
            instances = [a for a in assemblies if iid(a.GetTypeId()) == iid(el.Id)]
    if target is None and not instances:
        text = str(assembly_ref)
        instances = [a for a in assemblies if a.AssemblyTypeName == text]
        if not instances:
            instances = [a for a in assemblies if (a.AssemblyTypeName or "").lower() == text.lower()]
    if target is None and not instances:
        raise refusal("not_found", "assembly '%s' not found (pass an assembly instance id or type name)" % assembly_ref)
    note = None
    if target is None:
        instances.sort(key=lambda a: iid(a.Id))
        target = instances[0]
        if len(instances) > 1:
            note = "%d assemblies of this type are placed: members of assembly %d listed (pass an id for another)" % (
                len(instances), iid(target.Id))
    rows = []
    for i in target.GetMemberIds():
        el = doc.GetElement(i)
        rows.append(summary(el) if el is not None else {"id": iid(i), "missing": True})
    list_name = "members"
    extra = {"assembly": row(target)}
    if note:
        extra["note"] = note
else:
    rows = [row(a, include_members) for a in assemblies]
    list_name = "assemblies"
    extra = {}

result = page(rows, order="id", name=list_name)
result.update(extra)
