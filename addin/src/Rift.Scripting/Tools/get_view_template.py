# rift-tool: read
# One view template: settings, controlled parameters, filters with visibility and overrides, views using it.
t = template(arg("template", required=True))
d = {"id": iid(t.Id), "name": t.Name, "view_type": str(t.ViewType)}
for attr in ("Scale", "DetailLevel", "Discipline", "DisplayStyle"):
    try:
        d[attr.lower() if attr == "Scale" else re.sub(r"(?<!^)(?=[A-Z])", "_", attr).lower()] = str(getattr(t, attr)) if attr != "Scale" else t.Scale
    except Exception:
        pass
d["controlled_parameters"] = template_parameter_names(t)
filters = []
try:
    for fid in t.GetFilters():
        f = doc.GetElement(fid)
        o = t.GetFilterOverrides(fid)
        fd = {"id": iid(fid), "name": name_of(f), "visible": t.GetFilterVisibility(fid)}
        try:
            fd["enabled"] = t.GetIsFilterEnabled(fid)
        except Exception:
            pass
        fd["halftone"] = o.Halftone
        fd["transparency"] = o.Transparency
        fd["projection_line_color"] = rgb(o.ProjectionLineColor)
        fd["surface_foreground_color"] = rgb(o.SurfaceForegroundPatternColor)
        filters.append(fd)
except Exception:
    pass
d["filters"] = filters
d["views_using"] = sorted([v.Name for v in views(False) if iid(v.ViewTemplateId) == iid(t.Id)], key=str)
result = d
