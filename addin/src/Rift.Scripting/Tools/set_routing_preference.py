# rift-tool: write deletes
# Add a rule (a segment or fitting type, with an optional size range) to a group of the routing preferences of a duct or
# pipe type, or remove one (RoutingPreferenceManager.AddRule, RemoveRule; M8). Removing a rule deletes it from the type.
# inputs: type, operation (add | remove), group, part, index, min_mm, max_mm, description
from Autodesk.Revit.DB.Mechanical import DuctType
from Autodesk.Revit.DB.Plumbing import PipeType, PipeSegment

GROUPS = {"segments": "Segments", "elbows": "Elbows", "junctions": "Junctions", "crosses": "Crosses",
          "transitions": "Transitions", "unions": "Unions", "mechanical_joints": "MechanicalJoints", "caps": "Caps"}


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def rules_of(rpm, gt):
    out = []
    for i in range(rpm.GetNumberOfRules(gt)):
        r = rpm.GetRule(gt, i)
        out.append({"index": i, "part_id": iid(r.MEPPartId), "part": name_of(safe(lambda: doc.GetElement(r.MEPPartId))),
                    "description": safe(lambda: r.Description)})
    return out


types = list(collect(DuctType)) + list(collect(PipeType))
t = find_one(types, arg("type", required=True), "duct or pipe type")
operation = arg("operation", required=True)
if operation not in ("add", "remove"):
    raise ValueError("operation must be add or remove")
group = arg("group", required=True)
if group not in GROUPS:
    raise ValueError("group must be one of %s" % ", ".join(sorted(GROUPS)))
gt = getattr(RoutingPreferenceRuleGroupType, GROUPS[group])
rpm = t.RoutingPreferenceManager
count = rpm.GetNumberOfRules(gt)
index = arg("index")
part = None
lo = hi = None
description = ""
if operation == "add":
    ref = arg("part", required=True)
    if group == "segments":
        part = find_one(collect(PipeSegment), ref, "pipe segment") if isinstance(t, PipeType) else element(ref, "segment")
    else:
        part = type_of(ref, cls=FamilySymbol, what="fitting type")
    if index is not None and (int(index) < 0 or int(index) > count):
        raise ValueError("index must be between 0 and %d" % count)
    lo, hi = arg("min_mm"), arg("max_mm")
    if lo is not None and hi is not None and float(lo) > float(hi):
        raise ValueError("min_mm is greater than max_mm")
    description = clean_text(arg("description") or "", 255)
else:
    if index is None:
        raise ValueError("remove needs index (get_routing_preferences lists the rules)")
    if int(index) < 0 or int(index) >= count:
        raise ValueError("group %s of type '%s' has %d rule(s): index 0 to %d" % (group, name_of(t), count, count - 1))
    if group == "segments" and count == 1:
        raise ValueError("the last segment rule of a type cannot be removed (the type would have no segment)")
before = rules_of(rpm, gt)
with tx("set_routing_preference"):
    try:
        if operation == "add":
            rule = RoutingPreferenceRule(part.Id, description)
            if lo is not None or hi is not None:
                rule.AddCriterion(PrimarySizeCriterion(float(lo or 0.0) / MM, float(hi if hi is not None else 1e6) / MM))
            else:
                rule.AddCriterion(PrimarySizeCriterion.All())
            if index is None:
                rpm.AddRule(gt, rule)
            else:
                rpm.AddRule(gt, rule, int(index))
        else:
            rpm.RemoveRule(gt, int(index))
    except Exception as e:
        raise ValueError("Revit refused to %s the rule: %s" % (operation, getattr(e, "Message", e)))
    after = rules_of(t.RoutingPreferenceManager, gt)
result = {"type": {"id": iid(t.Id), "name": name_of(t)}, "group": group, "operation": operation,
          "before": before, "after": after}
