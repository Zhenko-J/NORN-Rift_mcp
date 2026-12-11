# rift-tool: read
# Levels with elevation (mm, project coordinates: the Z of a point [x, y, z]; level_elevation_mm is the value Revit shows,
# which follows the level type's Elevation Base) and whether they have a plan view.
plans = set()
for v in collect(ViewPlan):
    try:
        if not v.IsTemplate and v.GenLevel is not None:
            plans.add(iid(v.GenLevel.Id))
    except Exception:
        pass
result = sorted(
    [{"id": iid(l.Id), "unique_id": l.UniqueId, "name": l.Name, "elevation_mm": round(l.ProjectElevation * MM, 1),
      "level_elevation_mm": round(l.Elevation * MM, 1), "has_plan": iid(l.Id) in plans} for l in collect(Level)],
    key=lambda x: x["elevation_mm"])
