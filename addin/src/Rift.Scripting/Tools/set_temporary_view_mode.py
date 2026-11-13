# rift-tool: write
# A view's temporary modes: temporary view properties from a template, reveal hidden elements, turn a temporary
# hide/isolate into permanent hiding, or end a mode (temporary hide/isolate itself is hide_elements) (M8, ADR-043).
# inputs: view, action (temporary_properties, end_temporary_properties, reveal_hidden, end_reveal_hidden,
# make_hide_isolate_permanent), template
ACTIONS = ("temporary_properties", "end_temporary_properties", "reveal_hidden", "end_reveal_hidden",
           "make_hide_isolate_permanent")

v = require_document_view(arg("view"))
action = str(arg("action", required=True))
if action not in ACTIONS:
    raise ValueError("action must be %s, not '%s'" % (", ".join(ACTIONS), action))
if not v.CanUseTemporaryVisibilityModes():
    raise ValueError("view '%s' (%s) has no temporary modes" % (v.Name, v.ViewType))
tpl = None
if action == "temporary_properties":
    tpl = template(arg("template", required=True))
    if not v.CanEnableTemporaryViewPropertiesMode():
        raise ValueError("view '%s' cannot take temporary view properties" % v.Name)
    if not v.IsValidViewTemplate(tpl.Id):
        raise ValueError("template '%s' does not fit view '%s' (%s)" % (tpl.Name, v.Name, v.ViewType))
elif action == "end_temporary_properties" and not v.IsTemporaryViewPropertiesModeEnabled():
    raise ValueError("view '%s' has no temporary view properties" % v.Name)
elif action == "end_reveal_hidden" and not v.IsInTemporaryViewMode(TemporaryViewMode.RevealHiddenElements):
    raise ValueError("view '%s' is not revealing hidden elements" % v.Name)
elif action == "make_hide_isolate_permanent" and not v.IsTemporaryHideIsolateActive():
    raise ValueError("view '%s' has no temporary hide/isolate" % v.Name)


def state():
    d = {"temporary_properties": bool(v.IsTemporaryViewPropertiesModeEnabled()),
         "reveal_hidden": bool(v.IsInTemporaryViewMode(TemporaryViewMode.RevealHiddenElements)),
         "hide_isolate": bool(v.IsTemporaryHideIsolateActive())}
    if d["temporary_properties"]:
        tid = v.GetTemporaryViewPropertiesId()
        d["temporary_template"] = name_of(doc.GetElement(tid)) if tid is not None and iid(tid) > 0 else None
    return d


before = state()
with tx("set_temporary_view_mode"):
    try:
        if action == "temporary_properties":
            if not v.EnableTemporaryViewPropertiesMode(tpl.Id):
                raise ValueError("Revit did not apply '%s' as temporary view properties" % tpl.Name)
        elif action == "end_temporary_properties":
            v.DisableTemporaryViewMode(TemporaryViewMode.TemporaryViewProperties)
        elif action == "reveal_hidden":
            v.EnableRevealHiddenMode()
        elif action == "end_reveal_hidden":
            v.DisableTemporaryViewMode(TemporaryViewMode.RevealHiddenElements)
        else:
            v.ConvertTemporaryHideIsolateToPermanent()
    except Exception as e:
        if isinstance(e, ValueError):
            raise e
        raise ValueError("view '%s': Revit refused %s (%s)" % (v.Name, action, e))

result = {"view": v.Name, "id": iid(v.Id), "action": action, "before": before, "after": state()}
