# rift-tool: write
# Duplicate a schedule with its fields, sorting, filters and formatting (M8, ADR-043); the copy is on no sheet.
# inputs: schedule, new_name (default: Revit's "<name> Copy 1")
vs = schedule(arg("schedule", required=True))
new_name = clean_text(arg("new_name"), 250) if arg("new_name") else None
if new_name and any(s.Name == new_name for s in collect(ViewSchedule)):
    raise ValueError("a schedule named '%s' already exists" % new_name)
if vs.IsTitleblockRevisionSchedule or vs.IsInternalKeynoteSchedule:
    raise ValueError("schedule '%s' cannot be duplicated (a title block revision schedule or an internal one)" % vs.Name)
if not vs.CanViewBeDuplicated(ViewDuplicateOption.Duplicate):
    raise ValueError("Revit cannot duplicate schedule '%s'" % vs.Name)
with tx("duplicate_schedule"):
    copy = doc.GetElement(vs.Duplicate(ViewDuplicateOption.Duplicate))
    if new_name:
        copy.Name = new_name
result = {"source": vs.Name, "id": iid(copy.Id), "name": copy.Name}
