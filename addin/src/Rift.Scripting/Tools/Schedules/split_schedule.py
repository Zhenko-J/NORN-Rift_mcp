# rift-tool: write
# Split a schedule into segments and place segments on sheets (M8, ADR-043; Revit 2022+ split schedules). A schedule
# that is already split is first merged back into one segment when split is given. place_view_on_sheet places a whole
# schedule. inputs: schedule, segments (count, 2-50) or heights_mm [height of every segment but the last],
# place [{segment (0-based), sheet (number, name or id), x_mm, y_mm}]
vs = schedule(arg("schedule", required=True))
count = arg("segments")
heights = arg("heights_mm")
if count is not None and heights:
    raise ValueError("pass segments or heights_mm, not both")
if count is not None and not (2 <= int(count) <= 50):
    raise ValueError("segments must be between 2 and 50")
if heights is not None and (len(heights) < 1 or any(float(h) <= 0 for h in heights)):
    raise ValueError("heights_mm lists positive heights, one per segment except the last")
sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]


def sheet_of(ref):
    match = [s for s in sheets if s.SheetNumber == str(ref)]
    return match[0] if len(match) == 1 else find_one(sheets, ref, "sheet")


places = []
for item in arg("place") or []:
    if not isinstance(item, dict) or item.get("segment") is None or item.get("sheet") is None:
        raise ValueError("each place is {segment, sheet, x_mm, y_mm}, not %r" % (item,))
    sh = sheet_of(item["sheet"])
    if item.get("x_mm") is not None and item.get("y_mm") is not None:
        point = XYZ(float(item["x_mm"]) / MM, float(item["y_mm"]) / MM, 0)
    else:
        box = sh.Outline
        point = XYZ((box.Min.U + box.Max.U) / 2.0, (box.Min.V + box.Max.V) / 2.0, 0)
    places.append((int(item["segment"]), sh, point))
if count is None and not heights and not places:
    raise ValueError("nothing to do: pass segments, heights_mm or place")

with tx("split_schedule"):
    if count is not None or heights:
        while vs.IsSplit() and vs.GetSegmentCount() > 1:
            vs.MergeSegments(vs.GetSegmentCount() - 1, vs.GetSegmentCount() - 2)
        if count is not None:
            vs.Split(int(count))
        else:
            hs = List[float]()
            for h in heights:
                hs.Add(float(h) / MM)
            vs.Split(hs)
    n = vs.GetSegmentCount() if vs.IsSplit() else 1
    placed = []
    for segment, sh, point in places:
        if not (0 <= segment < n):
            raise ValueError("segment %d does not exist (the schedule has %d)" % (segment, n))
        inst = ScheduleSheetInstance.Create(doc, sh.Id, vs.Id, point, segment) if vs.IsSplit() else ScheduleSheetInstance.Create(doc, sh.Id, vs.Id, point)
        placed.append(iid(inst.Id))

segments = []
for i in range(vs.GetSegmentCount() if vs.IsSplit() else 0):
    segments.append({"segment": i, "height_mm": round(vs.GetSegmentHeight(i) * MM, 1)})
result = {"schedule": vs.Name, "split": bool(vs.IsSplit()), "segments": segments, "placed": listed(placed)}
