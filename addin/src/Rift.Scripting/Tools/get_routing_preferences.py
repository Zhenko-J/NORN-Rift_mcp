# rift-tool: read
# The routing preferences of a duct or pipe type (RoutingPreferenceManager; M8): for each group its rules in order, the
# part (segment or fitting type) and the size range in mm. inputs: type
from Autodesk.Revit.DB.Mechanical import DuctType
from Autodesk.Revit.DB.Plumbing import PipeType

GROUPS = ("Segments", "Elbows", "Junctions", "Crosses", "Transitions", "Unions", "MechanicalJoints", "Caps")


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def size_mm(v):
    if v is None or v < 0 or v > 1e6:
        return None
    return round(v * MM, 1)


types = list(collect(DuctType)) + list(collect(PipeType))
t = find_one(types, arg("type", required=True), "duct or pipe type")
rpm = t.RoutingPreferenceManager
groups = {}
for g in GROUPS:
    gt = getattr(RoutingPreferenceRuleGroupType, g)
    rules = []
    for i in range(rpm.GetNumberOfRules(gt)):
        rule = rpm.GetRule(gt, i)
        part = safe(lambda: doc.GetElement(rule.MEPPartId))
        ranges = []
        for k in range(rule.NumberOfCriteria):
            c = rule.GetCriterion(k)
            if isinstance(c, PrimarySizeCriterion):
                ranges.append({"min_mm": size_mm(safe(lambda: c.MinimumSize)), "max_mm": size_mm(safe(lambda: c.MaximumSize))})
        rules.append({"index": i, "description": safe(lambda: rule.Description),
                      "part": {"id": iid(rule.MEPPartId), "name": name_of(part),
                               "family": safe(lambda: part.FamilyName)} if part is not None else None,
                      "size_ranges": ranges})
    groups[g] = rules
result = {"type": {"id": iid(t.Id), "name": name_of(t), "class": t.GetType().Name},
          "preferred_junction": safe(lambda: str(rpm.PreferredJunctionType)), "groups": groups}
