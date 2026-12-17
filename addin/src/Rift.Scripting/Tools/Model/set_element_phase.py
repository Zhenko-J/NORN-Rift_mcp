# rift-tool: write
# Set the phase created and/or the phase demolished of elements (rvt-mcp's set_element_phase). Answers each element's
# phases before and after. inputs: element_ids, phase_created, phase_demolished ('none' clears it)
CAP = 200


def phase_name(pid):
    return name_of(doc.GetElement(pid)) if pid is not None and iid(pid) > 0 else None


values = arg("element_ids", required=True)
created_ref = arg("phase_created")
demolished_ref = arg("phase_demolished")
if (created_ref is None or created_ref == "") and (demolished_ref is None or demolished_ref == ""):
    raise ValueError("pass phase_created, phase_demolished, or both")
order = dict((iid(p.Id), i) for i, p in enumerate(doc.Phases))
created = phase(created_ref) if created_ref not in (None, "") else None
if demolished_ref in (None, ""):
    demolished = None
elif str(demolished_ref).lower() == "none":
    demolished = "none"
else:
    demolished = phase(demolished_ref)

els, seen = [], set()
for v in values:
    el = element(v)
    if iid(el.Id) not in seen:
        seen.add(iid(el.Id))
        els.append(el)

plan, skipped = [], []
for el in els:
    pc = el.get_Parameter(BuiltInParameter.PHASE_CREATED)
    pd = el.get_Parameter(BuiltInParameter.PHASE_DEMOLISHED)
    if pc is None or pd is None:
        skipped.append({"id": iid(el.Id), "reason": "has no phase"})
        continue
    if (created is not None and pc.IsReadOnly) or (demolished is not None and pd.IsReadOnly):
        skipped.append({"id": iid(el.Id), "reason": "phase is read-only (in a group, or owned by its host)"})
        continue
    old_c, old_d = pc.AsElementId(), pd.AsElementId()
    new_c = created.Id if created is not None else old_c
    if demolished == "none":
        new_d = ElementId.InvalidElementId
    elif demolished is not None:
        new_d = demolished.Id
    else:
        new_d = old_d
    if iid(new_d) > 0 and order.get(iid(new_d), 0) < order.get(iid(new_c), 0):
        raise ValueError("element %d would be demolished in phase '%s' before it is created in phase '%s'"
                         % (iid(el.Id), phase_name(new_d), phase_name(new_c)))
    if iid(new_c) == iid(old_c) and iid(new_d) == iid(old_d):
        skipped.append({"id": iid(el.Id), "reason": "already in those phases"})
        continue
    plan.append((el, pc, pd, old_c, old_d, new_c, new_d))
if not plan and not skipped:
    raise bad_argument("element_ids is required")

with tx("set_element_phase"):
    for el, pc, pd, old_c, old_d, new_c, new_d in plan:
        # Demolition is cleared first so that a later phase created is never refused against the old demolition.
        if iid(new_d) != iid(old_d) or iid(new_c) != iid(old_c):
            if iid(old_d) > 0 and not pd.Set(ElementId.InvalidElementId):
                raise ValueError("Revit refused to clear the phase demolished of element %d" % iid(el.Id))
        if iid(new_c) != iid(old_c) and not pc.Set(new_c):
            raise ValueError("Revit refused phase created '%s' for element %d" % (phase_name(new_c), iid(el.Id)))
        if iid(new_d) > 0 and not pd.Set(new_d):
            raise ValueError("Revit refused phase demolished '%s' for element %d" % (phase_name(new_d), iid(el.Id)))

changes = []
for el, pc, pd, old_c, old_d, new_c, new_d in plan[:CAP]:
    changes.append({"id": iid(el.Id),
                    "before": {"phase_created": phase_name(old_c), "phase_demolished": phase_name(old_d)},
                    "after": {"phase_created": phase_name(pc.AsElementId()),
                              "phase_demolished": phase_name(pd.AsElementId())}})
result = {"changed": listed([iid(p[0].Id) for p in plan]), "changes": changes, "changes_truncated": len(plan) > CAP,
          "skipped": skipped[:CAP], "skipped_count": len(skipped)}
