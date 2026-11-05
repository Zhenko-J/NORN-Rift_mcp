# rift-tool: write
# Give elements another type of their category (rvt-mcp's change_element_type). Answers each element's type before and
# after. inputs: element_ids, to_type, family
CAP = 200


def elements_of(values):
    if not values:
        raise ValueError("element_ids is required")
    out, seen = [], set()
    for v in values:
        el = element(v)
        if iid(el.Id) not in seen:
            seen.add(iid(el.Id))
            out.append(el)
    return out


def type_label(tid):
    t = doc.GetElement(tid) if tid is not None and iid(tid) > 0 else None
    if t is None:
        return {"type_id": None, "type": None, "family": None}
    f = family_of(t)
    fam = name_of(f) if f is not None else getattr(t, "FamilyName", None)
    return {"type_id": iid(t.Id), "type": name_of(t), "family": fam}


els = elements_of(arg("element_ids", required=True))
for e in els:
    if isinstance(e, ElementType):
        raise ValueError("element %d is a type, not an instance: change_element_type works on instances" % iid(e.Id))
    if e.Category is None:
        raise ValueError("element %d has no category" % iid(e.Id))
cats = set(iid(e.Category.Id) for e in els)
narrow = els[0].Category if len(cats) == 1 else None
new_type = type_of(arg("to_type", required=True), family=arg("family"), cat=narrow, what="type")
if new_type.Category is None:
    raise ValueError("type %d has no category" % iid(new_type.Id))
wrong = [iid(e.Id) for e in els if iid(e.Category.Id) != iid(new_type.Category.Id)]
if wrong:
    raise ValueError("type '%s' is a %s type; elements %s are of another category"
                     % (name_of(new_type), new_type.Category.Name, wrong[:20]))
grouped = [iid(e.Id) for e in els if iid(e.GroupId) > 0]
if grouped:
    raise ValueError("elements %s are in a group: edit the group to change their type" % grouped[:20])
invalid = [iid(e.Id) for e in els if not e.IsValidType(new_type.Id)]
if invalid:
    raise ValueError("type '%s' is not a valid type for elements %s (another family kind or wall kind)"
                     % (name_of(new_type), invalid[:20]))

todo = [e for e in els if iid(e.GetTypeId()) != iid(new_type.Id)]
same = [iid(e.Id) for e in els if iid(e.GetTypeId()) == iid(new_type.Id)]
before = dict((iid(e.Id), type_label(e.GetTypeId())) for e in todo[:CAP])
replaced = {}

with tx("change_element_type"):
    for e in todo:
        new_id = e.ChangeTypeId(new_type.Id)
        if new_id is not None and iid(new_id) > 0 and iid(new_id) != iid(e.Id):
            replaced[iid(e.Id)] = iid(new_id)

changes = []
for e in todo[:CAP]:
    now = doc.GetElement(to_id(replaced.get(iid(e.Id), iid(e.Id))))
    changes.append({"id": iid(e.Id), "replaced_by": replaced.get(iid(e.Id)), "before": before[iid(e.Id)],
                    "after": type_label(now.GetTypeId()) if now is not None else None})
result = {"to_type": name_of(new_type), "to_type_id": iid(new_type.Id), "changed": listed([iid(e.Id) for e in todo]),
          "already_of_that_type": same[:CAP], "changes": changes, "changes_truncated": len(todo) > CAP,
          "replaced": [{"id": k, "new_id": replaced[k]} for k in sorted(replaced)]}
