# rift-tool: write
# Create an analytical member (a line, AnalyticalMember.Create) or an analytical panel (a closed planar boundary,
# AnalyticalPanel.Create), optionally associated with a physical element (AnalyticalToPhysicalAssociationManager; M8).
# inputs: kind, from_mm, to_mm, boundary_mm, physical
from Autodesk.Revit.DB.Structure import AnalyticalMember, AnalyticalPanel, AnalyticalToPhysicalAssociationManager


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


kind = arg("kind", required=True)
if kind not in ("member", "panel"):
    raise ValueError("kind must be member or panel")
curve = None
loop = None
corners = []
if kind == "member":
    p1, p2 = pt(arg("from_mm", required=True)), pt(arg("to_mm", required=True))
    if p1.DistanceTo(p2) * MM < 1.0:
        raise ValueError("from_mm and to_mm coincide")
    curve = Line.CreateBound(p1, p2)
    if not AnalyticalMember.IsValidCurve(curve):
        raise ValueError("Revit refuses this curve for an analytical member")
else:
    corners = pts(arg("boundary_mm", required=True))
    loop = curve_loop(corners)
    if not loop.HasPlane():
        raise ValueError("an analytical panel boundary must be planar")
physical = element(arg("physical"), "physical element") if arg("physical") is not None else None
mgr = AnalyticalToPhysicalAssociationManager.GetAnalyticalToPhysicalAssociationManager(doc)
if physical is not None and mgr.HasAssociation(physical.Id):
    raise ValueError("element %d is already associated with analytical element %d" % (
        iid(physical.Id), iid(mgr.GetAssociatedElementId(physical.Id))))
with tx("create_analytical_element"):
    try:
        made = AnalyticalMember.Create(doc, curve) if kind == "member" else AnalyticalPanel.Create(doc, loop)
        if physical is not None:
            mgr.AddAssociation(made.Id, physical.Id)
    except Exception as e:
        raise ValueError("Revit could not create the analytical %s: %s" % (kind, getattr(e, "Message", e)))
    doc.Regenerate()
    linked = safe(lambda: mgr.GetAssociatedElementId(made.Id))
    role = safe(lambda: str(made.StructuralRole))
result = {"id": iid(made.Id), "kind": kind, "structural_role": role,
          "from_mm": pt_mm(curve.GetEndPoint(0)) if curve is not None else None,
          "to_mm": pt_mm(curve.GetEndPoint(1)) if curve is not None else None,
          "length_mm": round(curve.Length * MM, 1) if curve is not None else None,
          "boundary_mm": [pt_mm(c) for c in corners] if corners else None,
          "physical": iid(linked) if linked is not None and iid(linked) > 0 else None}
