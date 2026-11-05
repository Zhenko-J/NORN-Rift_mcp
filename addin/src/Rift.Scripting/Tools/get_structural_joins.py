# rift-tool: read
# Structural framing and columns with what each end is joined to (rvt-mcp's analyze_structural_connections).
# Framing: LocationCurve.get_ElementsAtJoin(0|1) and StructuralFramingUtils.IsJoinAllowedAtEnd; columns: the framing
# ends that join them plus their geometry joins. inputs: element_ids (default: all framing and columns),
# unjoined_only=false, limit, offset
from Autodesk.Revit.DB.Structure import StructuralFramingUtils

FRAMING = iid(ElementId(BuiltInCategory.OST_StructuralFraming))
COLUMNS = iid(ElementId(BuiltInCategory.OST_StructuralColumns))
unjoined_only = bool(arg("unjoined_only", False))


def cat_id(el):
    try:
        return iid(el.Category.Id) if el.Category is not None else None
    except Exception:
        return None


skipped = []
if arg("element_ids"):
    members = []
    for ref in arg("element_ids"):
        el = element(ref)
        if isinstance(el, FamilyInstance) and cat_id(el) in (FRAMING, COLUMNS):
            members.append(el)
        else:
            skipped.append({"id": iid(el.Id), "reason": "not structural framing or a structural column"})
else:
    members = [fi for fi in collect(FamilyInstance) if cat_id(fi) in (FRAMING, COLUMNS)]

# every framing element is scanned once so that columns know which framing ends meet them
all_framing = [fi for fi in collect(FamilyInstance) if cat_id(fi) == FRAMING]
ends = {}
column_hits = {}
n = len(all_framing)
for k, fi in enumerate(all_framing):
    if n > 500 and k % 500 == 0:
        report_progress(int(50.0 * k / n), "framing %d of %d" % (k, n))
    loc = fi.Location
    if not isinstance(loc, LocationCurve):
        continue
    per = []
    for end in (0, 1):
        joined = []
        try:
            for other in loc.get_ElementsAtJoin(end):
                if other is not None and iid(other.Id) != iid(fi.Id):
                    joined.append(iid(other.Id))
                    if cat_id(other) == COLUMNS:
                        column_hits.setdefault(iid(other.Id), []).append({"framing": iid(fi.Id), "end": end})
        except Exception:
            pass
        try:
            allowed = bool(StructuralFramingUtils.IsJoinAllowedAtEnd(fi, end))
        except Exception:
            allowed = None
        try:
            point = pt_mm(loc.Curve.GetEndPoint(end))
        except Exception:
            point = None
        per.append({"end": end, "point_mm": point, "join_allowed": allowed, "joined_ids": sorted(set(joined))})
    ends[iid(fi.Id)] = per

rows = []
m = len(members)
for k, el in enumerate(members):
    if m > 500 and k % 500 == 0:
        report_progress(50 + int(50.0 * k / m), "member %d of %d" % (k, m))
    d = summary(el)
    if cat_id(el) == FRAMING:
        d["kind"] = "framing"
        d["ends"] = ends.get(iid(el.Id), [])
        if not d["ends"]:
            d["note"] = "no location curve: ends cannot be read"
        d["joined"] = any(e["joined_ids"] for e in d["ends"])
    else:
        d["kind"] = "column"
        d["framing_ends"] = column_hits.get(iid(el.Id), [])
        try:
            geo = sorted(iid(i) for i in JoinGeometryUtils.GetJoinedElements(doc, el))
        except Exception:
            geo = []
        d["geometry_joined_ids"] = geo
        d["joined"] = bool(d["framing_ends"] or geo)
    if unjoined_only and d["joined"]:
        continue
    rows.append(d)
result = dict(page(rows, order="id", name="members"), skipped=skipped,
              method="framing: LocationCurve joins at each end; columns: framing ends that join them and geometry joins")
