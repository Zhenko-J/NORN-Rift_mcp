# rift-tool: write
# Apply a view template to views (by id or name). inputs: template, views [..]
t = template(arg("template", required=True))
targets = [view(r) for r in arg("views", required=True)]
done, refused = [], []
with tx("apply_view_template"):
    for v in targets:
        try:
            if not v.IsValidViewTemplate(t.Id):
                refused.append({"view": v.Name, "reason": "template not valid for this view type"})
                continue
            primary = v.GetPrimaryViewId()
            if primary is not None and iid(primary) != iid(ElementId.InvalidElementId):
                # A dependent view takes its template from its primary view: Revit ignores one set on it.
                refused.append({"view": v.Name, "reason": "a dependent view follows the template of its primary view '%s' "
                                "(id %d): apply the template to that view" % (name_of(doc.GetElement(primary)), iid(primary))})
                continue
            v.ViewTemplateId = t.Id
            if iid(v.ViewTemplateId) != iid(t.Id):
                refused.append({"view": v.Name, "reason": "Revit did not keep the template on this view"})
                continue
            done.append(v.Name)
        except Exception as e:
            refused.append({"view": v.Name, "reason": str(e)})
result = {"template": t.Name, "applied": done, "refused": refused}
