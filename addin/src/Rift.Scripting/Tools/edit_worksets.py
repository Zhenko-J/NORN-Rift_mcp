# rift-tool: write
# User worksets of a workshared document (M8, ADR-043): create them, rename one, set whether a workset is visible by
# default in all views, or its visibility in given views and view templates. Undone with the run. The active workset
# is set with set_active_workset, borrowing and relinquishing with worksharing_operation (outside Revit's undo).
# inputs: operation=create|rename|default_visibility|view_visibility, names [..] (create), workset, new_name (rename),
# visible (default_visibility: true|false; view_visibility: visible|hidden|use_global), views [ids or names]
OPERATIONS = ("create", "rename", "default_visibility", "view_visibility")
operation = arg("operation", required=True)
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s, not %r" % (", ".join(OPERATIONS), operation))
if not doc.IsWorkshared:
    raise ValueError("the document is not workshared: enable_worksharing first (the user agrees, it cannot be undone)")


def ws_int(wid):
    # A WorksetId is not an ElementId: its integer accessor is still IntegerValue in Revit 2026.
    return int(getattr(wid, "IntegerValue"))


user = list(FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset))


def workset(ref):
    text = str(ref or "")
    for w in user:
        if (is_id(text) and ws_int(w.Id) == int(text)) or w.Name == text:
            return w
    for w in user:
        if w.Name.lower() == text.lower():
            return w
    raise ValueError("user workset '%s' not found (list_worksets)" % text)


names = []
target = None
new_name = None
visible = arg("visible")
targets_views = []
if operation == "create":
    names = [clean_text(n, 250).strip() for n in (arg("names", required=True) or [])]
    for n in names:
        if not n or not WorksetTable.IsWorksetNameUnique(doc, n):
            raise ValueError("workset name '%s' is empty or already taken" % n)
    if len(set(names)) != len(names):
        raise ValueError("a name is given twice")
else:
    target = workset(arg("workset", required=True))
if operation == "rename":
    new_name = clean_text(arg("new_name", required=True), 250).strip()
    if not WorksetTable.IsWorksetNameUnique(doc, new_name):
        raise ValueError("workset name '%s' is already taken" % new_name)
if operation == "default_visibility" and not isinstance(visible, bool):
    raise ValueError("visible is true or false for default_visibility")
VIS = {"visible": WorksetVisibility.Visible, "hidden": WorksetVisibility.Hidden, "use_global": WorksetVisibility.UseGlobalSetting}
if operation == "view_visibility":
    if visible not in VIS:
        raise ValueError("visible is visible, hidden or use_global for view_visibility")
    targets_views = [view_or_template(v) for v in (arg("views", required=True) or [])]

with tx("edit_worksets"):
    created = []
    if operation == "create":
        for n in names:
            created.append(Workset.Create(doc, n))
    elif operation == "rename":
        WorksetTable.RenameWorkset(doc, target.Id, new_name)
    elif operation == "default_visibility":
        WorksetDefaultVisibilitySettings.GetWorksetDefaultVisibilitySettings(doc).SetWorksetVisibility(target.Id, visible)
    else:
        for v in targets_views:
            v.SetWorksetVisibility(target.Id, VIS[visible])

out = {"operation": operation}
if operation == "create":
    out["created"] = listed([ws_int(w.Id) for w in created])
    out["names"] = [w.Name for w in created][:200]
else:
    w = doc.GetWorksetTable().GetWorkset(target.Id)
    out["workset"] = {"id": ws_int(w.Id), "name": w.Name, "visible_by_default": bool(w.IsVisibleByDefault)}
    if operation == "view_visibility":
        out["views"] = [{"id": iid(v.Id), "name": v.Name, "visibility": str(v.GetWorksetVisibility(target.Id))} for v in targets_views]
result = out
