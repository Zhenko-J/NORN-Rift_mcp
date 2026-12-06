# rift-tool: read
# Print settings, view/sheet sets and named export setups (DWG, DGN; DWF when the API has them) of the document
# (rvt-mcp's get_print_settings + list_export_settings). inputs: kind=all|print|sheet_set|dwg|dgn|dwf, limit, offset
KINDS = ("all", "print", "sheet_set", "dwg", "dgn", "dwf")
kind = str(arg("kind", "all") or "all")
if kind not in KINDS:
    raise ValueError("kind '%s' unknown (%s)" % (kind, ", ".join(KINDS)))


def want(k):
    return kind == "all" or kind == k


def safe(fn):
    try:
        v = fn()
    except Exception:
        return None
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


def print_parameters(pp):
    if pp is None:
        return None
    return {"paper_size": safe(lambda: pp.PaperSize.Name), "orientation": safe(lambda: pp.PageOrientation),
            "placement": safe(lambda: pp.PaperPlacement), "zoom_type": safe(lambda: pp.ZoomType),
            "zoom": safe(lambda: pp.Zoom), "hidden_line_views": safe(lambda: pp.HiddenLineViews),
            "color_depth": safe(lambda: pp.ColorDepth), "raster_quality": safe(lambda: pp.RasterQuality),
            "hide_ref_work_planes": safe(lambda: pp.HideReforWorkPlanes), "hide_scope_boxes": safe(lambda: pp.HideScopeBoxes),
            "hide_crop_boundaries": safe(lambda: pp.HideCropBoundaries), "view_links_in_blue": safe(lambda: pp.ViewLinksinBlue)}


rows = []
current = None
notes = []
if want("print"):
    pm = doc.PrintManager
    current = {"printer": safe(lambda: pm.PrinterName), "print_range": safe(lambda: pm.PrintRange),
               "print_to_file": safe(lambda: pm.PrintToFile), "combined_file": safe(lambda: pm.CombinedFile)}
    try:
        cps = pm.PrintSetup.CurrentPrintSetting
        current["print_setting"] = name_of(cps) if isinstance(cps, PrintSetting) else "<in-session>"
        current["parameters"] = print_parameters(cps.PrintParameters)
    except Exception as e:
        current["parameters"] = None
        notes.append("current print parameters unreadable: %s" % e)
    try:
        cvs = pm.ViewSheetSetting.CurrentViewSheetSet
        current["view_sheet_set"] = name_of(cvs) if isinstance(cvs, ViewSheetSet) else "<in-session>"
    except Exception:
        pass
    for ps in collect(PrintSetting):
        try:
            params = print_parameters(ps.PrintParameters)
        except Exception:
            params = None
        rows.append({"kind": "print", "id": iid(ps.Id), "name": name_of(ps), "parameters": params})

if want("sheet_set"):
    for s in collect(ViewSheetSet):
        members = []
        for v in s.Views:
            if isinstance(v, ViewSheet):
                members.append({"id": iid(v.Id), "number": v.SheetNumber, "name": v.Name})
            else:
                members.append({"id": iid(v.Id), "name": v.Name, "view_type": str(v.ViewType)})
        rows.append({"kind": "sheet_set", "id": iid(s.Id), "name": name_of(s), "count": len(members),
                     "sheets": sum(1 for m in members if "number" in m), "views": members[:200],
                     "views_truncated": len(members) > 200})

if want("dwg"):
    for st in collect(ExportDWGSettings):
        d = {"kind": "dwg", "id": iid(st.Id), "name": name_of(st)}
        try:
            o = st.GetDWGExportOptions()
            d["options"] = {"file_version": safe(lambda: o.FileVersion), "target_unit": safe(lambda: o.TargetUnit),
                            "shared_coords": safe(lambda: o.SharedCoords), "solids": safe(lambda: o.ExportOfSolids),
                            "layer_mapping": safe(lambda: o.LayerMapping), "merged_views": safe(lambda: o.MergedViews),
                            "colors": safe(lambda: o.Colors), "line_scaling": safe(lambda: o.LineScaling),
                            "hide_scope_box": safe(lambda: o.HideScopeBox), "hide_unreferenced_view_tags": safe(lambda: o.HideUnreferenceViewTags)}
        except Exception as e:
            d["options"] = None
            d["note"] = "options unreadable: %s" % e
        rows.append(d)

if want("dgn"):
    for st in collect(ExportDGNSettings):
        d = {"kind": "dgn", "id": iid(st.Id), "name": name_of(st)}
        try:
            o = st.GetDGNExportOptions()
            d["options"] = {"file_version": safe(lambda: o.FileVersion), "target_unit": safe(lambda: o.TargetUnit),
                            "shared_coords": safe(lambda: o.SharedCoords), "layer_mapping": safe(lambda: o.LayerMapping),
                            "merged_views": safe(lambda: o.MergedViews), "seed_name": safe(lambda: o.SeedName)}
        except Exception as e:
            d["options"] = None
            d["note"] = "options unreadable: %s" % e
        rows.append(d)

if want("dwf"):
    # Revit keeps no named DWF export setup element in the API: DWF options are built per export (export_dwf).
    notes.append("dwf: Revit's API has no saved DWF export setup; options are given at export time (export_dwf)")

result = page(rows, key=lambda d: (d["kind"], str(d["name"] or "").lower(), d["id"]), order="kind,name", name="setups")
result.update({"kind": kind, "current_print": current, "notes": notes})
