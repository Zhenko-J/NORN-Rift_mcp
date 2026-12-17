# rift-tool: write
# Draw a revision cloud in a view or on a sheet, tied to a revision (RevisionCloud.Create): around a closed polygon, or
# around elements of the view with a margin (M8, ADR-043). Points are in the view's plane: model [x, y] mm in a plan,
# sheet [x, y] mm on a sheet, [right, up] mm from the view origin in a section or elevation.
# inputs: view, revision, boundary_mm, around_element_ids, margin_mm=300, comments
v = require_document_view(arg("view", required=True))
if v.ViewType in (ViewType.Schedule, ViewType.ProjectBrowser) or isinstance(v, View3D):
    raise ValueError("view '%s' is a %s: clouds go in a plan, section, elevation, drafting view, legend or sheet"
                     % (v.Name, v.ViewType))
rev_ref = arg("revision", required=True)
revs = [doc.GetElement(i) for i in Revision.GetAllRevisionIds(doc)]
rev = None
if is_id(rev_ref):
    rev = next((r for r in revs if iid(r.Id) == int(rev_ref)), None)
    if rev is None:
        rev = next((r for r in revs if r.SequenceNumber == int(rev_ref)), None)
if rev is None:
    text = str(rev_ref)
    match = [r for r in revs if r.RevisionNumber == text or r.Description == text]
    if len(match) > 1:
        raise refusal("ambiguous", "revision '%s' is ambiguous: pass its id" % text, candidates=candidate_rows(match))
    rev = match[0] if match else None
if rev is None:
    raise refusal("not_found", "revision '%s' not found (id, sequence number, revision number or description; list_revisions)" % rev_ref)
if rev.Issued:
    raise ValueError("revision %s is issued: Revit does not add clouds to an issued revision (un-issue it first)"
                     % rev.RevisionNumber)
comments = clean_text(arg("comments"), 500) if arg("comments") else None
flat_view = isinstance(v, (ViewPlan, ViewSheet, ViewDrafting)) or abs(v.ViewDirection.Z) > 0.999


def view_point(value):
    value = list(value)
    if len(value) == 3:
        return pt(value)
    if len(value) != 2:
        raise ValueError("a point is [x, y] or [x, y, z] mm, not %r" % (value,))
    if flat_view:
        return XYZ(float(value[0]) / MM, float(value[1]) / MM, v.Origin.Z if not isinstance(v, ViewSheet) else 0.0)
    return v.Origin.Add(v.RightDirection.Multiply(float(value[0]) / MM)).Add(v.UpDirection.Multiply(float(value[1]) / MM))


boundary = arg("boundary_mm")
around = arg("around_element_ids")
if bool(boundary) == bool(around):
    raise ValueError("pass boundary_mm (a closed polygon) or around_element_ids, one of them")
if boundary:
    corners = [view_point(p) for p in boundary]
    if len(corners) > 200:
        raise ValueError("at most 200 points in a cloud boundary")
else:
    margin = float(arg("margin_mm", 300.0) if arg("margin_mm") is not None else 300.0) / MM
    right, up = v.RightDirection, v.UpDirection
    us, ws = [], []
    origin = v.Origin
    for r in around:
        e = element(r)
        bb = e.get_BoundingBox(v) or e.get_BoundingBox(None)
        if bb is None:
            raise ValueError("element %s has no bounding box in view '%s'" % (r, v.Name))
        for x in (bb.Min.X, bb.Max.X):
            for y in (bb.Min.Y, bb.Max.Y):
                for z in (bb.Min.Z, bb.Max.Z):
                    q = bb.Transform.OfPoint(XYZ(x, y, z)).Subtract(origin)
                    us.append(q.DotProduct(right))
                    ws.append(q.DotProduct(up))
    u0, u1, w0, w1 = min(us) - margin, max(us) + margin, min(ws) - margin, max(ws) + margin

    def at(u, w):
        return origin.Add(right.Multiply(u)).Add(up.Multiply(w))

    corners = [at(u0, w0), at(u1, w0), at(u1, w1), at(u0, w1)]
curves = List[Curve]()
for c in lines(corners, closed=True):
    curves.Add(c)

with tx("create_revision_cloud"):
    try:
        cloud = RevisionCloud.Create(doc, v, rev.Id, curves)
    except Exception as e:
        raise ValueError("Revit refused the cloud in view '%s': %s" % (v.Name, e))
    if comments:
        p = cloud.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        if p is not None and not p.IsReadOnly:
            p.Set(comments)
    doc.Regenerate()
    sheets = [iid(i) for i in cloud.GetSheetIds()]

result = {"id": iid(cloud.Id), "view": v.Name, "revision": {"id": iid(rev.Id), "number": rev.RevisionNumber,
                                                             "sequence": rev.SequenceNumber, "description": rev.Description},
          "corners_mm": [pt_mm(p) for p in corners], "on_sheets": sheets}
