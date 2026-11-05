# rift-tool: write
# Hide, isolate or unhide elements in a view, temporarily (view mode) or permanently, or reset the temporary mode
# (rvt-mcp's operate_element, hide and isolate). Answers each element's visibility before and after.
# inputs: element_ids, action (hide, isolate, unhide, reset), view, temporary=true
CAP = 200
TEMP = TemporaryViewMode.TemporaryHideIsolate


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


def visibility(el, v):
    d = {"id": iid(el.Id)}
    try:
        d["hidden"] = bool(el.IsHidden(v))
    except Exception:
        d["hidden"] = None
    try:
        d["visible_in_temporary_mode"] = bool(v.IsElementVisibleInTemporaryViewMode(TEMP, el.Id))
    except Exception:
        d["visible_in_temporary_mode"] = None
    return d


action = str(arg("action", required=True))
if action not in ("hide", "isolate", "unhide", "reset"):
    raise ValueError("action must be hide, isolate, unhide or reset, not '%s'" % action)
temporary = bool(arg("temporary", True))
v = require_document_view(arg("view"))
if isinstance(v, ViewSchedule):
    raise ValueError("view '%s' is a schedule: elements are not hidden in a schedule" % v.Name)
els = elements_of(arg("element_ids")) if action != "reset" or arg("element_ids") else []
warnings = []
if action == "isolate" and not temporary:
    raise ValueError("Revit has no permanent isolate: pass temporary true, or hide the other elements")
if action == "unhide" and temporary:
    warnings.append("Revit cannot unhide one element of a temporary hide: the temporary hide/isolate of the view is reset")

targets = els
if action == "hide" and not temporary:
    targets = [e for e in els if e.CanBeHidden(v)]
    refused = [iid(e.Id) for e in els if not e.CanBeHidden(v)]
    if refused:
        warnings.append("elements %s cannot be hidden in view '%s'" % (refused[:20], v.Name))
    if not targets:
        raise ValueError("none of the elements can be hidden in view '%s'" % v.Name)
if action == "unhide" and not temporary:
    targets = [e for e in els if e.IsHidden(v)]
    if not targets:
        raise ValueError("none of the elements is hidden in view '%s'" % v.Name)
ids = id_list([iid(e.Id) for e in targets])
mode_before = bool(v.IsInTemporaryViewMode(TEMP))
before = [visibility(e, v) for e in els[:CAP]]

with tx("hide_elements"):
    # to check in Revit: the temporary hide/isolate is set inside the transaction and survives (or not) a dry run
    if action == "reset" or (action == "unhide" and temporary):
        v.DisableTemporaryViewMode(TEMP)
    elif action == "hide" and temporary:
        v.HideElementsTemporary(ids)
    elif action == "isolate":
        v.IsolateElementsTemporary(ids)
    elif action == "hide":
        v.HideElements(ids)
    else:
        v.UnhideElements(ids)

after = dict((iid(e.Id), visibility(e, v)) for e in els[:CAP])
changes = [{"id": s["id"], "before": s, "after": after.get(s["id"])} for s in before]
result = {"view": v.Name, "view_id": iid(v.Id), "action": action, "temporary": temporary or action == "reset",
          "temporary_mode_before": mode_before, "temporary_mode_after": bool(v.IsInTemporaryViewMode(TEMP)),
          "elements": len(targets), "changes": changes, "changes_truncated": len(els) > CAP, "warnings": warnings}
