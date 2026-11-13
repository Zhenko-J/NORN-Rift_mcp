# rift-tool: read
# Load natures, load cases (nature, category, number), load usages and boundary conditions of the document, and its
# load combinations with their factors, paged by name (M8). inputs: limit, offset
from Autodesk.Revit.DB.Structure import LoadNature, LoadCase, LoadUsage, LoadCombination, BoundaryConditions


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


natures = sorted([{"id": iid(n.Id), "name": name_of(n)} for n in collect(LoadNature)], key=lambda r: r["id"])
cases = []
for c in collect(LoadCase):
    sub = safe(lambda: doc.GetElement(c.SubcategoryId))
    cases.append({"id": iid(c.Id), "name": name_of(c), "number": safe(lambda: int(c.Number)),
                  "nature": name_of(safe(lambda: doc.GetElement(c.NatureId))),
                  "category": name_of(sub) if sub is not None else safe(lambda: Category.GetCategory(doc, c.SubcategoryId).Name)})
usages = sorted([{"id": iid(u.Id), "name": name_of(u)} for u in collect(LoadUsage)], key=lambda r: r["id"])
conditions = []
for b in collect(BoundaryConditions):
    p = safe(lambda: b.Point)
    conditions.append({"id": iid(b.Id), "host": safe(lambda: iid(b.HostElementId)), "point_mm": pt_mm(p) if p else None})
rows = []
for lc in collect(LoadCombination):
    parts = [{"case": name_of(safe(lambda: doc.GetElement(c.LoadCaseOrCombinationId))), "factor": safe(lambda: c.Factor)}
             for c in (safe(lambda: list(lc.GetComponents()), []) or [])]
    rows.append({"id": iid(lc.Id), "name": name_of(lc), "type": safe(lambda: str(lc.Type)), "state": safe(lambda: str(lc.State)),
                 "factors": parts, "usages": [name_of(doc.GetElement(u)) for u in (safe(lambda: list(lc.GetUsageIds()), []) or [])]})
result = dict(page(rows, key=lambda r: (str(r["name"]), r["id"]), order="name", name="load_combinations"),
              load_natures=natures, load_cases=sorted(cases, key=lambda r: r["id"]), load_usages=usages,
              boundary_conditions=sorted(conditions, key=lambda r: r["id"])[:500],
              boundary_condition_count=len(conditions))
