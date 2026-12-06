# rift-tool: read
# Visibility/Graphics by category of a view or view template: hidden or shown, and whether the view's template governs
# it. Only the categories the view lets you hide are listed. inputs: view (default: active view), category (only this
# one), hidden_only=false, subcategories=false
target = view_or_template(arg("view"))
tpl = governing_template(target)
only = category_or_sub(arg("category")) if arg("category") else None
hidden_only = bool(arg("hidden_only", False))


def row(c):
    try:
        if not target.CanCategoryBeHidden(c.Id):
            return None
        hidden = target.GetCategoryHidden(c.Id)
    except Exception:
        return None
    if hidden_only and not hidden:
        return None
    d = {"id": iid(c.Id), "name": category_label(c), "type": str(c.CategoryType), "hidden": hidden}
    if template_controls(tpl, vg_parameter(c)):
        d["controlled_by_template"] = True
    return d


cats = []
if only is not None:
    cats = [only]
else:
    for c in doc.Settings.Categories:
        cats.append(c)
        if arg("subcategories", False):
            cats.extend(list(c.SubCategories))
rows = [r for r in (row(c) for c in cats) if r is not None]
result = {
    "view": target.Name,
    "template": target.IsTemplate,
    "view_template": tpl.Name if tpl is not None else None,
    "hidden_count": sum(1 for r in rows if r["hidden"]),
    "categories": sorted(rows, key=lambda r: (r["type"], r["name"])),
}
