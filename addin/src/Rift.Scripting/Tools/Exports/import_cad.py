# rift-tool: write
# Link (default) or import a DWG or DXF file into a view (rvt-mcp's import_cad_to_view); the server has checked the
# path (absolute, .dwg/.dxf, existing). inputs: path, view, link=true, placement, unit, colors, layers, this_view_only
path = str(arg("path", required=True))
v = require_document_view(arg("view"))
bad_views = ("Schedule", "PanelSchedule", "ProjectBrowser", "SystemBrowser", "Internal", "Undefined", "Report",
             "ColumnSchedule", "CostReport", "LoadsReport", "PresureLossReport")
if str(v.ViewType) in bad_views:
    raise ValueError("view '%s' (%s) cannot receive a CAD file: pass a plan, section, elevation, 3D, drafting view "
                     "or sheet" % (v.Name, v.ViewType))
do_link = bool(arg("link", True))
placement = str(arg("placement", "origin") or "origin")
unit = str(arg("unit", "auto") or "auto")
colors = str(arg("colors", "preserve") or "preserve")
layers = str(arg("layers", "all") or "all")
this_view_only = bool(arg("this_view_only", False))
if this_view_only and isinstance(v, View3D):
    raise ValueError("this_view_only needs a 2D view; view '%s' is a 3D view" % v.Name)

# to check in Revit: ImportPlacement.Site is the 'project base point' placement in 2026
placements = {"origin": "Origin", "center": "Centered", "shared": "Shared", "base_point": "Site"}
units = {"auto": "Default", "mm": "Millimeter", "cm": "Centimeter", "m": "Meter", "inch": "Inch", "foot": "Foot"}
color_modes = {"preserve": "Preserved", "black_white": "BlackAndWhite", "invert": "Inverted"}
if placement not in placements:
    raise ValueError("placement must be one of %s" % ", ".join(sorted(placements)))
if unit not in units:
    raise ValueError("unit must be one of %s" % ", ".join(sorted(units)))
if colors not in color_modes:
    raise ValueError("colors must be one of %s" % ", ".join(sorted(color_modes)))
if layers not in ("all", "visible"):
    raise ValueError("layers must be all or visible")

opts = DWGImportOptions()
opts.Placement = getattr(ImportPlacement, placements[placement])
opts.Unit = getattr(ImportUnit, units[unit])
opts.ColorMode = getattr(ImportColorMode, color_modes[colors])
opts.VisibleLayersOnly = layers == "visible"
opts.ThisViewOnly = this_view_only

# to check in Revit: doc.Link / doc.Import return the tuple (ok, element id) in IronPython 3.4
with tx("import_cad"):
    try:
        if do_link:
            ok, new_id = doc.Link(path, opts, v)
        else:
            ok, new_id = doc.Import(path, opts, v)
    except Exception as e:
        raise ValueError("Revit could not %s the file: %s" % ("link" if do_link else "import", getattr(e, "Message", e)))
    if not ok or new_id is None or iid(new_id) <= 0:
        raise ValueError("Revit did not %s the file (no element created)" % ("link" if do_link else "import"))
    doc.Regenerate()
    inst = doc.GetElement(new_id)
    linked = bool(inst.IsLinked) if isinstance(inst, ImportInstance) else do_link
    type_id = iid(inst.GetTypeId()) if inst is not None else None
    origin = None
    try:
        origin = pt_mm(inst.GetTotalTransform().Origin)
    except Exception:
        pass
result = {"id": iid(new_id), "name": name_of(inst) if inst is not None else None, "type_id": type_id,
          "linked": linked, "view": {"id": iid(v.Id), "name": v.Name}, "this_view_only": this_view_only,
          "placement": placement, "unit": unit, "colors": colors, "layers": layers, "origin_mm": origin}
