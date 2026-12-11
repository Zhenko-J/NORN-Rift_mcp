# rift-tool: write
# Create a level at an elevation, with its floor and ceiling plans on request (rvt-mcp's create_level).
# inputs: elevation_mm, name, view_plans=true, plan_template, ceiling_template
# The input elevation_mm is in internal coordinates (internal origin; the Z of the points [x, y, z]), what Level.Create takes.
# The receipt gives both: elevation_mm is the value Revit shows (Level.Elevation, it follows the level type's Elevation
# Base) and internal_elevation_mm is the internal one (Level.ProjectElevation).
elevation = float(arg("elevation_mm", required=True))
name = clean_text(arg("name"), 200) if arg("name") else None
if name is not None and any(name_of(l) == name for l in collect(Level)):
    raise ValueError("a level named '%s' already exists" % name)
warnings = []
for l in collect(Level):
    if abs(l.ProjectElevation * MM - elevation) < 0.5:
        warnings.append("level '%s' is already at %.1f mm" % (name_of(l), elevation))
want_plans = bool(arg("view_plans", True))
plan_template = template(arg("plan_template")) if arg("plan_template") else None
ceiling_template = template(arg("ceiling_template")) if arg("ceiling_template") else None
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
            wanted = ceiling_template if fam == "CeilingPlan" else plan_template
            if wanted is not None:
                # a template made for one view type is refused by another: say so instead of failing the level
                if vp.IsValidViewTemplate(wanted.Id):
                    vp.ViewTemplateId = wanted.Id
                else:
                    warnings.append("view template '%s' is not valid for the %s '%s': not applied" % (
                        name_of(wanted), "ceiling plan" if fam == "CeilingPlan" else "floor plan", vp.Name))
            elif fam == "CeilingPlan" and plan_template is not None:
                warnings.append("plan_template is for the floor plan: the ceiling plan '%s' has no template "
                                "(pass ceiling_template)" % vp.Name)
            plans.append({"id": iid(vp.Id), "name": vp.Name, "view_type": str(vp.ViewType)})
result = {"id": iid(lv.Id), "name": lv.Name, "elevation_mm": round(lv.Elevation * MM, 1),
          "internal_elevation_mm": round(lv.ProjectElevation * MM, 1), "views": plans, "warnings": warnings}
