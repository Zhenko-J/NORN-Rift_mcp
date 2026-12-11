# rift-tool: write
# Create a callout in a plan, section or elevation: a view of the same kind, a detail view, or a reference callout to a
# new drafting view (rvt-mcp's create_callout_view). Plans take [x, y] model mm (z = the plan's level); sections and
# elevations take [x, y, z] model mm. inputs: parent_view, min_mm, max_mm, name, type=same|detail|drafting, template
PLAN_TYPES = (ViewType.FloorPlan, ViewType.CeilingPlan, ViewType.EngineeringPlan, ViewType.AreaPlan)
SECTION_TYPES = (ViewType.Section, ViewType.Elevation, ViewType.Detail)
parent = require_document_view(arg("parent_view", required=True))
if parent.ViewType not in PLAN_TYPES and parent.ViewType not in SECTION_TYPES:
    raise ValueError("view '%s' is a %s: a callout goes in a plan, a section, an elevation or a detail view" % (parent.Name, parent.ViewType))
kind = str(arg("type", "same") or "same")
if kind not in ("same", "detail", "drafting"):
    raise ValueError("type '%s' unknown (same, detail, drafting)" % kind)


def corner(v):
    v = list(v or [])
    if parent.ViewType in PLAN_TYPES:
        z = parent.GenLevel.ProjectElevation * MM if parent.GenLevel is not None else 0.0
        return pt(v, z)
    # to check in Revit: CreateCallout in a section or elevation takes model points lying in the parent's plane
    if len(v) != 3:
        raise ValueError("a callout in a section or elevation takes [x, y, z] model mm corners")
    return pt(v)


p1 = corner(arg("min_mm", required=True))
p2 = corner(arg("max_mm", required=True))
if p1.DistanceTo(p2) * MM < 1:
    raise ValueError("min_mm and max_mm coincide")

notes = []
if kind == "same" and parent.ViewType in SECTION_TYPES:
    # a callout of a section or elevation is a detail view in Revit
    notes.append("a callout of a %s is a detail view" % parent.ViewType)
    kind = "detail"
if kind == "same":
    vft = doc.GetElement(parent.GetTypeId())
    out_type = parent.ViewType
elif kind == "detail":
    found = sorted([t for t in collect(ViewFamilyType) if t.ViewFamily == ViewFamily.Detail], key=lambda t: iid(t.Id))
    if not found:
        raise ValueError("the document has no detail view type: create one in Revit, or use type 'same'")
    vft = found[0]
    out_type = ViewType.Detail
else:
    found = sorted([t for t in collect(ViewFamilyType) if t.ViewFamily == ViewFamily.Drafting], key=lambda t: iid(t.Id))
    if not found:
        raise ValueError("the document has no drafting view type: create one in Revit, or use type 'same'")
    vft = found[0]
    out_type = ViewType.DraftingView
if vft is None:
    raise ValueError("view '%s' has no view type to repeat: use type 'detail'" % parent.Name)

name = clean_text(arg("name"), 200) if arg("name") else None
if name is not None and any(v.Name == name and v.ViewType == out_type for v in views(False)):
    raise ValueError("a %s view named '%s' already exists" % (out_type, name))
tpl = template(arg("template")) if arg("template") else None
if tpl is not None and tpl.ViewType != out_type:
    raise ValueError("view template '%s' is for %s views, not %s" % (tpl.Name, tpl.ViewType, out_type))

with tx("create_callout"):
    if kind == "drafting":
        v = ViewDrafting.Create(doc, vft.Id)
        doc.Regenerate()
        ViewSection.CreateReferenceCallout(doc, parent.Id, v.Id, p1, p2)
    else:
        v = ViewSection.CreateCallout(doc, parent.Id, vft.Id, p1, p2)
    if name:
        v.Name = name
    if tpl is not None:
        v.ViewTemplateId = tpl.Id
    doc.Regenerate()

d = {"id": iid(v.Id), "name": v.Name, "view_type": str(v.ViewType), "type": name_of(doc.GetElement(v.GetTypeId())),
     "parent": {"id": iid(parent.Id), "name": parent.Name}, "kind": kind,
     "template": tpl.Name if tpl is not None else None, "min_mm": pt_mm(p1), "max_mm": pt_mm(p2)}
if kind == "drafting":
    notes.append("a reference callout in '%s' points to the new drafting view" % parent.Name)
d["notes"] = notes
try:
    d["scale"] = v.Scale
except Exception:
    d["scale"] = None
result = d
