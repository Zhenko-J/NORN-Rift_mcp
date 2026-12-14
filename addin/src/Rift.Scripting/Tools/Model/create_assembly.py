# rift-tool: write
# Create an assembly from elements, named after a category of its members (M8 modelling). Its views (3D, detail
# sections, parts list, material takeoff, sheet) come with create_assembly_views once this change is kept. inputs:
# elements, naming_category, name
refs = arg("elements", required=True)
if len(refs) > 2000:
    raise ValueError("%d elements: at most 2000 per assembly" % len(refs))
members = [element(r) for r in refs]
ids = id_list([e.Id for e in members])
if not AssemblyInstance.AreElementsValidForAssembly(doc, ids, ElementId.InvalidElementId):
    raise ValueError("these elements cannot form an assembly (already in one, in a group, or of a category assemblies refuse)")
cat_ref = arg("naming_category")
if cat_ref:
    naming = category(cat_ref)
else:
    first = [e for e in members if e.Category is not None]
    if not first:
        raise ValueError("no member has a category: pass naming_category")
    naming = first[0].Category
if not AssemblyInstance.IsValidNamingCategory(doc, naming.Id, ids):
    raise ValueError("category '%s' cannot name this assembly: it must be the category of one of its members" % naming.Name)
name = clean_text(arg("name"), 200) if arg("name") else None
if name and any(name_of(t) == name for t in collect(AssemblyType)):
    raise ValueError("an assembly type is already named '%s'" % name)

warnings = []
name_error = None
with tx("create_assembly"):
    assembly = AssemblyInstance.Create(doc, ids, naming.Id)
    doc.Regenerate()
    if name:
        # to check in Revit: renaming the assembly type before the creating transaction is committed
        try:
            assembly.AssemblyTypeName = name
        except Exception as e:
            name_error = getattr(e, "Message", str(e))

# The type is read once the transaction is over: inside it Revit may not have made the type yet (the invalid id, -1).
type_id = iid(assembly.GetTypeId())
if name_error is not None:
    if type_id > 0:
        warnings.append("name not applied before the change is kept (%s): rename_family_type on type %d afterwards"
                        % (name_error, type_id))
    else:
        warnings.append("name not applied before the change is kept (%s): Revit gave the assembly no assembly type to "
                        "rename; read it with get_element on the assembly once the change is kept" % name_error)

result = {"id": iid(assembly.Id), "type_id": type_id, "name": assembly.AssemblyTypeName,
          "naming_category": naming.Name, "members": listed([iid(i) for i in assembly.GetMemberIds()]),
          "center_mm": pt_mm(assembly.GetCenter()), "warnings": warnings,
          "next": "create_assembly_views with assembly %d once this change is kept" % iid(assembly.Id)}
