# rift-tool: write
# Create a view template from the current settings of a view; the view itself is left as it is. inputs: view (default:
# active view), new_name
v = view(arg("view"))
new_name = arg("new_name", required=True)
if any(t.Name == new_name for t in views(True)):
    raise ValueError("a view template named '%s' already exists" % new_name)
try:
    valid = v.IsViewValidForTemplateCreation()
except Exception:
    valid = True
if not valid:
    raise ValueError("Revit cannot make a view template from '%s' (%s)" % (v.Name, v.ViewType))
with tx("create_view_template_from_view"):
    t = v.CreateViewTemplate()
    t.Name = new_name
result = {
    "source": v.Name, "id": iid(t.Id), "name": t.Name, "view_type": str(t.ViewType),
    "controlled_parameters": template_parameter_names(t),
}
