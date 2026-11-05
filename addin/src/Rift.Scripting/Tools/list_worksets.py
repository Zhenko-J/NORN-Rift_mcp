# rift-tool: read
# The worksets of the document: active one, owner, open, editable, visible by default, element counts on request
# (rvt-mcp's list_worksets). inputs: kind=user|all, include_counts=false
kind = arg("kind", "user") or "user"
if kind not in ("user", "all"):
    raise ValueError("kind is 'user' or 'all', not %r" % (kind,))
include_counts = bool(arg("include_counts", False))


def ws_int(wid):
    # A WorksetId is not an ElementId: its integer accessor is still IntegerValue in Revit 2026.
    return int(getattr(wid, "IntegerValue"))


rows = []
active = None
if doc.IsWorkshared:
    active_id = ws_int(doc.GetWorksetTable().GetActiveWorksetId())
    col = FilteredWorksetCollector(doc)
    if kind == "user":
        col = col.OfKind(WorksetKind.UserWorkset)
    found = list(col)
    for n, ws in enumerate(found):
        d = {"id": ws_int(ws.Id), "name": ws.Name, "kind": str(ws.Kind), "is_open": bool(ws.IsOpen),
             "is_editable": bool(ws.IsEditable), "owner": ws.Owner or None, "is_default": bool(ws.IsDefaultWorkset),
             "visible_by_default": bool(ws.IsVisibleByDefault), "is_active": ws_int(ws.Id) == active_id}
        if include_counts:
            # Elements of a closed workset are not loaded: their count is 0 until the workset is opened.
            d["element_count"] = FilteredElementCollector(doc).WherePasses(ElementWorksetFilter(ws.Id, False)) \
                .WhereElementIsNotElementType().GetElementCount()
            if n % 10 == 0:
                report_progress(int(n * 100 / max(1, len(found))), "counting the elements of workset %d/%d" % (n + 1, len(found)))
        rows.append(d)
        if d["is_active"]:
            active = {"id": d["id"], "name": d["name"]}
    rows.sort(key=lambda d: (d["kind"], (d["name"] or "").lower(), d["id"]))
result = {"workshared": bool(doc.IsWorkshared), "kind": kind, "active_workset": active, "worksets": rows,
          "total": len(rows)}
