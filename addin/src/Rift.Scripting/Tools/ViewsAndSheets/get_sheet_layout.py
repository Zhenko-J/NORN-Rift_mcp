# rift-tool: read
# The layout of a sheet in sheet millimetres: title block (paper size, position), viewports (box, centre, title, scale,
# rotation, pinned), legends and schedules placed (rvt-mcp's get_viewport_geometry + analyze_sheet_layout).
# inputs: sheet (number, name or id), limit, offset (on the placements)
sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
ref = arg("sheet", required=True)
match = [s for s in sheets if s.SheetNumber == str(ref)]
sh = match[0] if len(match) == 1 else find_one(sheets, ref, "sheet")


def uv_mm(x, y):
    return [round(x * MM, 1), round(y * MM, 1)]


def outline_mm(o):
    if o is None:
        return None
    a, b = o.MinimumPoint, o.MaximumPoint
    return {"min": uv_mm(a.X, a.Y), "max": uv_mm(b.X, b.Y),
            "width": round((b.X - a.X) * MM, 1), "height": round((b.Y - a.Y) * MM, 1)}


def box_mm(bb):
    if bb is None:
        return None
    return {"min": uv_mm(bb.Min.X, bb.Min.Y), "max": uv_mm(bb.Max.X, bb.Max.Y),
            "width": round((bb.Max.X - bb.Min.X) * MM, 1), "height": round((bb.Max.Y - bb.Min.Y) * MM, 1)}


def length_mm(el, bip):
    try:
        p = el.get_Parameter(bip)
        if p is not None and p.HasValue:
            return round(p.AsDouble() * MM, 1)
    except Exception:
        pass
    return None


titleblocks = []
for tb in FilteredElementCollector(doc, sh.Id).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsNotElementType():
    t = doc.GetElement(tb.GetTypeId())
    d = {"id": iid(tb.Id), "type": name_of(t), "family": name_of(family_of(t)) if t is not None else None,
         "paper_width_mm": length_mm(tb, BuiltInParameter.SHEET_WIDTH),
         "paper_height_mm": length_mm(tb, BuiltInParameter.SHEET_HEIGHT)}
    try:
        d["box"] = box_mm(tb.get_BoundingBox(sh))
    except Exception:
        d["box"] = None
    try:
        loc = tb.Location
        d["origin_mm"] = uv_mm(loc.Point.X, loc.Point.Y)
    except Exception:
        pass
    titleblocks.append(d)

rows = []
for vid in sh.GetAllViewports():
    vp = doc.GetElement(vid)
    v = doc.GetElement(vp.ViewId)
    if v is None:
        continue
    c = vp.GetBoxCenter()
    d = {"id": iid(vp.Id), "kind": "legend" if v.ViewType == ViewType.Legend else "viewport",
         "view": {"id": iid(v.Id), "name": v.Name, "view_type": str(v.ViewType)},
         "viewport_type": name_of(doc.GetElement(vp.GetTypeId())),
         "center_mm": uv_mm(c.X, c.Y), "box": outline_mm(vp.GetBoxOutline()),
         "rotation": str(vp.Rotation), "pinned": bool(vp.Pinned)}
    try:
        d["label"] = outline_mm(vp.GetLabelOutline())
    except Exception:
        d["label"] = None
    try:
        d["scale"] = v.Scale
    except Exception:
        d["scale"] = None
    p = vp.get_Parameter(BuiltInParameter.VIEWPORT_DETAIL_NUMBER)
    d["detail_number"] = p.AsString() if p is not None else None
    p = v.get_Parameter(BuiltInParameter.VIEW_DESCRIPTION)
    d["title_on_sheet"] = p.AsString() if p is not None else None
    rows.append(d)

for si in FilteredElementCollector(doc, sh.Id).OfClass(ScheduleSheetInstance):
    if si.IsTitleblockRevisionSchedule:
        continue
    vs = doc.GetElement(si.ScheduleId)
    d = {"id": iid(si.Id), "kind": "schedule", "view": {"id": iid(si.ScheduleId), "name": name_of(vs), "view_type": "Schedule"},
         "point_mm": uv_mm(si.Point.X, si.Point.Y), "rotation": str(si.Rotation), "pinned": bool(si.Pinned)}
    try:
        d["box"] = box_mm(si.get_BoundingBox(sh))
    except Exception:
        d["box"] = None
    rows.append(d)

outline = sh.Outline
counts = {"viewport": 0, "legend": 0, "schedule": 0}
for r in rows:
    counts[r["kind"]] += 1
result = page(rows, key=lambda d: d["id"], order="id", name="placements")
result.update({
    "sheet": {"id": iid(sh.Id), "number": sh.SheetNumber, "name": sh.Name, "placeholder": sh.IsPlaceholder,
              "outline": {"min": uv_mm(outline.Min.U, outline.Min.V), "max": uv_mm(outline.Max.U, outline.Max.V)}},
    "titleblocks": titleblocks, "counts": counts, "units": "mm on the sheet, origin at the sheet's lower left",
})
