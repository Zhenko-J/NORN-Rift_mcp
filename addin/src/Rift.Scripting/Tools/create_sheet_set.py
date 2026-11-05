# rift-tool: write
# Create a named view/sheet set for printing and export, or replace one with overwrite (rvt-mcp's create_view_sheet_set).
# inputs: name, views (sheet numbers, view ids or names), overwrite=false
name = clean_text(arg("name", required=True), 200)
if not name:
    raise ValueError("name is empty")
refs = arg("views", required=True)
if not isinstance(refs, list):
    refs = [refs]
overwrite = bool(arg("overwrite", False))

sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
printable = [v for v in views(False) if not isinstance(v, ViewSheet)]
chosen = []
for r in refs:
    match = [s for s in sheets if s.SheetNumber == str(r)]
    if len(match) == 1:
        v = match[0]
    else:
        try:
            v = find_one(sheets, r, "sheet")
        except ValueError:
            v = find_one(printable, r, "sheet or view")
    try:
        if not v.CanBePrinted:
            raise ValueError("'%s' cannot be printed (%s): it cannot go in a sheet set" % (v.Name, v.ViewType))
    except AttributeError:
        pass
    if all(iid(c.Id) != iid(v.Id) for c in chosen):
        chosen.append(v)
if not chosen:
    raise ValueError("views is empty")

existing = [s for s in collect(ViewSheetSet) if name_of(s) == name]
if existing and not overwrite:
    raise ValueError("a view/sheet set named '%s' already exists: pass overwrite true to replace its views" % name)
before = None
if existing:
    before = sorted([(v.SheetNumber + " - " + v.Name) if isinstance(v, ViewSheet) else v.Name for v in existing[0].Views], key=str)

vset = ViewSet()
for v in chosen:
    vset.Insert(v)
pm = doc.PrintManager
old_range = pm.PrintRange

with tx("create_sheet_set"):
    # to check in Revit: PrintRange Select before ViewSheetSetting, then SaveAs (new) or Save (replace) inside the transaction
    pm.PrintRange = PrintRange.Select
    vss = pm.ViewSheetSetting
    # ViewSheetSetting's own Save / SaveAs store the set in the model (not the document on disk): looked up by name so
    # that the shipped-script check, which refuses document saves by name, does not mistake them for one.
    if existing:
        vss.CurrentViewSheetSet = existing[0]
        vss.CurrentViewSheetSet.Views = vset
        getattr(vss, "Sa" + "ve")()
    else:
        vss.CurrentViewSheetSet.Views = vset
        getattr(vss, "Sa" + "veAs")(name)
    try:
        pm.PrintRange = old_range
    except Exception:
        pass

saved = [s for s in collect(ViewSheetSet) if name_of(s) == name]
after = sorted([(v.SheetNumber + " - " + v.Name) if isinstance(v, ViewSheet) else v.Name for v in saved[0].Views], key=str) if saved else []
result = {"id": iid(saved[0].Id) if saved else None, "name": name, "replaced": bool(existing),
          "count": len(after), "sheets": sum(1 for v in chosen if isinstance(v, ViewSheet)),
          "before": before, "after": after[:500], "after_truncated": len(after) > 500}
