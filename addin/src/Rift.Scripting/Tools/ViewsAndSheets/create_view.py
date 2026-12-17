# rift-tool: write
# Create a view: floor, ceiling, structural or area plan, section, elevation, drafting or 3D; the scale then the view
# template applied after creation (rvt-mcp's create_view). inputs: view_type, name, level, scheme, template, scale, type,
# section_box {from_mm, to_mm, depth_mm, bottom_mm, top_mm}, elevation_at_mm, direction=south, perspective=false
KINDS = {
    "floor_plan": (ViewFamily.FloorPlan, ViewType.FloorPlan),
    "ceiling_plan": (ViewFamily.CeilingPlan, ViewType.CeilingPlan),
    "area_plan": (ViewFamily.AreaPlan, ViewType.AreaPlan),
    "structural_plan": (ViewFamily.StructuralPlan, ViewType.EngineeringPlan),
    "section": (ViewFamily.Section, ViewType.Section),
    "elevation": (ViewFamily.Elevation, ViewType.Elevation),
    "drafting": (ViewFamily.Drafting, ViewType.DraftingView),
    "3d": (ViewFamily.ThreeDimensional, ViewType.ThreeD),
}
kind = str(arg("view_type", required=True))
if kind == "legend":
    raise api_limit("Revit's API cannot create a legend", "duplicate an existing legend with run_modify "
                    "(legend.Duplicate(ViewDuplicateOption.Duplicate)), or create the first one in Revit")
if kind not in KINDS:
    raise ValueError("view_type '%s' unknown (%s)" % (kind, ", ".join(sorted(KINDS))))
family, vtype = KINDS[kind]
warnings = []

name = clean_text(arg("name"), 200) if arg("name") else None
if name is not None and any(v.Name == name and v.ViewType == vtype for v in views(False)):
    raise ValueError("a %s view named '%s' already exists" % (vtype, name))

vfts = [t for t in collect(ViewFamilyType) if t.ViewFamily == family]
if kind != "area_plan":
    if arg("type"):
        vft = find_one(vfts, arg("type"), "%s view type" % kind)
    elif vfts:
        vft = sorted(vfts, key=lambda t: iid(t.Id))[0]
    else:
        raise ValueError("the document has no %s view type (ViewFamily %s): create one in Revit first" % (kind, family))
else:
    vft = None
    if arg("type"):
        warnings.append("type is ignored for an area plan: Revit takes the area scheme's view type")

tpl = template(arg("template")) if arg("template") else None
if tpl is not None and tpl.ViewType != vtype:
    raise ValueError("view template '%s' is for %s views, not %s" % (tpl.Name, tpl.ViewType, vtype))
scale = arg("scale")
if scale is not None:
    scale = int(scale)
    if scale < 1 or scale > 24000:
        raise ValueError("scale must be a denominator between 1 and 24000 (50 for 1:50)")
    if tpl is not None and (template_controls(tpl, BuiltInParameter.VIEW_SCALE_PULLDOWN_METRIC)
                            or template_controls(tpl, BuiltInParameter.VIEW_SCALE_PULLDOWN_IMPERIAL)
                            or template_controls(tpl, BuiltInParameter.VIEW_SCALE)):
        warnings.append("view template '%s' controls the scale: the template's scale wins over %d" % (tpl.Name, scale))

lvl = None
scheme = None
if kind in ("floor_plan", "ceiling_plan", "structural_plan", "area_plan"):
    lvl = level(arg("level", required=True))
if kind == "area_plan":
    schemes = list(collect(AreaScheme))
    if arg("scheme"):
        scheme = find_one(schemes, arg("scheme"), "area scheme")
    elif len(schemes) == 1:
        scheme = schemes[0]
    else:
        raise bad_argument("scheme is required: the document has %d area schemes (%s)" % (len(schemes), ", ".join(sorted(name_of(s) for s in schemes))))

box = None
if kind == "section":
    sb = arg("section_box", required=True)
    if not isinstance(sb, dict) or "from_mm" not in sb or "to_mm" not in sb:
        raise ValueError("section_box needs from_mm and to_mm (and depth_mm, bottom_mm, top_mm)")
    a, c = pt(sb["from_mm"]), pt(sb["to_mm"])
    flat = XYZ(c.X - a.X, c.Y - a.Y, 0)
    if flat.GetLength() * MM < 1:
        raise ValueError("section_box from_mm and to_mm coincide in plan")
    half = flat.GetLength() / 2.0
    direction = flat.Normalize()
    depth = float(sb.get("depth_mm", 3000)) / MM
    bottom_mm = float(sb.get("bottom_mm", min(a.Z, c.Z) * MM))
    top_mm = float(sb.get("top_mm", bottom_mm + 4000))
    if depth <= 0 or top_mm <= bottom_mm:
        raise ValueError("section_box: depth_mm must be positive and top_mm above bottom_mm")
    t = Transform.Identity
    t.Origin = XYZ((a.X + c.X) / 2.0, (a.Y + c.Y) / 2.0, 0)
    # Checked in Revit 2026: CreateSection looks along +BasisZ and cuts at Min.Z, the far clip at Max.Z. The
    # section cuts on the line and looks to the left of from -> to, from_mm on the left of the view.
    t.BasisX = direction.Negate()
    t.BasisY = XYZ.BasisZ
    t.BasisZ = XYZ.BasisZ.CrossProduct(direction)
    box = BoundingBoxXYZ()
    box.Transform = t
    box.Min = XYZ(-half, bottom_mm / MM, 0)
    box.Max = XYZ(half, top_mm / MM, depth)

DIRS = {"north": XYZ(0, 1, 0), "south": XYZ(0, -1, 0), "east": XYZ(1, 0, 0), "west": XYZ(-1, 0, 0)}
# to check in Revit: marker index of each direction (the view direction is checked after creation and the index corrected)
GUESS = {"west": 0, "north": 1, "east": 2, "south": 3}
host_plan = None
marker_at = None
want_dir = None
if kind == "elevation":
    marker_at = pt(arg("elevation_at_mm", required=True))
    d = str(arg("direction", "south") or "south")
    if d not in DIRS:
        raise ValueError("direction '%s' unknown (north, south, east, west)" % d)
    want_dir = d
    if lvl is None and arg("level"):
        lvl = level(arg("level"))
    if lvl is not None:
        plans = [v for v in views(False) if v.ViewType == ViewType.FloorPlan and v.GenLevel is not None and iid(v.GenLevel.Id) == iid(lvl.Id)]
        if not plans:
            raise ValueError("level '%s' has no floor plan to host the elevation marker" % lvl.Name)
        host_plan = sorted(plans, key=lambda v: iid(v.Id))[0]
    else:
        av = doc.ActiveView
        if av is None or not isinstance(av, ViewPlan):
            raise ValueError("an elevation marker sits in a plan: pass level (its floor plan hosts the marker) or show a plan")
        host_plan = av
perspective = bool(arg("perspective", False))
marker_scale = scale if scale is not None else 100

with tx("create_view"):
    if kind == "area_plan":
        v = ViewPlan.CreateAreaPlan(doc, scheme.Id, lvl.Id)
    elif kind in ("floor_plan", "ceiling_plan", "structural_plan"):
        v = ViewPlan.Create(doc, vft.Id, lvl.Id)
    elif kind == "section":
        v = ViewSection.CreateSection(doc, vft.Id, box)
    elif kind == "drafting":
        v = ViewDrafting.Create(doc, vft.Id)
    elif kind == "3d":
        v = View3D.CreatePerspective(doc, vft.Id) if perspective else View3D.CreateIsometric(doc, vft.Id)
    else:
        marker = ElevationMarker.CreateElevationMarker(doc, vft.Id, marker_at, marker_scale)
        target = DIRS[want_dir]
        v = None
        order = [GUESS[want_dir]] + [i for i in range(4) if i != GUESS[want_dir]]
        for index in order:
            if not marker.IsAvailableIndex(index):
                continue
            cand = marker.CreateElevation(doc, host_plan.Id, index)
            doc.Regenerate()
            if cand.ViewDirection.IsAlmostEqualTo(target, 1e-3):
                v = cand
                break
            doc.Delete(cand.Id)
        if v is None:
            raise ValueError("no index of the elevation marker gives a %s elevation" % want_dir)
    if name:
        v.Name = name
    if scale is not None:
        v.Scale = scale
    if tpl is not None:
        v.ViewTemplateId = tpl.Id
    doc.Regenerate()
    if kind == "section":
        # A section whose extents are right is not yet a section that looks where it was asked to: the view
        # direction (towards the viewer, so the opposite of BasisZ) and the cut plane are read back. Reported,
        # not corrected.
        try:
            off_mm = abs(v.Origin.Subtract(t.Origin).DotProduct(t.BasisZ)) * MM
            if not v.ViewDirection.IsAlmostEqualTo(t.BasisZ.Negate(), 1e-3):
                warnings.append("the section does not look to the left of from_mm -> to_mm as asked "
                                "(looks_towards gives where it looks)")
            elif off_mm > 1:
                warnings.append("the section's cut plane is %d mm off the line from_mm -> to_mm" % round(off_mm))
        except Exception:
            pass

d = {"id": iid(v.Id), "name": v.Name, "view_type": str(v.ViewType), "type": name_of(doc.GetElement(v.GetTypeId())),
     "level": lvl.Name if lvl is not None else None, "template": tpl.Name if tpl is not None else None,
     "warnings": warnings}
try:
    d["scale"] = v.Scale
except Exception:
    d["scale"] = None
if kind == "elevation":
    d["host_plan"] = host_plan.Name
    d["direction"] = want_dir
if kind == "section":
    look = v.ViewDirection.Negate()
    d["looks_towards"] = [round(look.X, 3), round(look.Y, 3), round(look.Z, 3)]
if kind == "area_plan":
    d["scheme"] = name_of(scheme)
result = d
