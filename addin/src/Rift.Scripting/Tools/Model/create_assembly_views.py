# rift-tool: write
# Create the views of an assembly (AssemblyViewUtils, M8 modelling): a 3D view, detail sections and elevations, a parts
# list, a material takeoff, a one-category schedule, and a sheet. inputs: assembly, views, schedule_category,
# sheet, titleblock, template
ORIENTATIONS = {
    "horizontal_detail": "HorizontalDetail", "section_a": "DetailSectionA", "section_b": "DetailSectionB",
    "elevation_top": "ElevationTop", "elevation_bottom": "ElevationBottom", "elevation_left": "ElevationLeft",
    "elevation_right": "ElevationRight", "elevation_front": "ElevationFront", "elevation_back": "ElevationBack",
}
KINDS = ["3d", "part_list", "material_takeoff"] + sorted(ORIENTATIONS)
ref = arg("assembly", required=True)
instances = list(collect(AssemblyInstance))
found = [a for a in instances if is_id(ref) and iid(a.Id) == int(ref)]
if not found:
    found = [a for a in instances if a.AssemblyTypeName == str(ref)]
if len(found) != 1:
    raise refusal("ambiguous" if found else "not_found", "assembly '%s' %s: pass the instance id (list_assemblies)"
                  % (ref, "is ambiguous" if found else "not found"), candidates=candidate_rows(found) if found else None)
assembly = found[0]
if not assembly.AllowsAssemblyViewCreation():
    raise ValueError("assembly %d does not allow views yet: keep create_assembly first (dry_run false), then call again"
                     % iid(assembly.Id))
wanted = list(arg("views") or ["3d", "elevation_front", "part_list"])
bad = [k for k in wanted if k not in KINDS]
if bad:
    raise ValueError("views %s are not among %s" % (bad, ", ".join(KINDS)))
if len(wanted) != len(set(wanted)):
    raise ValueError("a view kind is listed twice")
sched_ref = arg("schedule_category")
sched_cat = category(sched_ref) if sched_ref else None
with_sheet = bool(arg("sheet", False))
tb_ref = arg("titleblock")
titleblock = type_of(tb_ref, cat="OST_TitleBlocks", cls=FamilySymbol, what="title block") if tb_ref else None
if titleblock is None and with_sheet:
    blocks = list(FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsElementType())
    if not blocks:
        raise ValueError("the document has no title block: load one, or pass sheet false")
    titleblock = blocks[0]
tpl_ref = arg("template")
tpl = template(tpl_ref) if tpl_ref else None
tpl_id = tpl.Id if tpl is not None else ElementId.InvalidElementId

made = []
with tx("create_assembly_views"):
    aid = assembly.Id
    for k in wanted:
        if k == "3d":
            v = AssemblyViewUtils.Create3DOrthographic(doc, aid, tpl_id, tpl is not None)
        elif k == "part_list":
            v = AssemblyViewUtils.CreatePartList(doc, aid)
        elif k == "material_takeoff":
            v = AssemblyViewUtils.CreateMaterialTakeoff(doc, aid)
        else:
            v = AssemblyViewUtils.CreateDetailSection(doc, aid, getattr(AssemblyDetailViewOrientation, ORIENTATIONS[k]),
                                                      tpl_id, tpl is not None)
        made.append((k, v))
    if sched_cat is not None:
        made.append(("schedule", AssemblyViewUtils.CreateSingleCategorySchedule(doc, aid, sched_cat.Id)))
    if with_sheet:
        made.append(("sheet", AssemblyViewUtils.CreateSheet(doc, aid, titleblock.Id)))
    doc.Regenerate()

result = {"assembly": iid(assembly.Id), "name": assembly.AssemblyTypeName,
          "views": [{"kind": k, "id": iid(v.Id), "name": v.Name} for k, v in made],
          "created": listed([iid(v.Id) for k, v in made]), "template": name_of(tpl) if tpl is not None else None}
