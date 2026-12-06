# rift-tool: write deletes
# Remove fields (columns) from a schedule (M8, ADR-043). The parameters and their values stay on the elements; the
# sorting, grouping and filters that use a removed field go with it (Revit's rule), listed in the receipt. In Heimdall
# the user agrees before it is kept. inputs: schedule, fields [names or column headings]
vs = schedule(arg("schedule", required=True))
defn = vs.Definition
refs = arg("fields", required=True)
targets = []
for ref in refs:
    f = schedule_field(vs, ref)
    if any(t.FieldId == f.FieldId for t in targets):
        continue
    targets.append(f)
gone = set(str(t.FieldId) for t in targets)
sorts_lost = [defn.GetField(defn.GetSortGroupField(i).FieldId).GetName() for i in range(defn.GetSortGroupFieldCount())
              if str(defn.GetSortGroupField(i).FieldId) in gone]
filters_lost = [defn.GetField(defn.GetFilter(i).FieldId).GetName() for i in range(defn.GetFilterCount())
                if str(defn.GetFilter(i).FieldId) in gone]
names = [t.GetName() for t in targets]
ids = [t.FieldId for t in targets]
with tx("remove_schedule_field"):
    for fid in ids:
        defn.RemoveField(fid)
result = {"schedule": vs.Name, "removed": names, "sort_group_removed": sorts_lost, "filters_removed": filters_lost,
          "fields_left": [defn.GetField(i).GetName() for i in range(defn.GetFieldCount())]}
