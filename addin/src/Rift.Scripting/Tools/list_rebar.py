# rift-tool: read
# Rebar sets with bar type, diameter, quantity, layout, length and host (rvt-mcp's list_rebar). Area and path
# reinforcement systems are not listed. inputs: host (id), view, bar_type, limit, offset
from Autodesk.Revit.DB.Structure import Rebar, RebarBarType

host_ref = arg("host")
host_id = None
if host_ref is not None:
    host_id = iid(element(host_ref, "host").Id)
v = view(arg("view")) if arg("view") else None
bar_type = None
if arg("bar_type"):
    bar_type = type_of(arg("bar_type"), cls=RebarBarType, what="rebar bar type")

col = FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)
bars = list(col.OfClass(Rebar))


def length_mm(value):
    try:
        return round(float(value) * MM, 1)
    except Exception:
        return None


def diameters(bt):
    d = {}
    for attr, key in (("BarNominalDiameter", "nominal_diameter_mm"), ("BarModelDiameter", "model_diameter_mm")):
        try:
            d[key] = length_mm(getattr(bt, attr))
        except Exception:
            pass
    if not d:
        try:
            d["nominal_diameter_mm"] = length_mm(bt.BarDiameter)
        except Exception:
            pass
    return d


rows = []
n = len(bars)
for k, r in enumerate(bars):
    if n > 500 and k % 500 == 0:
        report_progress(int(100.0 * k / n), "rebar %d of %d" % (k, n))
    try:
        hid = r.GetHostId()
    except Exception:
        hid = None
    if host_id is not None and (hid is None or iid(hid) != host_id):
        continue
    tid = r.GetTypeId()
    if bar_type is not None and iid(tid) != iid(bar_type.Id):
        continue
    bt = doc.GetElement(tid)
    d = {"id": iid(r.Id), "name": name_of(r),
         "bar_type": {"id": iid(tid), "name": name_of(bt) if bt is not None else None}}
    if bt is not None:
        d.update(diameters(bt))
    try:
        d["quantity"] = int(r.NumberOfBarPositions)
    except Exception:
        d["quantity"] = None
    try:
        d["layout"] = str(r.LayoutRule)
    except Exception:
        d["layout"] = None
    try:
        if d["layout"] not in (None, "Single"):
            d["spacing_mm"] = length_mm(r.MaxSpacing)
            d["array_length_mm"] = length_mm(r.ArrayLength)
    except Exception:
        pass
    try:
        d["total_length_mm"] = length_mm(r.TotalLength)
    except Exception:
        pass
    try:
        shape = doc.GetElement(r.GetShapeId())
        d["shape"] = name_of(shape) if shape is not None else None
        d["style"] = str(shape.RebarStyle) if shape is not None else None
    except Exception:
        pass
    host = doc.GetElement(hid) if hid is not None and iid(hid) > 0 else None
    d["host"] = {"id": iid(hid) if hid is not None else None, "name": name_of(host) if host is not None else None,
                 "category": cat_name(host) if host is not None else None}
    rows.append(d)
filters = {"host": host_id, "view": iid(v.Id) if v is not None else None,
           "bar_type": iid(bar_type.Id) if bar_type is not None else None}
result = dict(page(rows, order="id", name="rebar"), filters=filters)
