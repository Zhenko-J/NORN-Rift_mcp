# rift-tool: write
# Tag elements in a view: given ids, or every element of a category visible in the view; rooms, areas and spaces get
# their own tags (rvt-mcp's tag_elements, tag_all_by_category, tag_all_walls, tag_all_rooms, tag_all_areas,
# tag_structural_framing). inputs: element_ids or category, view, tag_type, leader, orientation, offset_mm, skip_tagged, limit
from Autodesk.Revit.DB.Architecture import Room
from Autodesk.Revit.DB.Mechanical import Space

v = require_document_view(arg("view"))
if v.ViewType in (ViewType.DrawingSheet, ViewType.Schedule, ViewType.Legend, ViewType.DraftingView, ViewType.ProjectBrowser):
    raise ValueError("view '%s' is a %s: tags go in a plan, section, elevation or locked 3D view" % (v.Name, v.ViewType))
if isinstance(v, View3D) and (v.IsPerspective or not v.IsLocked):
    raise ValueError("3D view '%s' is not locked (or is a perspective): lock it in Revit, or tag in a plan" % v.Name)
element_ids = arg("element_ids") or []
cat_ref = arg("category")
if not element_ids and not cat_ref:
    raise ValueError("pass element_ids or category")
if element_ids and cat_ref:
    raise ValueError("pass element_ids or category, not both")
leader = bool(arg("leader", False))
orient_name = arg("orientation", "horizontal") or "horizontal"
if orient_name not in ("horizontal", "vertical"):
    raise ValueError("orientation must be horizontal or vertical, not '%s'" % orient_name)
orientation = TagOrientation.Horizontal if orient_name == "horizontal" else TagOrientation.Vertical
off = arg("offset_mm")
offset = XYZ.Zero
if off:
    off = list(off)
    offset = v.RightDirection.Multiply(float(off[0]) / MM).Add(v.UpDirection.Multiply(float(off[1]) / MM if len(off) > 1 else 0.0))
skip_tagged = bool(arg("skip_tagged", True))
limit = int(arg("limit", 2000) or 2000)
explicit_type = None
if arg("tag_type"):
    explicit_type = type_of(arg("tag_type"), cls=FamilySymbol, what="tag type")
    if explicit_type.Category is None or str(explicit_type.Category.CategoryType) != "Annotation":
        raise ValueError("type '%s' is not a tag type (category %s)" % (name_of(explicit_type), cat_name(explicit_type)))

# ---- elements --------------------------------------------------------------------------------------------------
if cat_ref:
    cat = category(cat_ref)
    candidates = list(FilteredElementCollector(doc, v.Id).OfCategoryId(cat.Id).WhereElementIsNotElementType())
    not_in_view = []
else:
    candidates = [element(i) for i in element_ids]
    cat_ids = List[ElementId]()
    for el in candidates:
        if el.Category is not None and not any(iid(c) == iid(el.Category.Id) for c in cat_ids):
            cat_ids.Add(el.Category.Id)
    visible = set()
    if cat_ids.Count:
        visible = set(ids_of(FilteredElementCollector(doc, v.Id).WherePasses(ElementMulticategoryFilter(cat_ids)).WhereElementIsNotElementType()))
    not_in_view = [iid(el.Id) for el in candidates if iid(el.Id) not in visible]
    candidates = [el for el in candidates if iid(el.Id) in visible]

tagged = set()
if skip_tagged:
    for t in FilteredElementCollector(doc, v.Id).OfClass(IndependentTag):
        try:
            tagged.update(iid(i) for i in t.GetTaggedLocalElementIds())
        except Exception:
            pass
    for t in FilteredElementCollector(doc, v.Id).OfClass(SpatialElementTag):
        for prop in ("Room", "Space", "Area"):
            try:
                target = getattr(t, prop)
                if target is not None:
                    tagged.add(iid(target.Id))
                    break
            except Exception:
                pass

# Tag category of a model category: the usual OST_<Singular>Tags, else the multi-category tag.
TAG_CATS = {"OST_Doors": "OST_DoorTags", "OST_Windows": "OST_WindowTags", "OST_Walls": "OST_WallTags",
            "OST_Floors": "OST_FloorTags", "OST_Ceilings": "OST_CeilingTags", "OST_Roofs": "OST_RoofTags",
            "OST_Furniture": "OST_FurnitureTags", "OST_Casework": "OST_CaseworkTags",
            "OST_StructuralFraming": "OST_StructuralFramingTags", "OST_StructuralColumns": "OST_StructuralColumnTags",
            "OST_StructuralFoundation": "OST_StructuralFoundationTags", "OST_GenericModel": "OST_GenericModelTags",
            "OST_PlumbingFixtures": "OST_PlumbingFixtureTags", "OST_LightingFixtures": "OST_LightingFixtureTags",
            "OST_MechanicalEquipment": "OST_MechanicalEquipmentTags", "OST_ElectricalEquipment": "OST_ElectricalEquipmentTags",
            "OST_ElectricalFixtures": "OST_ElectricalFixtureTags", "OST_DuctCurves": "OST_DuctTags", "OST_PipeCurves": "OST_PipeTags",
            "OST_SpecialityEquipment": "OST_SpecialityEquipmentTags", "OST_Parking": "OST_ParkingTags", "OST_Planting": "OST_PlantingTags",
            "OST_Rooms": "OST_RoomTags", "OST_Areas": "OST_AreaTags", "OST_MEPSpaces": "OST_MEPSpaceTags"}


def bic_name(c):
    try:
        return str(c.BuiltInCategory)
    except Exception:
        return str(System.Enum.ToObject(BuiltInCategory, iid(c.Id)))


def tag_symbol(c):
    """The default (else the first) tag type for elements of category c, or None when no tag family is loaded."""
    n = bic_name(c)
    names = [TAG_CATS.get(n), n + "Tags", (n[:-1] + "Tags") if n.endswith("s") else None, "OST_MultiCategoryTags"]
    for tn in [x for x in names if x]:
        tbic = getattr(BuiltInCategory, tn, None)
        if tbic is None:
            continue
        tcat = Category.GetCategory(doc, tbic)
        if tcat is None:
            continue
        try:
            tid = doc.GetDefaultFamilyTypeId(tcat.Id)
            if tid is not None and iid(tid) > 0:
                return doc.GetElement(tid)
        except Exception:
            pass
        syms = sorted(FilteredElementCollector(doc).OfClass(FamilySymbol).OfCategoryId(tcat.Id), key=lambda s: iid(s.Id))
        if syms:
            return syms[0]
    return None


def anchor(el):
    loc = el.Location
    if isinstance(loc, LocationPoint):
        return loc.Point
    if isinstance(loc, LocationCurve):
        return loc.Curve.Evaluate(0.5, True)
    bb = el.get_BoundingBox(v) or el.get_BoundingBox(None)
    if bb is not None:
        return bb.Min.Add(bb.Max).Multiply(0.5)
    return None


plan = []
skipped = {"already_tagged": [], "no_location": [], "not_in_view": not_in_view}
types = {}
for el in candidates:
    if iid(el.Id) in tagged:
        skipped["already_tagged"].append(iid(el.Id))
        continue
    if isinstance(el, Area) and v.ViewType != ViewType.AreaPlan:
        raise ValueError("area %d can only be tagged in an area plan; view '%s' is a %s" % (iid(el.Id), v.Name, v.ViewType))
    p = anchor(el)
    if p is None or ((isinstance(el, Room) or isinstance(el, Area) or isinstance(el, Space)) and el.Location is None):
        skipped["no_location"].append(iid(el.Id))
        continue
    sym = explicit_type
    if sym is None and not (isinstance(el, Room) or isinstance(el, Area) or isinstance(el, Space)):
        key = iid(el.Category.Id) if el.Category is not None else None
        if key not in types:
            types[key] = tag_symbol(el.Category) if el.Category is not None else None
        sym = types[key]
        if sym is None:
            raise ValueError("no tag family is loaded for category '%s': load one (load_family) or pass tag_type" % cat_name(el))
    plan.append((el, p.Add(offset), sym))
if len(plan) > limit:
    raise ValueError("%d elements to tag in view '%s', more than limit %d: raise limit or narrow the selection" % (len(plan), v.Name, limit))

created = []
empty = []
with tx("tag_elements"):
    for el, p, sym in plan:
        if isinstance(el, Room):
            t = doc.Create.NewRoomTag(LinkElementId(el.Id), UV(p.X, p.Y), v.Id)
        elif isinstance(el, Area):
            t = doc.Create.NewAreaTag(v, el, UV(p.X, p.Y))
        elif isinstance(el, Space):
            t = doc.Create.NewSpaceTag(el, UV(p.X, p.Y), v)
        else:
            t = IndependentTag.Create(doc, sym.Id, v.Id, Reference(el), leader, orientation, p)
            created.append(t)
            continue
        if sym is not None:
            t.ChangeTypeId(sym.Id)
        try:
            t.HasLeader = leader
        except Exception:
            pass
        created.append(t)
    doc.Regenerate()
    for t in created:
        try:
            if isinstance(t, IndependentTag) and (t.TagText or "").strip() == "":
                empty.append(iid(t.Id))
        except Exception:
            pass
result = {"view": v.Name, "created": listed(ids_of(created)),
          "tag_types": sorted(set(name_of(s) for s in types.values() if s is not None)) + ([name_of(explicit_type)] if explicit_type else []),
          "skipped": dict((k, listed(ids)) for k, ids in skipped.items()),
          "empty_tags": listed(empty)}
