# rift-tool: write
# Create a level at an elevation, with its floor and ceiling plans on request (rvt-mcp's create_level).
# inputs: elevation_mm, name, view_plans=true, plan_template
elevation = float(arg("elevation_mm", required=True))
name = clean_text(arg("name"), 200) if arg("name") else None
if name is not None and any(name_of(l) == name for l in collect(Level)):
    raise ValueError("a level named '%s' already exists" % name)
warnings = []
for l in collect(Level):
    if abs(l.Elevation * MM - elevation) < 0.5:
        warnings.append("level '%s' is already at %.1f mm" % (name_of(l), elevation))
want_plans = bool(arg("view_plans", True))
plan_template = template(arg("plan_template")) if arg("plan_template") else None
plan_types = {}
for t in collect(ViewFamilyType):
    for fam in (ViewFamily.FloorPlan, ViewFamily.CeilingPlan):
        if t.ViewFamily == fam and str(fam) not in plan_types:
            plan_types[str(fam)] = t
with tx("create_level"):
    lv = Level.Create(doc, elevation / MM)
    if name:
        lv.Name = name
    plans = []
    if want_plans:
        for fam in ("FloorPlan", "CeilingPlan"):
            t = plan_types.get(fam)
            if t is None:
                warnings.append("no %s view type in the document: no plan created" % fam)
                continue
            vp = ViewPlan.Create(doc, t.Id, lv.Id)
            if plan_template is not None:
                vp.ViewTemplateId = plan_template.Id
            plans.append({"id": iid(vp.Id), "name": vp.Name, "view_type": str(vp.ViewType)})
result = {"id": iid(lv.Id), "name": lv.Name, "elevation_mm": round(lv.Elevation * MM, 1), "views": plans,
          "warnings": warnings}
