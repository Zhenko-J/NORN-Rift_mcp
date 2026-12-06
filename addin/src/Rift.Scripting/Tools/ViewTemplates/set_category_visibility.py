# rift-tool: write
# Show or hide categories (or subcategories written 'Category: Subcategory') in a view or a view template. A view whose
# template governs its V/G is refused: change the template instead. inputs: view (default: active view),
# categories [names], visible
target = view_or_template(arg("view"))
visible = arg("visible", required=True)
if not isinstance(visible, bool):
    raise ValueError("visible must be true or false")
tpl = governing_template(target)
cats = [category_or_sub(ref) for ref in arg("categories", required=True)]
for c in cats:
    if not target.CanCategoryBeHidden(c.Id):
        raise ValueError("category '%s' cannot be hidden in '%s'" % (category_label(c), target.Name))
    if template_controls(tpl, vg_parameter(c)):
        raise ValueError("the visibility of '%s' in '%s' is governed by its view template '%s': pass the template as view"
                         % (category_label(c), target.Name, tpl.Name))
changed, unchanged = [], []
with tx("set_category_visibility"):
    for c in cats:
        if target.GetCategoryHidden(c.Id) == (not visible):
            unchanged.append(category_label(c))
            continue
        target.SetCategoryHidden(c.Id, not visible)
        changed.append(category_label(c))
result = {"view": target.Name, "template": target.IsTemplate, "visible": visible, "changed": changed, "unchanged": unchanged}
