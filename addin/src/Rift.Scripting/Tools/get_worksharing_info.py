# rift-tool: read
# Worksharing state of the document (central path, active workset, whether it has every change from central) and, for
# the elements asked, who created, owns and last changed each one, its checkout status, whether it is current with
# central and its workset (M8, ADR-043). Reads the local model only: nothing is borrowed or sent to central.
# inputs: elements [ids], limit, offset
refs = arg("elements") or []
if not isinstance(refs, list):
    raise ValueError("elements is a list of element ids")


def ws_int(wid):
    # A WorksetId is not an ElementId: its integer accessor is still IntegerValue in Revit 2026.
    return int(getattr(wid, "IntegerValue"))


info = {"title": doc.Title, "workshared": bool(doc.IsWorkshared), "detached": bool(doc.IsDetached),
        "family_document": bool(doc.IsFamilyDocument)}
rows = []
if doc.IsWorkshared:
    try:
        central = doc.GetWorksharingCentralModelPath()
        info["central_path"] = ModelPathUtils.ConvertModelPathToUserVisiblePath(central) if central is not None else None
    except Exception:
        info["central_path"] = None
    table = doc.GetWorksetTable()
    active = table.GetWorkset(table.GetActiveWorksetId())
    info["active_workset"] = {"id": ws_int(active.Id), "name": active.Name} if active is not None else None
    try:
        info["has_all_changes_from_central"] = bool(doc.HasAllChangesFromCentral())
    except Exception as e:
        info["has_all_changes_from_central"] = None
        info["central_unreachable"] = str(e)[:300]
    for ref in refs:
        el = element(ref)
        tip = WorksharingUtils.GetWorksharingTooltipInfo(doc, el.Id)
        status = WorksharingUtils.GetCheckoutStatus(doc, el.Id)
        d = {"id": iid(el.Id), "name": name_of(el), "category": cat_name(el), "creator": tip.Creator or None,
             "owner": tip.Owner or None, "last_changed_by": tip.LastChangedBy or None,
             "requesters": list(tip.GetRequesters()), "checkout": str(status),
             "editable_by_me": str(status) != "OwnedByOtherUser"}
        try:
            d["updates"] = str(WorksharingUtils.GetModelUpdatesStatus(doc, el.Id))
        except Exception:
            d["updates"] = None
        wid = doc.GetWorksetId(el.Id)
        ws = table.GetWorkset(wid) if wid is not None else None
        d["workset"] = {"id": ws_int(wid), "name": ws.Name if ws is not None else None, "editable": bool(ws.IsEditable) if ws is not None else None}
        rows.append(d)
elif refs:
    info["note"] = "the document is not workshared: elements have no owner (enable_worksharing turns it on)"

result = page(rows, order="id", name="elements")
result.update(info)
