# rift-tool: write
# Remove a filter from a view or a view template; the filter element itself is kept, and its settings in that view are
# returned so that apply_filter_to_view and set_filter_overrides can restore them. inputs: filter, view
f = find_one(collect(FilterElement), arg("filter", required=True), "filter")
target = view_or_template(arg("view", required=True))
tpl = governing_template(target)
if template_controls(tpl, getattr(BuiltInParameter, "VIS_GRAPHICS_FILTERS", None)):
    raise ValueError("the filters of '%s' are governed by its view template '%s': pass the template as view" % (target.Name, tpl.Name))
if f.Id not in list(target.GetFilters()):
    raise ValueError("filter '%s' is not applied to '%s'" % (name_of(f), target.Name))
o = target.GetFilterOverrides(f.Id)
previous = {
    "visible": target.GetFilterVisibility(f.Id),
    "halftone": o.Halftone,
    "transparency": o.Transparency,
    "projection_line_color": rgb(o.ProjectionLineColor),
    "surface_foreground_color": rgb(o.SurfaceForegroundPatternColor),
}
try:
    previous["enabled"] = target.GetIsFilterEnabled(f.Id)
except Exception:
    pass
with tx("remove_filter_from_view"):
    target.RemoveFilter(f.Id)
result = {"filter": name_of(f), "view": target.Name, "template": target.IsTemplate, "filter_kept": True, "previous": previous}
