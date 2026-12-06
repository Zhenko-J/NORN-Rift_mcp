# rift-tool: write
# Create a model group, or a detail group of view-specific elements of one view (rvt-mcp's create_group_from_elements).
# An element already in a group is refused, never ungrouped. inputs: element_ids, name, kind=model (model, detail)
values = arg("element_ids", required=True)
kind = str(arg("kind", "model") or "model")
if kind not in ("model", "detail"):
    raise ValueError("kind must be model or detail, not '%s'" % kind)
name = clean_text(arg("name"), 200) if arg("name") else None
els, seen = [], set()
for v in values:
    el = element(v)
    if iid(el.Id) not in seen:
        seen.add(iid(el.Id))
        els.append(el)
if len(els) < 2:
    raise ValueError("a group needs two or more elements")
types = [iid(e.Id) for e in els if isinstance(e, ElementType)]
if types:
    raise ValueError("elements %s are types: only instances are grouped" % types[:20])
grouped = [iid(e.Id) for e in els if isinstance(e, Group) or iid(e.GroupId) > 0]
if grouped:
    raise ValueError("elements %s are already in a group (or are groups): RIFT does not ungroup them" % grouped[:20])
view_specific = [e for e in els if e.ViewSpecific]
owner = None
if kind == "model":
    if view_specific:
        raise ValueError("elements %s belong to a view (annotations, details): pass kind detail, or leave them out"
                         % [iid(e.Id) for e in view_specific][:20])
else:
    if len(view_specific) != len(els):
        raise ValueError("elements %s are model elements: a detail group holds only view-specific elements"
                         % [iid(e.Id) for e in els if not e.ViewSpecific][:20])
    owners = set(iid(e.OwnerViewId) for e in els)
    if len(owners) != 1:
        raise ValueError("the elements belong to %d different views: a detail group lives in one view" % len(owners))
    owner = doc.GetElement(els[0].OwnerViewId)
if name is not None and any(name_of(t) == name for t in collect(GroupType)):
    raise ValueError("a group type named '%s' already exists" % name)

with tx("create_group"):
    g = doc.Create.NewGroup(id_list([iid(e.Id) for e in els]))
    if name:
        g.GroupType.Name = name

members = [iid(i) for i in g.GetMemberIds()]
result = {"id": iid(g.Id), "group_type_id": iid(g.GroupType.Id), "name": name_of(g.GroupType), "kind": kind,
          "category": cat_name(g), "view": owner.Name if owner is not None else None,
          "members": listed(members)}
