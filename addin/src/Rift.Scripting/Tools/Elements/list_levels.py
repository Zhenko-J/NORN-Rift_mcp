# rift-tool: read
# Levels with elevation_mm (the value Revit shows, from the base chosen by the level type's Elevation Base),
# internal_elevation_mm (internal coordinates: internal origin, the Z of the points [x, y, z]) and whether they have a plan view.
# Pass internal_elevation_mm, never elevation_mm, to create_level and as the z of points.
plans = set()
for v in collect(ViewPlan):
    try:
        if not v.IsTemplate and v.GenLevel is not None:
            plans.add(iid(v.GenLevel.Id))
    except Exception:
        pass
result = sorted(
    [{"id": iid(l.Id), "unique_id": l.UniqueId, "name": l.Name, "elevation_mm": round(l.Elevation * MM, 1),
      "internal_elevation_mm": round(l.ProjectElevation * MM, 1), "has_plan": iid(l.Id) in plans} for l in collect(Level)],
    key=lambda x: x["internal_elevation_mm"])
