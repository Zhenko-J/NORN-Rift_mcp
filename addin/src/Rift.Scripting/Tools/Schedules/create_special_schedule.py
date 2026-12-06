# rift-tool: write
# Create a schedule of a kind create_schedule does not make (M8, ADR-043): a key schedule, a material takeoff, a sheet
# list, a view list, a note block, a keynote legend, or the revision schedule of a title block family.
# inputs: kind=key|material_takeoff|sheet_list|view_list|note_block|keynote_legend|revision_schedule, category (key,
# material_takeoff), family (note_block: a generic annotation family), name, fields [names of schedulable fields],
# key_parameter (key: name of the key parameter elements get)
KINDS = ("key", "material_takeoff", "sheet_list", "view_list", "note_block", "keynote_legend", "revision_schedule")
kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be one of %s, not %r" % (", ".join(KINDS), kind))
name = clean_text(arg("name"), 250) if arg("name") else None
fields = arg("fields") or []
key_parameter = clean_text(arg("key_parameter"), 250) if arg("key_parameter") else None
cat = None
fam = None
if kind in ("key", "material_takeoff"):
    cat = category(arg("category", required=True))
    valid = ViewSchedule.IsValidCategoryForKeySchedule(cat.Id) if kind == "key" else ViewSchedule.IsValidCategoryForMaterialTakeoff(cat.Id)
    if not valid:
        raise ValueError("category '%s' cannot have a %s schedule" % (cat.Name, kind.replace("_", " ")))
elif arg("category"):
    raise ValueError("category applies to key and material_takeoff only")
if kind == "note_block":
    fam = find_one(collect(Family), arg("family", required=True), "family")
    if not ViewSchedule.IsValidFamilyForNoteBlock(doc, fam.Id):
        raise ValueError("family '%s' cannot make a note block (a generic annotation family is needed)" % fam.Name)
if kind == "revision_schedule":
    owner = doc.OwnerFamily if doc.IsFamilyDocument else None
    if owner is None or owner.FamilyCategory is None or iid(owner.FamilyCategory.Id) != category_id("OST_TitleBlocks"):
        raise ValueError("a revision schedule is made in a title block family: open the title block (open_document with "
                         "background, or edit_family) and name it as expected_document")
elif doc.IsFamilyDocument:
    raise ValueError("a %s schedule belongs to a project, not a family document" % kind.replace("_", " "))
if key_parameter and kind != "key":
    raise ValueError("key_parameter applies to a key schedule only")
if name and any(s.Name == name for s in collect(ViewSchedule)):
    raise ValueError("a schedule named '%s' already exists" % name)
if kind == "revision_schedule" and any(s.IsTitleblockRevisionSchedule for s in collect(ViewSchedule)):
    raise ValueError("this title block already has a revision schedule (Revit allows one)")

with tx("create_special_schedule"):
    if kind == "key":
        vs = ViewSchedule.CreateKeySchedule(doc, cat.Id)
        if key_parameter:
            vs.KeyScheduleParameterName = key_parameter
    elif kind == "material_takeoff":
        vs = ViewSchedule.CreateMaterialTakeoff(doc, cat.Id)
    elif kind == "sheet_list":
        vs = ViewSchedule.CreateSheetList(doc)
    elif kind == "view_list":
        vs = ViewSchedule.CreateViewList(doc)
    elif kind == "note_block":
        vs = ViewSchedule.CreateNoteBlock(doc, fam.Id)
    elif kind == "keynote_legend":
        vs = ViewSchedule.CreateKeynoteLegend(doc)
    else:
        vs = ViewSchedule.CreateRevisionSchedule(doc)
    if name:
        vs.Name = name
    defn = vs.Definition
    available = {}
    for sf in defn.GetSchedulableFields():
        available.setdefault(sf.GetName(doc), sf)
    present = set(defn.GetField(i).GetName() for i in range(defn.GetFieldCount()))
    missing = []
    for fname in fields:
        if fname in present:
            continue
        sf = available.get(fname)
        if sf is None:
            missing.append(fname)
            continue
        defn.AddField(sf)
        present.add(fname)
    if missing:
        raise ValueError("fields not schedulable on this %s schedule: %s (get_schedulable_fields lists them once it exists)"
                         % (kind.replace("_", " "), ", ".join(missing)))

result = {"id": iid(vs.Id), "name": vs.Name, "kind": kind, "category": cat.Name if cat is not None else None,
          "key_parameter": vs.KeyScheduleParameterName if kind == "key" else None,
          "fields": [defn.GetField(i).GetName() for i in range(defn.GetFieldCount())]}
