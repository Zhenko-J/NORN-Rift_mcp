# rift-tool: write
# Place line-based detail families along segments in a view: line-based detail components, break lines, line-based
# annotation symbols (Creation.Document.NewFamilyInstance(Line, FamilySymbol, View)). Point-based detail components
# and generic annotations are placed with place_family_instance (view); Revit's API has no call that creates a
# repeating detail (M8, ADR-043). Points are in the view's plane: model [x, y] mm in a plan, [right, up] mm from the
# view origin in a section or elevation. inputs: view, type, family, segments_mm, flip=false
MAX_SEGMENTS = 500

v = require_document_view(arg("view", required=True))
if v.ViewType in (ViewType.Schedule, ViewType.ProjectBrowser) or isinstance(v, View3D):
    raise ValueError("view '%s' is a %s: detail families go in a plan, section, elevation, drafting view, legend or sheet"
                     % (v.Name, v.ViewType))
sym = type_of(arg("type", required=True), family=arg("family"), cls=FamilySymbol, what="family type")
placement = str(sym.Family.FamilyPlacementType)
if placement == "ViewBased":
    raise ValueError("family '%s' is placed at a point: use place_family_instance with view" % name_of(sym.Family))
if placement != "CurveBasedDetail":
    raise ValueError("family '%s' is not a line-based detail family (%s): line-based detail components and "
                     "annotations are" % (name_of(sym.Family), placement))
segs = arg("segments_mm", required=True)
if len(segs) > MAX_SEGMENTS:
    raise ValueError("at most %d segments in one call (%d given)" % (MAX_SEGMENTS, len(segs)))
flip = bool(arg("flip", False))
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


plan = []
for i, s in enumerate(segs):
    s = list(s)
    if len(s) != 2:
        raise ValueError("segment %d is [[x, y], [x, y]] mm" % (i + 1))
    a, b = view_point(s[0]), view_point(s[1])
    if a.DistanceTo(b) * MM < 1.0:
        raise ValueError("segment %d is shorter than 1 mm" % (i + 1))
    plan.append(Line.CreateBound(a, b))

made = []
with tx("place_line_based_detail"):
    activate(sym)
    for line in plan:
        try:
            fi = doc.Create.NewFamilyInstance(line, sym, v)
        except Exception as e:
            raise ValueError("Revit refused to place '%s' in view '%s': %s" % (name_of(sym), v.Name, e))
        if flip and fi.CanFlipFacing:
            fi.flipFacing()
        made.append(fi)
    doc.Regenerate()

result = {"view": v.Name, "type": name_of(sym), "family": name_of(sym.Family), "created": listed(ids_of(made)),
          "lengths_mm": [round(l.Length * MM, 1) for l in plan[:200]]}
