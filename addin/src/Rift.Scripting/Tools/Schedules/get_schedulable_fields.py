# rift-tool: read
# Fields that can be added to a schedule (the names add_schedule_field takes), by default only those not in it yet.
# inputs: schedule, contains (name filter), include_present=false
vs = schedule(arg("schedule", required=True))
defn = vs.Definition


def key(f):
    return (iid(f.ParameterId), str(f.FieldType))


present = set(key(defn.GetField(i)) for i in range(defn.GetFieldCount()))
contains = (arg("contains") or "").lower()
include_present = bool(arg("include_present", False))
out = []
for sf in defn.GetSchedulableFields():
    name = sf.GetName(doc)
    if contains and contains not in (name or "").lower():
        continue
    is_present = key(sf) in present
    if is_present and not include_present:
        continue
    out.append({"name": name, "field_type": str(sf.FieldType), "parameter_id": iid(sf.ParameterId), "present": is_present})
result = {"schedule": vs.Name, "count": len(out), "fields": sorted(out, key=lambda x: (str(x["name"]), x["field_type"]))}
