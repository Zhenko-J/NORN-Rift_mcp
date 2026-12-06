# rift-tool: write
# Create parts from elements (walls, floors, roofs, ceilings...), or divide parts by levels, grids, reference planes and
# lines sketched on a level (PartUtils, M8 modelling). inputs: operation, elements, intersecting, sketch_mm, level
operation = str(arg("operation", "create") or "create")
if operation not in ("create", "divide"):
    raise ValueError("operation must be create or divide, not '%s'" % operation)
refs = arg("elements", required=True)
if len(refs) > 500:
    raise ValueError("%d elements: at most 500 per call" % len(refs))
sources = [element(r) for r in refs]
ids = id_list([e.Id for e in sources])
intersect = List[ElementId]()
curves = List[Curve]()
lv = None
if operation == "create":
    if not PartUtils.AreElementsValidForCreateParts(doc, ids):
        raise ValueError("some elements cannot be made into parts (only layered hosts and some families can, once)")
else:
    parts = List[ElementId]()
    for e in sources:
        if isinstance(e, Part):
            parts.Add(e.Id)
        else:
            for p in PartUtils.GetAssociatedParts(doc, e.Id, False, True):
                parts.Add(p)
    if parts.Count == 0:
        raise ValueError("no parts to divide: pass parts, or elements that already have parts (operation create)")
    if not PartUtils.ArePartsValidForDivide(doc, parts):
        raise ValueError("these parts cannot be divided (merged parts, or parts of a link?)")
    for r in arg("intersecting") or []:
        d = element(r, "intersecting element")
        if not isinstance(d, (Level, Grid, ReferencePlane)):
            raise ValueError("element %d is a %s: parts are divided by levels, grids or reference planes" % (iid(d.Id), cat_name(d)))
        intersect.Add(d.Id)
    sketch = arg("sketch_mm") or []
    if sketch:
        lv = level(arg("level", required=True))
        if len(sketch) > 200:
            raise ValueError("%d sketch polylines: at most 200" % len(sketch))
        for i, poly in enumerate(sketch):
            if len(poly) < 2:
                raise ValueError("sketch polyline %d needs at least two points [x, y] mm" % (i + 1))
            for c in lines([XYZ(p.X, p.Y, lv.ProjectElevation) for p in pts(poly)]):
                curves.Add(c)
    if intersect.Count == 0 and curves.Count == 0:
        raise ValueError("divide needs intersecting (levels, grids, reference planes) or sketch_mm with a level")

made = []
with tx("create_parts"):
    if operation == "create":
        PartUtils.CreateParts(doc, ids)
        doc.Regenerate()
        for e in sources:
            made.extend(iid(p) for p in PartUtils.GetAssociatedParts(doc, e.Id, False, True))
    else:
        plane_id = SketchPlane.Create(doc, lv.Id).Id if lv is not None else ElementId.InvalidElementId
        PartUtils.DivideParts(doc, parts, intersect, curves, plane_id)
        doc.Regenerate()
        # The leaf parts below each source (an element's parts, or a divided part's pieces).
        for e in sources:
            made.extend(iid(p) for p in PartUtils.GetAssociatedParts(doc, e.Id, False, True))

result = {"operation": operation, "sources": listed(ids_of(sources)), "parts": listed(sorted(set(made))),
          "intersecting": [iid(i) for i in intersect], "sketch_curves": curves.Count,
          "level": name_of(lv) if lv is not None else None}
