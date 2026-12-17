# rift-tool: write
# Move viewports on a sheet: to given centre positions (sheet mm), or aligned on a reference viewport by an edge or a
# centre; box_type box = the viewport with its title, model = the view's box alone (rvt-mcp's align_viewports).
# inputs: sheet, positions [{viewport or view, x_mm, y_mm}] | align + reference + viewports, box_type=box
ALIGNS = ("left", "right", "top", "bottom", "center_x", "center_y", "center")
sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
ref = arg("sheet", required=True)
match = [s for s in sheets if s.SheetNumber == str(ref)]
sh = match[0] if len(match) == 1 else find_one(sheets, ref, "sheet")
on_sheet = [doc.GetElement(i) for i in sh.GetAllViewports()]
if not on_sheet:
    raise ValueError("sheet %s has no viewport" % sh.SheetNumber)


def viewport(r):
    """A viewport of this sheet by its id, or by the id or name of the view it shows."""
    if r is None or r == "":
        raise bad_argument("a viewport or view is required")
    if is_id(r):
        for vp in on_sheet:
            if iid(vp.Id) == int(r) or iid(vp.ViewId) == int(r):
                return vp
    text = str(r)
    found = [vp for vp in on_sheet if doc.GetElement(vp.ViewId).Name == text]
    if not found:
        found = [vp for vp in on_sheet if doc.GetElement(vp.ViewId).Name.lower() == text.lower()]
    if len(found) == 1:
        return found[0]
    raise ValueError("no single viewport of sheet %s shows '%s'" % (sh.SheetNumber, text))


box_type = str(arg("box_type", "box") or "box")
if box_type not in ("box", "model"):
    raise ValueError("box_type '%s' unknown (box, model)" % box_type)
positions = arg("positions")
align = arg("align")
if bool(positions) == bool(align):
    raise ValueError("give either positions or align (with reference)")


def extents(vp):
    """(min x, min y, max x, max y) in feet on the sheet."""
    o = vp.GetBoxOutline()
    lo, hi = o.MinimumPoint, o.MaximumPoint
    x0, y0, x1, y1 = lo.X, lo.Y, hi.X, hi.Y
    if box_type == "box":
        # to check in Revit: whether GetBoxOutline already includes the viewport title; the union covers both cases
        try:
            lab = vp.GetLabelOutline()
            if lab is not None and not lab.IsEmpty:
                x0, y0 = min(x0, lab.MinimumPoint.X), min(y0, lab.MinimumPoint.Y)
                x1, y1 = max(x1, lab.MaximumPoint.X), max(y1, lab.MaximumPoint.Y)
        except Exception:
            pass
    return x0, y0, x1, y1


moves = []
if positions:
    for p in positions:
        if not isinstance(p, dict):
            raise ValueError("each position is {viewport or view, x_mm, y_mm}")
        vp = viewport(p.get("viewport", p.get("view")))
        if p.get("x_mm") is None or p.get("y_mm") is None:
            raise ValueError("position of '%s' needs x_mm and y_mm" % doc.GetElement(vp.ViewId).Name)
        moves.append((vp, XYZ(float(p["x_mm"]) / MM, float(p["y_mm"]) / MM, 0)))
else:
    a = str(align)
    if a not in ALIGNS:
        raise ValueError("align '%s' unknown (%s)" % (a, ", ".join(ALIGNS)))
    ref_vp = viewport(arg("reference", required=True))
    if arg("viewports"):
        others = [viewport(r) for r in arg("viewports")]
    else:
        others = [vp for vp in on_sheet if iid(vp.Id) != iid(ref_vp.Id)]
    others = [vp for vp in others if iid(vp.Id) != iid(ref_vp.Id)]
    if not others:
        raise ValueError("no viewport to align on '%s'" % doc.GetElement(ref_vp.ViewId).Name)
    rx0, ry0, rx1, ry1 = extents(ref_vp)
    for vp in others:
        x0, y0, x1, y1 = extents(vp)
        dx = dy = 0.0
        if a == "left":
            dx = rx0 - x0
        elif a == "right":
            dx = rx1 - x1
        elif a == "top":
            dy = ry1 - y1
        elif a == "bottom":
            dy = ry0 - y0
        if a in ("center_x", "center"):
            dx = (rx0 + rx1) / 2.0 - (x0 + x1) / 2.0
        if a in ("center_y", "center"):
            dy = (ry0 + ry1) / 2.0 - (y0 + y1) / 2.0
        c = vp.GetBoxCenter()
        moves.append((vp, XYZ(c.X + dx, c.Y + dy, c.Z)))

seen = set()
for vp, _ in moves:
    if iid(vp.Id) in seen:
        raise ValueError("viewport of '%s' is given twice" % doc.GetElement(vp.ViewId).Name)
    seen.add(iid(vp.Id))
    if vp.Pinned:
        raise ValueError("the viewport of '%s' is pinned: unpin it in Revit (or set its Pinned parameter) first" % doc.GetElement(vp.ViewId).Name)


def mm2(p):
    return [round(p.X * MM, 1), round(p.Y * MM, 1)]


before = dict((iid(vp.Id), mm2(vp.GetBoxCenter())) for vp, _ in moves)
with tx("arrange_viewports"):
    for vp, centre in moves:
        vp.SetBoxCenter(centre)
    doc.Regenerate()

rows = []
for vp, centre in moves:
    rows.append({"viewport": iid(vp.Id), "view": doc.GetElement(vp.ViewId).Name,
                 "before_mm": before[iid(vp.Id)], "after_mm": mm2(vp.GetBoxCenter())})
result = {"sheet": sh.SheetNumber, "mode": "positions" if positions else "align:" + str(align), "box_type": box_type,
          "moved": rows, "units": "mm on the sheet (viewport box centre)"}
