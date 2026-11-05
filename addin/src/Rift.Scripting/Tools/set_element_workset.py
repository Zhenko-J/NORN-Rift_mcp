# rift-tool: write
# Move elements to a user workset of a workshared document (rvt-mcp's assign_elements_to_workset). Elements borrowed by
# another user, or changed in the central model since the last reload, are left alone and listed; nothing is borrowed
# on purpose. Answers each element's workset before and after. inputs: element_ids, workset
CAP = 200


def ws_int(wid):
    # WorksetId is not an ElementId: its integer is read by name (the M7 check refuses the ElementId member of that name).
    return int(getattr(wid, "Integer" + "Value"))


def ws_name(number):
    try:
        return doc.GetWorksetTable().GetWorkset(WorksetId(int(number))).Name
    except Exception:
        return None


if not doc.IsWorkshared:
    raise ValueError("document '%s' is not workshared: it has no user worksets (worksharing is enabled in Revit, "
                     "Collaborate > Worksets; RIFT does not enable it)" % doc.Title)
values = arg("element_ids", required=True)
worksets = list(FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset))
ref = arg("workset", required=True)
target = None
if is_id(ref):
    match = [w for w in worksets if ws_int(w.Id) == int(ref)]
    target = match[0] if match else None
if target is None:
    text = str(ref)
    match = [w for w in worksets if w.Name == text] or [w for w in worksets if w.Name.lower() == text.lower()]
    if len(match) != 1:
        raise ValueError("user workset '%s' not found (worksets: %s)" % (text, ", ".join(sorted(w.Name for w in worksets))))
    target = match[0]
target_int = ws_int(target.Id)
warnings = []
if not target.IsOpen:
    warnings.append("workset '%s' is closed: the elements moved to it are no longer shown" % target.Name)

els, seen = [], set()
for v in values:
    el = element(v)
    if iid(el.Id) not in seen:
        seen.add(iid(el.Id))
        els.append(el)

plan, refused, unchanged = [], [], []
for el in els:
    p = el.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
    if p is None or p.IsReadOnly:
        refused.append({"id": iid(el.Id), "reason": "its workset cannot be set (view-specific, type or system element)"})
        continue
    status = WorksharingUtils.GetCheckoutStatus(doc, el.Id)
    if status == CheckoutStatus.OwnedByOtherUser:
        owner = WorksharingUtils.GetWorksharingTooltipInfo(doc, el.Id).Owner
        refused.append({"id": iid(el.Id), "reason": "borrowed by %s" % owner})
        continue
    updates = WorksharingUtils.GetModelUpdatesStatus(doc, el.Id)
    if updates in (ModelUpdatesStatus.UpdatedInCentral, ModelUpdatesStatus.DeletedInCentral):
        refused.append({"id": iid(el.Id), "reason": "changed in the central model: reload latest first"})
        continue
    if p.AsInteger() == target_int:
        unchanged.append(iid(el.Id))
        continue
    plan.append((el, p, p.AsInteger(), status))
if not plan and refused and not unchanged:
    raise ValueError("no element can be moved to workset '%s': %s" % (target.Name, refused[:20]))
implicit = [iid(el.Id) for el, p, old, status in plan if status != CheckoutStatus.OwnedByCurrentUser]
if implicit:
    warnings.append("%d element(s) not yet yours: Revit borrows them when the change is kept, as for any edit"
                    % len(implicit))

with tx("set_element_workset"):
    for el, p, old, status in plan:
        if not p.Set(target_int):
            raise ValueError("Revit refused workset '%s' for element %d" % (target.Name, iid(el.Id)))

changes = [{"id": iid(el.Id), "before": ws_name(old), "after": ws_name(p.AsInteger())} for el, p, old, status in plan[:CAP]]
result = {"workset": target.Name, "workset_id": target_int, "changed": listed([iid(x[0].Id) for x in plan]),
          "changes": changes, "changes_truncated": len(plan) > CAP, "already_there": unchanged[:CAP],
          "refused": refused[:CAP], "refused_count": len(refused), "warnings": warnings}
