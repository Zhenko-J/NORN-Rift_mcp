# rift-tool: write
# Create a linear or aligned dimension string between walls, grids, levels, reference planes and family instances; the
# references are built by the script from the element ids, never taken from a stable-reference string (rvt-mcp's
# create_dimensions). inputs: view, element_ids, reference=auto, references, kind=aligned, line_from_mm,
# line_to_mm, offset_mm=1000, type
v = require_document_view(arg("view", required=True))
if isinstance(v, ViewSchedule) or isinstance(v, ViewSheet) or v.ViewType in (ViewType.DraftingView, ViewType.Legend, ViewType.ProjectBrowser):
    raise ValueError("view '%s' is a %s: model elements are dimensioned in a plan, section, elevation or locked 3D view" % (v.Name, v.ViewType))
if isinstance(v, View3D) and (v.IsPerspective or not v.IsLocked):
    raise ValueError("3D view '%s' is not locked (or is a perspective): lock it in Revit, or dimension in a plan" % v.Name)
kind = arg("kind", "aligned") or "aligned"
if kind in ("angular", "radial"):
    raise ValueError("%s dimensions need arc references that this tool does not build: draw them in Revit; "
                     "aligned and linear dimensions are available" % kind)
if kind not in ("aligned", "linear"):
    raise ValueError("kind must be aligned, linear, angular or radial, not '%s'" % kind)
# auto: walls by their two faces (a wall's centreline gives no dimensionable reference in its view geometry), every other
# element by its centre; exterior / interior: one face of each wall (family instances use their centre).
mode = arg("reference", "auto") or "auto"
if mode not in ("auto", "center", "faces", "both", "exterior", "interior"):
    raise ValueError("reference must be auto, center, faces, both, exterior or interior, not '%s'" % mode)
explicit = arg("references") or []
element_ids = arg("element_ids") or []
if explicit and element_ids:
    raise ValueError("pass element_ids or references, not both")
if not explicit and not element_ids:
    raise ValueError("pass element_ids (in order) or references")
offset_ft = float(arg("offset_mm", 1000.0) if arg("offset_mm") is not None else 1000.0) / MM
VD = v.ViewDirection.Normalize()


def on_plane(p):
    return p.Subtract(VD.Multiply(p.Subtract(v.Origin).DotProduct(VD)))


def view_point(value, what):
    value = list(value)
    if len(value) == 3:
        return on_plane(pt(value))
    if len(value) != 2:
        raise ValueError("%s is [x, y] or [x, y, z] in mm, not %r" % (what, value))
    if abs(VD.Z) > 0.999:
        return on_plane(XYZ(float(value[0]) / MM, float(value[1]) / MM, v.Origin.Z))
    return v.Origin.Add(v.RightDirection.Multiply(float(value[0]) / MM)).Add(v.UpDirection.Multiply(float(value[1]) / MM))


line_from = view_point(arg("line_from_mm"), "line_from_mm") if arg("line_from_mm") is not None else None
line_to = view_point(arg("line_to_mm"), "line_to_mm") if arg("line_to_mm") is not None else None
if line_to is not None and line_from is None:
    raise ValueError("line_to_mm needs line_from_mm")
# Revit 2026 (seen in Revit on 2026-11-05): DimensionStyleType has no Aligned member; aligned dimension types are of the
# Linear style and linear (horizontal or vertical) ones of the LinearFixed style.
STYLE = {"aligned": DimensionStyleType.Linear, "linear": getattr(DimensionStyleType, "LinearFixed", DimensionStyleType.Linear)}
dim_types = [t for t in collect(DimensionType) if t.StyleType == STYLE[kind]]
if arg("type"):
    dim_type = find_one(dim_types, arg("type"), "%s dimension type" % kind)
else:
    dim_type = None
    group = "AlignedDimensionType" if kind == "aligned" else "LinearDimensionType"
    try:
        tid = doc.GetDefaultElementTypeId(getattr(ElementTypeGroup, group))
        dim_type = doc.GetElement(tid) if tid is not None and iid(tid) > 0 else None
    except Exception:
        dim_type = None
    if dim_type is None and dim_types:
        dim_type = sorted(dim_types, key=lambda t: iid(t.Id))[0]


def geometry_line_ref(el):
    """The reference of the (possibly hidden) line in an element's view geometry: grid axis, wall location line."""
    o = Options()
    o.ComputeReferences = True
    o.IncludeNonVisibleObjects = True
    o.View = v
    geo = el.get_Geometry(o)
    if geo is None:
        return None
    for g in geo:
        if isinstance(g, Line) and g.Reference is not None:
            return g.Reference
    return None


def measure_dir(el):
    """(direction measured, anchor point) of an element in this view."""
    if isinstance(el, Wall):
        c = el.Location.Curve if isinstance(el.Location, LocationCurve) else None
        if not isinstance(c, Line):
            raise ValueError("wall %d is curved: dimension straight walls" % iid(el.Id))
        return el.Orientation, c.Evaluate(0.5, True)
    if isinstance(el, Grid):
        c = el.Curve
        if not isinstance(c, Line):
            raise ValueError("grid %s is curved: dimension straight grids" % el.Name)
        return VD.CrossProduct(c.Direction).Normalize(), c.Evaluate(0.5, True)
    if isinstance(el, Level):
        if abs(VD.Z) > 0.5:
            raise ValueError("level %s is dimensioned in a section or elevation, not in view '%s'" % (el.Name, v.Name))
        return XYZ.BasisZ, XYZ(v.Origin.X, v.Origin.Y, el.ProjectElevation)
    if isinstance(el, ReferencePlane):
        return el.Normal, el.BubbleEnd.Add(el.FreeEnd).Multiply(0.5)
    if isinstance(el, FamilyInstance) and isinstance(el.Location, LocationPoint):
        return el.HandOrientation, el.Location.Point
    raise ValueError("element %d (%s) cannot be dimensioned by this tool: walls, grids, levels, reference planes and "
                     "family instances can" % (iid(el.Id), cat_name(el)))


# ---- references ------------------------------------------------------------------------------------------------
entries = []
if explicit:
    for r in explicit:
        if not isinstance(r, dict) or r.get("id") is None:
            raise ValueError("each reference is {id, kind, index?}, not %r" % (r,))
        rk = r.get("kind", "auto")
        if rk not in ("auto", "center", "face", "grid", "level", "point"):
            raise ValueError("reference kind must be auto, center, face, grid, level or point, not '%s'" % rk)
        entries.append((element(r.get("id")), rk, r.get("index")))
else:
    for i in element_ids:
        entries.append((element(i), mode, None))
if len(entries) < 1:
    raise ValueError("at least one element is needed")
first = entries[0][0]
md, anchor = measure_dir(first)
if line_from is not None and line_to is not None:
    if line_from.DistanceTo(line_to) < 1e-6:
        raise ValueError("line_from_mm and line_to_mm coincide")
    md = line_to.Subtract(line_from).Normalize()
md = on_plane(v.Origin.Add(md)).Subtract(v.Origin)
if md.GetLength() < 1e-9:
    raise ValueError("the dimension direction is along the view direction: choose another view")
md = md.Normalize()


def wall_refs(w, want, index):
    out = []
    if want in ("center", "both"):
        r = geometry_line_ref(w)
        # to check in Revit: a wall's location line comes back as a referenceable Line in its non-visible view geometry
        if r is None:
            raise ValueError("wall %d gives no centreline reference in view '%s': use reference 'faces', 'exterior' or "
                             "'interior' (or 'auto', which picks the faces)" % (iid(w.Id), v.Name))
        out.append(r)
    if want in ("faces", "both", "exterior", "interior"):
        faces = []
        sides = {"exterior": (ShellLayerType.Exterior,), "interior": (ShellLayerType.Interior,)}.get(
            want, (ShellLayerType.Exterior, ShellLayerType.Interior))
        for side in sides:
            refs = HostObjectUtils.GetSideFaces(w, side)
            if refs is not None and refs.Count:
                faces.append(refs[0])
        if index is not None:
            faces = faces[int(index):int(index) + 1]
        if not faces:
            raise ValueError("wall %d has no side face%s" % (iid(w.Id), "" if index is None else " %s" % index))
        out.extend(faces)
    return out


def instance_refs(fi, want, index):
    along_hand = abs(md.DotProduct(fi.HandOrientation)) >= abs(md.DotProduct(fi.FacingOrientation))
    center = FamilyInstanceReferenceType.CenterLeftRight if along_hand else FamilyInstanceReferenceType.CenterFrontBack
    sides = (FamilyInstanceReferenceType.Left, FamilyInstanceReferenceType.Right) if along_hand else \
        (FamilyInstanceReferenceType.Front, FamilyInstanceReferenceType.Back)
    out = []
    if want in ("center", "both", "auto", "exterior", "interior"):
        refs = fi.GetReferences(center)
        if not refs or refs.Count == 0:
            raise ValueError("family instance %d has no %s reference plane" % (iid(fi.Id), str(center)))
        out.append(refs[0])
    if want in ("faces", "both"):
        found = []
        for s in sides:
            refs = fi.GetReferences(s)
            if refs is not None and refs.Count:
                found.append(refs[0])
        if index is not None:
            found = found[int(index):int(index) + 1]
        if not found:
            raise ValueError("family instance %d has no %s/%s reference planes" % (iid(fi.Id), str(sides[0]), str(sides[1])))
        out.extend(found)
    return out


def datum_ref(el):
    if isinstance(el, Level):
        return el.GetPlaneReference()
    if isinstance(el, ReferencePlane):
        return el.GetReference()
    r = geometry_line_ref(el)
    # to check in Revit: a grid's axis reference comes from its view geometry (Grid.Curve.Reference is None)
    return r if r is not None else Reference(el)


refs = ReferenceArray()
used = []
for el, want, index in entries:
    if want == "face":
        want = "faces"
    if want == "auto":
        want = "faces" if isinstance(el, Wall) else "center"
    if want in ("grid", "level") or isinstance(el, (Grid, Level, ReferencePlane)):
        got = [datum_ref(el)]
    elif want == "point":
        got = [Reference(el)]
    elif isinstance(el, Wall):
        if getattr(el, "IsStackedWall", False) and want != "center":
            raise ValueError("wall %d is a stacked wall: Revit gives no face of the parent to dimension; dimension one of "
                             "its member walls (list_stacked_walls gives their ids)" % iid(el.Id))
        if abs(abs(el.Orientation.DotProduct(md)) - 1.0) > 0.01:
            raise ValueError("wall %d is not perpendicular to the dimension direction" % iid(el.Id))
        got = wall_refs(el, want, index)
    elif isinstance(el, FamilyInstance):
        if want in ("exterior", "interior"):
            want = "center"
        got = instance_refs(el, want, index)
    else:
        measure_dir(el)  # raises with the list of what can be dimensioned
        got = []
    for r in got:
        refs.Append(r)
    used.append({"id": iid(el.Id), "category": cat_name(el), "references": len(got), "reference": want})
if refs.Size < 2:
    raise ValueError("a dimension needs at least two references; these elements give %d" % refs.Size)

# ---- dimension line ----------------------------------------------------------------------------------------------
if line_from is not None:
    base = line_from
else:
    side = VD.CrossProduct(md).Normalize()
    base = on_plane(anchor).Add(side.Multiply(offset_ft))
dim_line = Line.CreateBound(base.Subtract(md.Multiply(1.0)), base.Add(md.Multiply(1.0)))
with tx("create_dimension"):
    if dim_type is not None:
        dim = doc.Create.NewDimension(v, dim_line, refs, dim_type)
    else:
        dim = doc.Create.NewDimension(v, dim_line, refs)
    if dim is None:
        raise ValueError("Revit created no dimension from these references in view '%s'" % v.Name)
    # T-9: Revit drops a reference it cannot dimension (the faces of a stacked wall or a curtain wall) without an error and
    # builds a shorter dimension; the receipt would then claim every reference. Nothing is kept in that case.
    kept = getattr(dim, "References", None)
    if kept is not None and kept.Size < refs.Size:
        raise ValueError("Revit kept %d of the %d references in view '%s' and dropped the rest (the faces of a stacked wall "
                         "or a curtain wall are not dimensionable): dimension one of its member walls, a grid line or "
                         "another element instead; nothing was kept" % (kept.Size, refs.Size, v.Name))
    doc.Regenerate()
    if dim.NumberOfSegments > 1:
        values = [round(s.Value * MM, 1) if s.Value is not None else None for s in dim.Segments]
    else:
        values = [round(dim.Value * MM, 1) if dim.Value is not None else None]
    if all(x is None or abs(x) < 1e-6 for x in values):
        raise ValueError("the dimension measures nothing in view '%s' (references not visible, or parallel to the line)" % v.Name)
result = {"id": iid(dim.Id), "view": v.Name, "kind": kind, "reference": None if explicit else mode, "type": name_of(dim_type) if dim_type is not None else None,
          "references": refs.Size, "elements": used, "values_mm": values, "total_mm": round(sum(x for x in values if x), 1),
          "line_mm": [pt_mm(dim_line.GetEndPoint(0)), pt_mm(dim_line.GetEndPoint(1))]}
