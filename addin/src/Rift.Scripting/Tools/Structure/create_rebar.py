# rift-tool: write
# Create a straight bar set, a closed stirrup set or a set of a named rebar shape in a concrete host, laid out inside
# the host's cover (rvt-mcp's create_rebar_set and create_rebar_stirrup). Hooks are refused until validated in Revit.
# inputs: host, bar_type, shape=straight|stirrup|<shape name>, layout=single, count, spacing_mm, cover_mm,
# plane=along_length|along_width|section, hook_start, hook_end
from Autodesk.Revit.DB.Structure import Rebar, RebarBarType, RebarHostData, RebarShape, RebarStyle

# rift-years: RebarHookOrientation the hook-type overload of Rebar.CreateFromCurves (2025, 2026) is gone in 2027
# rift-years: BarTerminationsData its replacement, absent from 2025
try:
    from Autodesk.Revit.DB.Structure import RebarHookOrientation
except ImportError:
    RebarHookOrientation = None
    from Autodesk.Revit.DB.Structure import BarTerminationsData

host = element(arg("host", required=True), "host")
if arg("hook_start") or arg("hook_end"):
    raise ValueError("hooks are not offered by create_rebar until they are validated in Revit: create the bar with "
                     "run_modify (Rebar.CreateFromCurves with RebarHookType) or add hooks in Revit")
data = RebarHostData.GetRebarHostData(host)
if data is None or not data.IsValidHost():
    raise ValueError("element %d (%s) is not a valid rebar host: it must be a structural concrete beam, column, wall, "
                     "floor or foundation" % (iid(host.Id), cat_name(host)))
if arg("bar_type"):
    bar_type = type_of(arg("bar_type"), cls=RebarBarType, what="rebar bar type")
else:
    bar_types = sorted(collect(RebarBarType), key=lambda t: str(name_of(t)))
    if not bar_types:
        raise ValueError("the document has no rebar bar type: load one or pass bar_type")
    bar_type = bar_types[0]
shape_arg = str(arg("shape", "straight") or "straight")
shape = None
if shape_arg not in ("straight", "stirrup"):
    shape = find_one(collect(RebarShape), shape_arg, "rebar shape")
layout = str(arg("layout", "single") or "single")
layouts = ("single", "fixed_number", "maximum_spacing", "number_with_spacing", "minimum_clear_spacing")
if layout not in layouts:
    raise ValueError("layout must be one of %s" % ", ".join(layouts))
count = arg("count")
spacing = arg("spacing_mm")
if layout in ("fixed_number", "number_with_spacing"):
    if count is None or int(count) < 1:
        raise ValueError("layout %s needs count (1 or more)" % layout)
    count = int(count)
    if count > 10000:
        raise ValueError("count %d is over the 10000 bars a set may hold here" % count)
if layout in ("maximum_spacing", "number_with_spacing", "minimum_clear_spacing"):
    if spacing is None or float(spacing) <= 0:
        raise ValueError("layout %s needs spacing_mm (greater than 0)" % layout)
    spacing = float(spacing)
plane = str(arg("plane", "along_length") or "along_length")
if plane not in ("along_length", "along_width", "section"):
    raise ValueError("plane must be along_length, along_width or section")


def bar_diameter_ft(bt):
    for attr in ("BarModelDiameter", "BarNominalDiameter", "BarDiameter"):
        try:
            return float(getattr(bt, attr))
        except Exception:
            pass
    raise ValueError("cannot read the diameter of bar type '%s'" % name_of(bt))


def host_cover_mm(el):
    for name in ("CLEAR_COVER_OTHER", "CLEAR_COVER_BOTTOM", "CLEAR_COVER_EXTERIOR", "CLEAR_COVER"):
        bip = getattr(BuiltInParameter, name, None)
        p = el.get_Parameter(bip) if bip is not None else None
        if p is None:
            continue
        ct = doc.GetElement(p.AsElementId())
        try:
            return ct.CoverDistance * MM
        except Exception:
            continue
    raise ValueError("the host's cover cannot be read: pass cover_mm")


cover = float(arg("cover_mm")) if arg("cover_mm") is not None else host_cover_mm(host)
if cover < 0:
    raise ValueError("cover_mm must be 0 or more")

# The host's frame: u along its length, v across, w = u x v; extents from its solid geometry projected on the frame.
loc = host.Location
cat = iid(host.Category.Id) if host.Category is not None else None
COLUMNS = iid(ElementId(BuiltInCategory.OST_StructuralColumns))
if isinstance(loc, LocationCurve) and isinstance(loc.Curve, Line):
    u = loc.Curve.Direction.Normalize()
    v = XYZ.BasisZ.CrossProduct(u)
    v = XYZ.BasisX if v.GetLength() < 1e-9 else v.Normalize()
elif cat == COLUMNS and isinstance(loc, LocationPoint):
    u = XYZ.BasisZ
    v = XYZ(math.cos(loc.Rotation), math.sin(loc.Rotation), 0.0)
elif isinstance(loc, LocationPoint):
    u = XYZ(math.cos(loc.Rotation), math.sin(loc.Rotation), 0.0)
    v = XYZ.BasisZ.CrossProduct(u).Normalize()
elif isinstance(loc, LocationCurve):
    raise ValueError("host %d has a curved location: create curved bars with run_modify" % iid(host.Id))
else:
    u, v = XYZ.BasisX, XYZ.BasisY
w = u.CrossProduct(v).Normalize()


def solid_points(el):
    out = []
    opts = Options()
    opts.ComputeReferences = False
    opts.IncludeNonVisibleObjects = False

    def walk(geo):
        for g in geo:
            if isinstance(g, Solid) and g.Volume > 1e-9:
                for e in g.Edges:
                    out.extend(e.Tessellate())
            elif isinstance(g, GeometryInstance):
                walk(g.GetInstanceGeometry())
    walk(el.get_Geometry(opts))
    return out


points = solid_points(host)
if not points:
    raise ValueError("host %d has no solid geometry to place rebar in" % iid(host.Id))
axes = {"u": u, "v": v, "w": w}
ext = {}
for k, a in axes.items():
    vals = [p.DotProduct(a) for p in points]
    ext[k] = (min(vals), max(vals))
diameter = bar_diameter_ft(bar_type)
off = cover / MM + diameter / 2.0
for k in ext:
    if ext[k][1] - ext[k][0] <= 2 * off + 1e-6:
        raise ValueError("the host is too thin for a cover of %.0f mm and bar type '%s' (%s side %.0f mm)" % (
            cover, name_of(bar_type), k, (ext[k][1] - ext[k][0]) * MM))


def at(cu, cv, cw):
    return u.Multiply(cu) + v.Multiply(cv) + w.Multiply(cw)


lo = dict((k, ext[k][0] + off) for k in ext)
hi = dict((k, ext[k][1] - off) for k in ext)
# distribution axis (the set's normal) and, for a straight bar, the bar axis
norm_axis = {"along_length": "v", "along_width": "u", "section": "u"}[plane]
if shape_arg == "straight":
    bar_axis = {"along_length": "u", "along_width": "v", "section": "w"}[plane]
else:
    norm_axis = {"section": "u", "along_length": "v", "along_width": "w"}[plane]
plane_axes = {"u": ("v", "w"), "v": ("w", "u"), "w": ("u", "v")}[norm_axis]
normal = axes[norm_axis]
array_length = hi[norm_axis] - lo[norm_axis]
if layout == "number_with_spacing" and (count - 1) * spacing / MM > array_length + 1e-6:
    raise ValueError("%d bars at %.0f mm need %.0f mm; the host offers %.0f mm inside its cover" % (
        count, spacing, (count - 1) * spacing, array_length * MM))


def coord(axis_name, value, base):
    d = dict(base)
    d[axis_name] = value
    return at(d["u"], d["v"], d["w"])


curves = List[Curve]()
if shape_arg == "straight":
    base = dict(lo)
    curves.Add(Line.CreateBound(coord(bar_axis, lo[bar_axis], base), coord(bar_axis, hi[bar_axis], base)))
    style = RebarStyle.Standard
elif shape_arg == "stirrup":
    a, b = plane_axes
    n0 = lo[norm_axis]
    corners = []
    for ca, cb in ((lo[a], lo[b]), (hi[a], lo[b]), (hi[a], hi[b]), (lo[a], hi[b])):
        d = {norm_axis: n0, a: ca, b: cb}
        corners.append(at(d["u"], d["v"], d["w"]))
    for c in lines(corners, True):
        curves.Add(c)
    style = RebarStyle.StirrupTie
else:
    a, b = plane_axes
    d = {norm_axis: lo[norm_axis], a: lo[a], b: lo[b]}
    origin = at(d["u"], d["v"], d["w"])
    x_vec = axes[a].Multiply(hi[a] - lo[a])
    y_vec = axes[b].Multiply(hi[b] - lo[b])
    style = None

with tx("create_rebar"):
    try:
        if shape is None:
            # to check in Revit: closed stirrup (StirrupTie, 4 lines) accepted without hooks by the 2026 overload
            if RebarHookOrientation is not None:
                rebar = Rebar.CreateFromCurves(doc, style, bar_type, None, None, host, normal, curves,
                                               RebarHookOrientation.Left, RebarHookOrientation.Left, True, True)
            else:
                # Revit 2027: no hooks = default terminations. to check in Revit 2027
                rebar = Rebar.CreateFromCurves(doc, style, bar_type, host, normal, curves,
                                               BarTerminationsData(doc), True, True)
        else:
            # to check in Revit: CreateFromRebarShape fits the shape in the box origin + x_vec, y_vec
            rebar = Rebar.CreateFromRebarShape(doc, shape, bar_type, host, origin, x_vec, y_vec)
    except Exception as e:
        raise ValueError("Revit refused the rebar in host %d: %s" % (iid(host.Id), getattr(e, "Message", e)))
    if rebar is None:
        raise ValueError("Revit created no rebar in host %d (check the shape and the plane)" % iid(host.Id))
    acc = rebar.GetShapeDrivenAccessor()
    if layout == "single":
        acc.SetLayoutAsSingle()
    elif layout == "fixed_number":
        acc.SetLayoutAsFixedNumber(count, array_length, True, True, True)
    elif layout == "maximum_spacing":
        acc.SetLayoutAsMaximumSpacing(spacing / MM, array_length, True, True, True)
    elif layout == "number_with_spacing":
        acc.SetLayoutAsNumberWithSpacing(count, spacing / MM, True, True, True)
    else:
        acc.SetLayoutAsMinimumClearSpacing(spacing / MM, array_length, True, True, True)
    doc.Regenerate()
    quantity = int(rebar.NumberOfBarPositions)
    total_length = round(rebar.TotalLength * MM, 1)
    rule = str(rebar.LayoutRule)
    shape_now = doc.GetElement(rebar.GetShapeId())
result = {"id": iid(rebar.Id), "host": {"id": iid(host.Id), "name": name_of(host), "category": cat_name(host)},
          "bar_type": {"id": iid(bar_type.Id), "name": name_of(bar_type), "diameter_mm": round(diameter * MM, 1)},
          "shape": name_of(shape_now) if shape_now is not None else shape_arg, "plane": plane, "layout": rule,
          "quantity": quantity, "total_length_mm": total_length, "cover_mm": round(cover, 1),
          "array_length_mm": round(array_length * MM, 1), "normal": [round(normal.X, 4), round(normal.Y, 4),
                                                                      round(normal.Z, 4)],
          "curves_mm": [[pt_mm(c.GetEndPoint(0)), pt_mm(c.GetEndPoint(1))] for c in curves]}
