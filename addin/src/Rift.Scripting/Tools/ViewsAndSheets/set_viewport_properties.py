# rift-tool: write
# Viewports on a sheet: viewport type (title style), title position (label offset) and line length in sheet mm, rotation
# on the sheet, detail number; only the keys passed change (place_view_on_sheet places them, arrange_viewports moves
# them) (M8, ADR-043). inputs: sheet, viewports, type, label_offset_mm, label_line_length_mm, rotation, detail_number
CAP = 200
# ViewportRotation.None is spelt through getattr: None is a keyword in Python
ROT = {"none": getattr(ViewportRotation, "None"), "clockwise": ViewportRotation.Clockwise,
       "counterclockwise": ViewportRotation.Counterclockwise}

sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
ref = arg("sheet", required=True)
match = [s for s in sheets if s.SheetNumber == str(ref)]
sh = match[0] if len(match) == 1 else find_one(sheets, ref, "sheet")
on_sheet = [doc.GetElement(i) for i in sh.GetAllViewports()]
if not on_sheet:
    raise ValueError("sheet %s has no viewport" % sh.SheetNumber)


def viewport(r):
    """A viewport of this sheet by its id, or by the id or name of the view it shows."""
    if is_id(r):
        for vp in on_sheet:
            if iid(vp.Id) == int(r) or iid(vp.ViewId) == int(r):
                return vp
    for vp in on_sheet:
        if name_of(doc.GetElement(vp.ViewId)) == str(r):
            return vp
    raise ValueError("no viewport of sheet %s shows '%s'" % (sh.SheetNumber, r))


refs = arg("viewports") or []
vps = [viewport(r) for r in refs] if refs else on_sheet
new_type = None
if arg("type"):
    # Viewport types carry no category: the types a viewport accepts come from Revit itself (GetValidTypes).
    seen = set()
    cands = []
    for vp in vps:
        for i in vp.GetValidTypes():
            t = doc.GetElement(i)
            if t is not None and iid(i) not in seen:
                seen.add(iid(i))
                cands.append(t)
    try:
        new_type = find_one(cands, arg("type"), "viewport type")
    except ValueError as e:
        raise ValueError("%s; the viewport types of this sheet are: %s"
                         % (e, ", ".join("%s (%d)" % (name_of(t), iid(t.Id)) for t in cands[:40]) or "none"))
offset = arg("label_offset_mm")
if offset is not None:
    offset = list(offset)
    if len(offset) != 2:
        raise ValueError("label_offset_mm is [x, y] sheet mm")
line_len = arg("label_line_length_mm")
if line_len is not None and float(line_len) < 0:
    raise ValueError("label_line_length_mm cannot be negative")
rot = arg("rotation")
if rot is not None and rot not in ROT:
    raise ValueError("rotation must be none, clockwise or counterclockwise, not '%s'" % rot)
number = clean_text(arg("detail_number"), 50) if arg("detail_number") is not None else None
if number is not None:
    if len(vps) != 1:
        raise ValueError("detail_number names one viewport (%d given)" % len(vps))
    taken = [vp for vp in on_sheet if iid(vp.Id) != iid(vps[0].Id)
             and (vp.get_Parameter(BuiltInParameter.VIEWPORT_DETAIL_NUMBER).AsString() or "") == number]
    if taken:
        raise ValueError("detail number '%s' is already used on sheet %s" % (number, sh.SheetNumber))
if new_type is None and offset is None and line_len is None and rot is None and number is None:
    raise ValueError("nothing to change: pass type, label_offset_mm, label_line_length_mm, rotation or detail_number")


def state(vp):
    lo = vp.LabelOffset
    return {"id": iid(vp.Id), "view": name_of(doc.GetElement(vp.ViewId)), "type": name_of(doc.GetElement(vp.GetTypeId())),
            "label_offset_mm": [round(lo.X * MM, 1), round(lo.Y * MM, 1)],
            "label_line_length_mm": round(vp.LabelLineLength * MM, 1), "rotation": str(vp.Rotation),
            "detail_number": vp.get_Parameter(BuiltInParameter.VIEWPORT_DETAIL_NUMBER).AsString()}


before = [state(vp) for vp in vps[:CAP]]
with tx("set_viewport_properties"):
    for vp in vps:
        try:
            if new_type is not None:
                vp.ChangeTypeId(new_type.Id)
            if offset is not None:
                vp.LabelOffset = XYZ(float(offset[0]) / MM, float(offset[1]) / MM, 0.0)
            if line_len is not None:
                vp.LabelLineLength = float(line_len) / MM
            if rot is not None:
                vp.Rotation = ROT[rot]
            if number is not None:
                set_param(vp.get_Parameter(BuiltInParameter.VIEWPORT_DETAIL_NUMBER), number)
        except Exception as e:
            raise ValueError("viewport %d: Revit refused the change (%s)" % (iid(vp.Id), e))
    doc.Regenerate()

after = dict((iid(vp.Id), state(vp)) for vp in vps[:CAP])
result = {"sheet": sh.SheetNumber, "changed": listed([iid(vp.Id) for vp in vps]),
          "changes": [{"id": b["id"], "before": b, "after": after.get(b["id"])} for b in before]}
