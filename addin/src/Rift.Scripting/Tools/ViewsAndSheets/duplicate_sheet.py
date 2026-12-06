# rift-tool: write
# Rebuild a sheet as a new one (Revit's API has no sheet duplication): same title block, number and name given, views
# per `views` (none; duplicates or with_detailing: each view duplicated and placed at the same centre with the same
# viewport type; references only for legends, a model view lives on one sheet), legends placed again as they are,
# schedules placed again, sheet and title block parameters copied (rvt-mcp's duplicate_sheet).
# inputs: sheet, number, name, views=none|references|duplicates|with_detailing, include_schedules=true, include_parameters=true
sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
ref = arg("sheet", required=True)
match = [s for s in sheets if s.SheetNumber == str(ref)]
src = match[0] if len(match) == 1 else find_one(sheets, ref, "sheet")
number = clean_text(arg("number", required=True), 100)
if not number:
    raise ValueError("number is empty")
if any(s.SheetNumber == number for s in sheets):
    raise ValueError("sheet number %s already exists" % number)
name = clean_text(arg("name"), 200) if arg("name") else src.Name
mode = str(arg("views", "none") or "none")
if mode not in ("none", "references", "duplicates", "with_detailing"):
    raise ValueError("views '%s' unknown (none, references, duplicates, with_detailing)" % mode)
include_schedules = bool(arg("include_schedules", True))
include_parameters = bool(arg("include_parameters", True))
option = ViewDuplicateOption.WithDetailing if mode == "with_detailing" else ViewDuplicateOption.Duplicate

src_tbs = list(FilteredElementCollector(doc, src.Id).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsNotElementType())
src_tb = src_tbs[0] if src_tbs else None
tb_type = src_tb.GetTypeId() if src_tb is not None else ElementId.InvalidElementId

legends = []
models = []
if mode != "none":
    for vid in src.GetAllViewports():
        vp = doc.GetElement(vid)
        v = doc.GetElement(vp.ViewId)
        if v is None:
            continue
        if v.ViewType == ViewType.Legend:
            legends.append((vp, v))
        else:
            models.append((vp, v))
if mode == "references" and models:
    raise ValueError("a model view is placed on one sheet only: %d view(s) of sheet %s are already placed (%s); "
                     "use views 'duplicates' or 'with_detailing', or 'none'"
                     % (len(models), src.SheetNumber, ", ".join(sorted(v.Name for _, v in models))[:400]))
if mode in ("duplicates", "with_detailing"):
    refused = [v.Name for _, v in models if not v.CanViewBeDuplicated(option)]
    if refused:
        raise ValueError("Revit cannot duplicate these views with %s: %s" % (mode, ", ".join(sorted(refused))))
schedules = []
if include_schedules:
    for si in FilteredElementCollector(doc, src.Id).OfClass(ScheduleSheetInstance):
        if not si.IsTitleblockRevisionSchedule:
            schedules.append(si)

SKIP = set([iid(ElementId(BuiltInParameter.SHEET_NUMBER)), iid(ElementId(BuiltInParameter.SHEET_NAME)),
            iid(ElementId(BuiltInParameter.VIEW_NAME))])


def copy_values(a, b):
    """Writable parameter values of a onto b, matched by definition; returns how many were copied."""
    n = 0
    for p in a.Parameters:
        try:
            if p.IsReadOnly or not p.HasValue or iid(p.Id) in SKIP:
                continue
            q = b.get_Parameter(p.Definition)
            if q is None or q.IsReadOnly or q.StorageType != p.StorageType:
                continue
            st = p.StorageType
            if st == StorageType.String:
                ok = q.Set(p.AsString() or "")
            elif st == StorageType.Integer:
                ok = q.Set(p.AsInteger())
            elif st == StorageType.Double:
                ok = q.Set(p.AsDouble())
            elif st == StorageType.ElementId:
                ok = q.Set(p.AsElementId())
            else:
                ok = False
            if ok:
                n += 1
        except Exception:
            pass
    return n


warnings = []
created_views = []
created_viewports = []
placed_schedules = []
recentre = []
copied = {"sheet": 0, "titleblock": 0}
with tx("duplicate_sheet"):
    sh = ViewSheet.Create(doc, tb_type)
    sh.SheetNumber = number
    sh.Name = name
    doc.Regenerate()
    new_tbs = list(FilteredElementCollector(doc, sh.Id).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsNotElementType())
    if src_tb is not None and new_tbs:
        try:
            delta = src_tb.Location.Point - new_tbs[0].Location.Point
            if delta.GetLength() > 1e-9:
                ElementTransformUtils.MoveElement(doc, new_tbs[0].Id, delta)
        except Exception:
            warnings.append("title block position not copied")
    if include_parameters:
        copied["sheet"] = copy_values(src, sh)
        if src_tb is not None and new_tbs:
            copied["titleblock"] = copy_values(src_tb, new_tbs[0])
    for vp, v in legends:
        nvp = Viewport.Create(doc, sh.Id, v.Id, vp.GetBoxCenter())
        if nvp is None:
            warnings.append("legend '%s' was not placed" % v.Name)
            continue
        nvp.ChangeTypeId(vp.GetTypeId())
        recentre.append((nvp, vp.GetBoxCenter()))
        created_viewports.append(iid(nvp.Id))
    for vp, v in models:
        nid = v.Duplicate(option)
        created_views.append(iid(nid))
        nvp = Viewport.Create(doc, sh.Id, nid, vp.GetBoxCenter())
        if nvp is None:
            warnings.append("the copy of '%s' is empty and was not placed (Revit places no empty view; try with_detailing)" % v.Name)
            continue
        nvp.ChangeTypeId(vp.GetTypeId())
        try:
            nvp.Rotation = vp.Rotation
        except Exception:
            pass
        recentre.append((nvp, vp.GetBoxCenter()))
        created_viewports.append(iid(nvp.Id))
    doc.Regenerate()
    for nvp, centre in recentre:
        # the viewport type changed after placement: put the box back at the source centre
        nvp.SetBoxCenter(centre)
    for si in schedules:
        # to check in Revit: ScheduleSheetInstance.Point is the point Create expects (the schedule's top left corner)
        ns = ScheduleSheetInstance.Create(doc, sh.Id, si.ScheduleId, si.Point)
        try:
            ns.Rotation = si.Rotation
        except Exception:
            pass
        placed_schedules.append(iid(ns.Id))

result = {"sheet": {"id": iid(sh.Id), "number": sh.SheetNumber, "name": sh.Name},
          "source": {"id": iid(src.Id), "number": src.SheetNumber, "name": src.Name},
          "views": mode, "views_created": listed(created_views), "viewports": listed(created_viewports),
          "legends": len(legends), "schedules": listed(placed_schedules), "parameters_copied": copied,
          "warnings": warnings}
