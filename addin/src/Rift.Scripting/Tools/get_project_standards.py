# rift-tool: read
# The project's standards and settings, one kind at a time, paged (M8, ADR-043): line styles, line patterns, fill
# patterns, object styles, project units, text types, dimension types, arrowheads, phase filters, global parameters,
# browser organisation, project location (true north, named sites, site), starting view. The Line Weights table
# and the snaps are not exposed by Revit's API: the kind line_weights answers the weight numbers the styles use.
# inputs: kind, name (part of the name, case ignored), category (object_styles: only this category), limit, offset
KINDS = ("line_styles", "line_patterns", "fill_patterns", "object_styles", "line_weights", "units", "text_types",
         "dimension_types", "arrowheads", "phase_filters", "global_parameters", "browser_organization",
         "project_location", "starting_view")
kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be one of %s, not %r" % (", ".join(KINDS), kind))
name_part = (arg("name") or "").strip().lower()
cat_ref = arg("category")


def wanted(n):
    return not name_part or name_part in (n or "").lower()


def pattern_name(pid):
    if pid is None or iid(pid) <= 0:
        return "Solid"
    el = doc.GetElement(pid)
    return name_of(el) if el is not None else None


def weight(c, gst):
    try:
        w = c.GetLineWeight(gst)
        return int(w) if w is not None else None
    except Exception:
        return None


def style_row(c, parent=None):
    d = {"id": iid(c.Id), "name": c.Name, "category": parent.Name if parent is not None else None,
         "projection_weight": weight(c, GraphicsStyleType.Projection), "cut_weight": weight(c, GraphicsStyleType.Cut),
         "color": rgb(c.LineColor), "projection_pattern": pattern_name(c.GetLinePatternId(GraphicsStyleType.Projection)),
         "cut_pattern": pattern_name(c.GetLinePatternId(GraphicsStyleType.Cut))}
    try:
        d["material"] = c.Material.Name if c.Material is not None else None
    except Exception:
        d["material"] = None
    return d


def spec_label(s):
    try:
        return LabelUtils.GetLabelForSpec(s)
    except Exception:
        return s.TypeId


def unit_label(u):
    try:
        return LabelUtils.GetLabelForUnit(u)
    except Exception:
        return u.TypeId


def bip_value(el, bip_name):
    try:
        p = el.get_Parameter(getattr(BuiltInParameter, bip_name))
    except Exception:
        return None
    if p is None:
        return None
    v = param_value(p)
    return v.get("value_name") or v.get("display") if p.StorageType == StorageType.ElementId else v.get("value")


def color_int(v):
    if v is None:
        return None
    v = int(v)
    return [v & 255, (v >> 8) & 255, (v >> 16) & 255]


rows = []
extra = {}
if kind == "line_styles":
    lines_cat = Category.GetCategory(doc, BuiltInCategory.OST_Lines)
    for c in lines_cat.SubCategories:
        if wanted(c.Name):
            rows.append(style_row(c, lines_cat))
elif kind == "line_patterns":
    for lp in collect(LinePatternElement):
        if not wanted(lp.Name):
            continue
        segs = []
        for s in lp.GetLinePattern().GetSegments():
            segs.append({"kind": str(s.Type).lower(), "length_mm": round(s.Length * MM, 3)})
        rows.append({"id": iid(lp.Id), "name": lp.Name, "segments": segs})
elif kind == "fill_patterns":
    for fp in collect(FillPatternElement):
        p = fp.GetFillPattern()
        if not wanted(p.Name):
            continue
        grids = []
        for g in p.GetFillGrids():
            grids.append({"angle_deg": round(math.degrees(g.Angle), 4), "origin_mm": [round(g.Origin.U * MM, 3), round(g.Origin.V * MM, 3)],
                          "shift_mm": round(g.Shift * MM, 3), "offset_mm": round(g.Offset * MM, 3),
                          "segments_mm": [round(x * MM, 3) for x in g.GetSegments()]})
        rows.append({"id": iid(fp.Id), "name": p.Name, "target": str(p.Target).lower(), "solid": bool(p.IsSolidFill),
                     "orientation": str(p.HostOrientation), "grids": grids})
elif kind in ("object_styles", "line_weights"):
    only = category(cat_ref) if cat_ref else None
    for c in doc.Settings.Categories:
        if only is not None and iid(c.Id) != iid(only.Id):
            continue
        if kind == "object_styles" and c.CategoryType == CategoryType.Internal:
            continue
        if wanted(c.Name):
            rows.append(style_row(c))
        for s in c.SubCategories:
            if wanted(s.Name) or (only is not None and not name_part):
                rows.append(style_row(s, c))
    if kind == "line_weights":
        used = {}
        for r in rows:
            for k in ("projection_weight", "cut_weight"):
                if r.get(k):
                    used[r[k]] = used.get(r[k], 0) + 1
        rows = [{"id": w, "weight": w, "styles_using_it": n} for w, n in sorted(used.items())]
        extra["note"] = ("Revit's API does not expose the Line Weights table (pen widths per scale): these are the "
                         "weight numbers the object and line styles use; read the widths in Manage > Additional Settings")
elif kind == "units":
    units = doc.GetUnits()
    for s in Units.GetModifiableSpecs():
        label = spec_label(s)
        if not wanted(label) and not wanted(s.TypeId):
            continue
        fo = units.GetFormatOptions(s)
        u = fo.GetUnitTypeId()
        d = {"id": len(rows), "spec": s.TypeId, "label": label, "unit": u.TypeId, "unit_label": unit_label(u),
             "accuracy": fo.Accuracy, "use_default": bool(fo.UseDefault)}
        try:
            sym = fo.GetSymbolTypeId()
            d["symbol"] = None if sym.Empty() else LabelUtils.GetLabelForSymbol(sym)
        except Exception:
            d["symbol"] = None
        for key, prop in (("suppress_trailing_zeros", "SuppressTrailingZeros"), ("suppress_leading_zeros", "SuppressLeadingZeros"),
                          ("suppress_spaces", "SuppressSpaces"), ("plus_prefix", "UsePlusPrefix"),
                          ("digit_grouping", "UseDigitGrouping")):
            try:
                d[key] = bool(getattr(fo, prop))
            except Exception:
                d[key] = None
        rows.append(d)
    extra["decimal_symbol"] = str(units.DecimalSymbol)
    extra["digit_grouping_symbol"] = str(units.DigitGroupingSymbol)
    extra["digit_grouping_amount"] = str(units.DigitGroupingAmount)
elif kind == "text_types":
    for t in collect(TextNoteType):
        n = name_of(t)
        if not wanted(n):
            continue
        size = t.get_Parameter(BuiltInParameter.TEXT_SIZE)
        rows.append({"id": iid(t.Id), "name": n, "font": bip_value(t, "TEXT_FONT"),
                     "size_mm": round(size.AsDouble() * MM, 3) if size is not None else None,
                     "width_factor": bip_value(t, "TEXT_WIDTH_SCALE"), "bold": bip_value(t, "TEXT_STYLE_BOLD"),
                     "italic": bip_value(t, "TEXT_STYLE_ITALIC"), "underline": bip_value(t, "TEXT_STYLE_UNDERLINE"),
                     "color": color_int(bip_value(t, "LINE_COLOR")), "line_weight": bip_value(t, "LINE_PEN"),
                     "background": bip_value(t, "TEXT_BACKGROUND"), "leader_arrowhead": bip_value(t, "LEADER_ARROWHEAD")})
elif kind == "dimension_types":
    for t in collect(DimensionType):
        n = name_of(t)
        if not wanted(n):
            continue
        d = {"id": iid(t.Id), "name": n, "style": str(t.StyleType), "font": bip_value(t, "TEXT_FONT"),
             "text_size": bip_value(t, "TEXT_SIZE"), "color": color_int(bip_value(t, "LINE_COLOR")),
             "line_weight": bip_value(t, "LINE_PEN"), "tick_mark": bip_value(t, "DIM_LEADER_ARROWHEAD"),
             "prefix": t.Prefix, "suffix": t.Suffix}
        try:
            fo = t.GetUnitsFormatOptions()
            d["units"] = {"use_project": bool(fo.UseDefault), "unit": None if fo.UseDefault else fo.GetUnitTypeId().TypeId,
                          "accuracy": None if fo.UseDefault else fo.Accuracy}
        except Exception:
            d["units"] = None
        rows.append(d)
elif kind == "arrowheads":
    for t in FilteredElementCollector(doc).WhereElementIsElementType():
        if t.get_Parameter(BuiltInParameter.ARROW_TYPE) is None:
            continue
        n = name_of(t)
        if not wanted(n):
            continue
        size = t.get_Parameter(BuiltInParameter.ARROW_SIZE)
        rows.append({"id": iid(t.Id), "name": n, "style": bip_value(t, "ARROW_TYPE"),
                     "size_mm": round(size.AsDouble() * MM, 3) if size is not None and size.StorageType == StorageType.Double else None,
                     "filled": bip_value(t, "ARROW_FILLED"), "closed": bip_value(t, "ARROW_CLOSED")})
elif kind == "phase_filters":
    STATUSES = (("new", ElementOnPhaseStatus.New), ("existing", ElementOnPhaseStatus.Existing),
                ("demolished", ElementOnPhaseStatus.Demolished), ("temporary", ElementOnPhaseStatus.Temporary))
    for pf in collect(PhaseFilter):
        if not wanted(pf.Name):
            continue
        rows.append({"id": iid(pf.Id), "name": pf.Name, "is_default": bool(pf.IsDefault),
                     "presentation": dict((k, str(pf.GetPhaseStatusPresentation(s))) for k, s in STATUSES)})
    extra["phases"] = [{"id": iid(p.Id), "name": p.Name} for p in doc.Phases]
    extra["note"] = "Revit's API cannot create a phase (Manage > Phases); phase filters can be created and set"
elif kind == "global_parameters":
    if GlobalParametersManager.AreGlobalParametersAllowed(doc):
        for gid in GlobalParametersManager.GetGlobalParametersOrdered(doc):
            gp = doc.GetElement(gid)
            n = gp.GetDefinition().Name
            if not wanted(n):
                continue
            spec = gp.GetDefinition().GetDataType()
            value = gp.GetValue()
            v = None
            if isinstance(value, DoubleParameterValue):
                v = round(value.Value * MM, 6) if spec == SpecTypeId.Length else value.Value
            elif isinstance(value, IntegerParameterValue):
                v = value.Value
            elif isinstance(value, StringParameterValue):
                v = value.Value
            elif isinstance(value, ElementIdParameterValue):
                v = iid(value.Value)
            rows.append({"id": iid(gp.Id), "name": n, "spec": spec.TypeId, "value": v,
                         "unit": "mm" if spec == SpecTypeId.Length else None, "formula": gp.GetFormula() or None,
                         "reporting": bool(gp.IsReporting), "driven_by_dimension": bool(gp.IsDrivenByDimension),
                         "labelled_dimensions": sorted(iid(i) for i in gp.GetLabeledDimensions()),
                         "affected_elements": len(gp.GetAffectedElements())})
    else:
        extra["note"] = "this document cannot hold global parameters (a family document?)"
elif kind == "browser_organization":
    for label, getter in (("views", BrowserOrganization.GetCurrentBrowserOrganizationForViews),
                          ("sheets", BrowserOrganization.GetCurrentBrowserOrganizationForSheets),
                          ("schedules", BrowserOrganization.GetCurrentBrowserOrganizationForSchedules)):
        try:
            org = getter(doc)
        except Exception:
            org = None
        if org is None:
            continue
        sort_id = org.SortingParameterId
        sort_name = None
        if sort_id is not None and iid(sort_id) != -1:
            try:
                sort_name = LabelUtils.GetLabelFor(System.Enum.ToObject(BuiltInParameter, iid(sort_id))) if iid(sort_id) < 0 else name_of(doc.GetElement(sort_id))
            except Exception:
                sort_name = str(iid(sort_id))
        rows.append({"id": len(rows), "browser": label, "name": name_of(org), "sorted_by": sort_name,
                     "order": str(org.SortingOrder)})
elif kind == "project_location":
    active = doc.ActiveProjectLocation
    for loc in doc.ProjectLocations:
        pos = loc.GetProjectPosition(XYZ.Zero)
        rows.append({"id": iid(loc.Id), "name": loc.Name, "active": iid(loc.Id) == iid(active.Id),
                     "angle_to_true_north_deg": round(math.degrees(pos.Angle), 6),
                     "east_west_mm": round(pos.EastWest * MM, 1), "north_south_mm": round(pos.NorthSouth * MM, 1),
                     "elevation_mm": round(pos.Elevation * MM, 1)})
    site = doc.SiteLocation
    extra["site"] = {"place_name": site.PlaceName, "latitude_deg": round(math.degrees(site.Latitude), 6),
                     "longitude_deg": round(math.degrees(site.Longitude), 6), "time_zone": site.TimeZone,
                     "elevation_mm": round(site.Elevation * MM, 1), "weather_station": site.WeatherStationName}
elif kind == "starting_view":
    svs = StartingViewSettings.GetStartingViewSettings(doc)
    vid = svs.ViewId
    v = doc.GetElement(vid) if vid is not None and iid(vid) > 0 else None
    rows.append({"id": iid(vid) if v is not None else 0, "view": name_of(v) if v is not None else None,
                 "view_type": str(v.ViewType) if v is not None else None})

result = page(rows, key=lambda r: (str(r.get("name") or r.get("label") or r.get("browser") or ""), r.get("id")), order="name",
              name="items")
result["kind"] = kind
result.update(extra)
