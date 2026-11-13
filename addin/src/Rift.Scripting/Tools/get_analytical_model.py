# rift-tool: read
# Analytical members and panels (M8): geometry in mm, structural role, end releases of members, thickness of panels,
# and the physical element each one is associated with; paged by id. inputs: kind=all, physical, limit, offset
from Autodesk.Revit.DB.Structure import AnalyticalMember, AnalyticalPanel, AnalyticalToPhysicalAssociationManager


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


kind = str(arg("kind", "all") or "all")
if kind not in ("all", "member", "panel"):
    raise ValueError("kind must be all, member or panel")
mgr = AnalyticalToPhysicalAssociationManager.GetAnalyticalToPhysicalAssociationManager(doc)
only = None
if arg("physical") is not None:
    phys = element(arg("physical"), "physical element")
    linked = safe(lambda: mgr.GetAssociatedElementId(phys.Id))
    only = iid(linked) if linked is not None and iid(linked) > 0 else -1


def associated(el):
    linked = safe(lambda: mgr.GetAssociatedElementId(el.Id))
    return iid(linked) if linked is not None and iid(linked) > 0 else None


rows = []
if kind in ("all", "member"):
    for m in collect(AnalyticalMember):
        if only is not None and iid(m.Id) != only:
            continue
        c = safe(lambda: m.GetCurve())
        rows.append({"id": iid(m.Id), "kind": "member", "role": safe(lambda: str(m.StructuralRole)),
                     "from_mm": pt_mm(c.GetEndPoint(0)) if c is not None else None,
                     "to_mm": pt_mm(c.GetEndPoint(1)) if c is not None else None,
                     "length_mm": round(c.Length * MM, 1) if c is not None else None,
                     "release_start": safe(lambda: str(m.GetReleaseType(True))),
                     "release_end": safe(lambda: str(m.GetReleaseType(False))),
                     "section_type": name_of(safe(lambda: doc.GetElement(m.SectionTypeId))), "physical": associated(m)})
if kind in ("all", "panel"):
    for p in collect(AnalyticalPanel):
        if only is not None and iid(p.Id) != only:
            continue
        loop = safe(lambda: p.GetOuterContour())
        corners = [pt_mm(c.GetEndPoint(0)) for c in loop] if loop is not None else None
        rows.append({"id": iid(p.Id), "kind": "panel", "role": safe(lambda: str(p.StructuralRole)), "boundary_mm": corners,
                     "thickness_mm": safe(lambda: round(p.Thickness * MM, 1)), "physical": associated(p)})
result = page(rows, order="id", name="elements")
