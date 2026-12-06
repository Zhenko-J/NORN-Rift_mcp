# rift-tool: write
# Create a duct or pipe placeholder between two points (Duct.CreatePlaceholder, Pipe.CreatePlaceholder; M8); convert it
# later with convert_mep_placeholders. inputs: kind, from_mm, to_mm, type, system_type, level, diameter_mm | width_mm +
# height_mm
from Autodesk.Revit.DB.Mechanical import Duct, DuctType, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import Pipe, PipeType, PipingSystemType

KINDS = {"duct": (DuctType, MechanicalSystemType), "pipe": (PipeType, PipingSystemType)}


def first(cls, what):
    items = sorted(collect(cls), key=lambda t: iid(t.Id))
    if not items:
        raise ValueError("the document has no %s" % what)
    return items[0]


def positive(key):
    v = arg(key)
    if v is None:
        return None
    if float(v) <= 0:
        raise ValueError("%s must be more than 0" % key)
    return float(v)


kind = arg("kind", required=True)
if kind not in KINDS:
    raise ValueError("kind must be duct or pipe")
type_cls, sys_cls = KINDS[kind]
start = pt(arg("from_mm", required=True))
end = pt(arg("to_mm", required=True))
if start.DistanceTo(end) * MM < 1.0:
    raise ValueError("from_mm and to_mm coincide")
seg_type = find_one(collect(type_cls), arg("type"), "%s type" % kind) if arg("type") else first(type_cls, "%s type" % kind)
sys_type = (find_one(collect(sys_cls), arg("system_type"), "system type") if arg("system_type")
            else first(sys_cls, "%s system type" % kind))
diameter, width, height = positive("diameter_mm"), positive("width_mm"), positive("height_mm")
if kind == "pipe" and (width is not None or height is not None):
    raise ValueError("a pipe takes diameter_mm, not width_mm/height_mm")
if kind == "pipe":
    sizes = [("RBS_PIPE_DIAMETER_PARAM", diameter)]
else:
    sizes = [("RBS_CURVE_DIAMETER_PARAM", diameter), ("RBS_CURVE_WIDTH_PARAM", width), ("RBS_CURVE_HEIGHT_PARAM", height)]
sizes = [(b, v) for b, v in sizes if v is not None]
lvl = level(arg("level"), z_mm=min(start.Z, end.Z) * MM)
with tx("create_mep_placeholder"):
    try:
        if kind == "duct":
            seg = Duct.CreatePlaceholder(doc, sys_type.Id, seg_type.Id, lvl.Id, start, end)
        else:
            seg = Pipe.CreatePlaceholder(doc, sys_type.Id, seg_type.Id, lvl.Id, start, end)
    except Exception as e:
        raise ValueError("Revit could not create the %s placeholder: %s" % (kind, getattr(e, "Message", e)))
    for bip, v in sizes:
        p = seg.get_Parameter(getattr(BuiltInParameter, bip))
        if p is None or p.IsReadOnly or not p.Set(v / MM):
            raise ValueError("Revit refused %.1f mm for %s on a %s placeholder of type '%s'" % (v, bip, kind, name_of(seg_type)))
    doc.Regenerate()
    is_placeholder = bool(seg.IsPlaceholder)
result = {"id": iid(seg.Id), "kind": kind, "placeholder": is_placeholder,
          "type": {"id": iid(seg_type.Id), "name": name_of(seg_type)},
          "system_type": {"id": iid(sys_type.Id), "name": name_of(sys_type)}, "level": {"id": iid(lvl.Id), "name": lvl.Name},
          "from_mm": pt_mm(start), "to_mm": pt_mm(end), "length_mm": round(start.DistanceTo(end) * MM, 1)}
