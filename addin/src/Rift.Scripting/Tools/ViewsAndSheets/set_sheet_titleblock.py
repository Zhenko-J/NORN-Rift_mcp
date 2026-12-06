# rift-tool: write
# Sheets' title block and guide grid: give the title block another type (one is placed at the sheet origin when the sheet
# has none), and assign an existing guide grid, or none; only the keys passed change. A title block is removed with
# delete_elements; Revit's API cannot create a guide grid (make one in Revit, then assign it) (M8, ADR-043).
# inputs: sheets, titleblock_type, family, place_if_missing=true, guide_grid
CAP = 200

all_sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]


def sheet(r):
    match = [s for s in all_sheets if s.SheetNumber == str(r)]
    return match[0] if len(match) == 1 else find_one(all_sheets, r, "sheet")


sheets = [sheet(r) for r in arg("sheets", required=True)]
tb_type = None
if arg("titleblock_type"):
    tb_type = type_of(arg("titleblock_type"), family=arg("family"), cat=BuiltInCategory.OST_TitleBlocks, cls=FamilySymbol,
                      what="title block type")
place_missing = bool(arg("place_if_missing", True))
grid_ref = arg("guide_grid")
grid_id = None
if grid_ref is not None:
    if grid_ref == "none":
        grid_id = ElementId.InvalidElementId
    else:
        grids = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_GuideGrid).WhereElementIsNotElementType()
        grid_id = find_one(grids, grid_ref, "guide grid").Id
if tb_type is None and grid_id is None:
    raise ValueError("nothing to change: pass titleblock_type or guide_grid")


def blocks(s):
    return list(FilteredElementCollector(doc, s.Id).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsNotElementType())


plan = []
for s in sheets:
    tbs = blocks(s)
    if tb_type is not None and len(tbs) > 1:
        raise ValueError("sheet %s has %d title blocks: change them with change_element_type" % (s.SheetNumber, len(tbs)))
    if tb_type is not None and not tbs and not place_missing:
        raise ValueError("sheet %s has no title block (place_if_missing true to place one)" % s.SheetNumber)
    if grid_id is not None:
        p = s.get_Parameter(BuiltInParameter.SHEET_GUIDE_GRID)
        if p is None or p.IsReadOnly:
            raise ValueError("sheet %s takes no guide grid" % s.SheetNumber)
    plan.append((s, tbs[0] if tbs else None))


def state(s):
    tbs = blocks(s)
    p = s.get_Parameter(BuiltInParameter.SHEET_GUIDE_GRID)
    gid = p.AsElementId() if p is not None else None
    return {"sheet": s.SheetNumber, "titleblocks": [{"id": iid(t.Id), "type": name_of(doc.GetElement(t.GetTypeId()))} for t in tbs],
            "guide_grid": name_of(doc.GetElement(gid)) if gid is not None and iid(gid) > 0 else None}


before = [state(s) for s, _ in plan[:CAP]]
placed = []
with tx("set_sheet_titleblock"):
    if tb_type is not None:
        activate(tb_type)
    for s, tb in plan:
        try:
            if tb_type is not None:
                if tb is None:
                    placed.append(doc.Create.NewFamilyInstance(XYZ.Zero, tb_type, s))
                elif iid(tb.GetTypeId()) != iid(tb_type.Id):
                    tb.ChangeTypeId(tb_type.Id)
            if grid_id is not None:
                s.get_Parameter(BuiltInParameter.SHEET_GUIDE_GRID).Set(grid_id)
        except Exception as e:
            raise ValueError("sheet %s: Revit refused the change (%s)" % (s.SheetNumber, e))
    doc.Regenerate()

after = [state(s) for s, _ in plan[:CAP]]
result = {"changed": listed([iid(s.Id) for s, _ in plan]), "placed": listed(ids_of(placed)),
          "changes": [{"sheet": b["sheet"], "before": b, "after": a} for b, a in zip(before, after)]}
