# rift-tool: write
# Set the common rebar cover of concrete hosts (RebarHostData.SetCommonCoverType) to a cover type found by name, or by
# distance; a cover type of that distance is created when none exists (RebarCoverType.Create; M8).
# inputs: hosts, cover_type, cover_mm
from Autodesk.Revit.DB.Structure import RebarCoverType, RebarHostData


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def cover_of(data):
    ct = safe(lambda: data.GetCommonCoverType())
    return {"name": name_of(ct), "cover_mm": round(ct.CoverDistance * MM, 1)} if ct is not None else None


if not arg("cover_type") and arg("cover_mm") is None:
    raise ValueError("pass cover_type or cover_mm")
cover_type = None
new_name = None
distance = None
if arg("cover_type"):
    cover_type = find_one(collect(RebarCoverType), arg("cover_type"), "rebar cover type")
else:
    distance = float(arg("cover_mm"))
    if distance <= 0:
        raise ValueError("cover_mm must be more than 0")
    same = [t for t in collect(RebarCoverType) if abs(t.CoverDistance * MM - distance) < 0.05]
    if same:
        cover_type = sorted(same, key=lambda t: iid(t.Id))[0]
    else:
        new_name = clean_text("Cover %g mm" % distance, 255)
        if any(name_of(t) == new_name for t in collect(RebarCoverType)):
            raise ValueError("a cover type named '%s' exists with another distance" % new_name)
hosts = []
for ref in arg("hosts", required=True):
    h = element(ref, "host")
    data = RebarHostData.GetRebarHostData(h)
    if data is None or not data.IsValidHost():
        raise ValueError("element %d (%s) is not a valid rebar host" % (iid(h.Id), cat_name(h)))
    if all(iid(x.Id) != iid(h.Id) for x, d in hosts):
        hosts.append((h, data))
before = [dict(id=iid(h.Id), cover=cover_of(d)) for h, d in hosts]
with tx("set_rebar_cover"):
    created = None
    if cover_type is None:
        cover_type = RebarCoverType.Create(doc, new_name, distance / MM)
        created = iid(cover_type.Id)
    for h, d in hosts:
        try:
            d.SetCommonCoverType(cover_type)
        except Exception as e:
            raise ValueError("Revit refused the cover on host %d: %s" % (iid(h.Id), getattr(e, "Message", e)))
    doc.Regenerate()
    after = [dict(id=iid(h.Id), cover=cover_of(RebarHostData.GetRebarHostData(h))) for h, d in hosts]
result = {"cover_type": {"id": iid(cover_type.Id), "name": name_of(cover_type),
                         "cover_mm": round(cover_type.CoverDistance * MM, 1), "created": created is not None},
          "hosts": listed([iid(h.Id) for h, d in hosts]), "before": before[:200], "after": after[:200]}
