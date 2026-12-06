# rift-tool: write
# Create a structural framing member (beam, brace, girder, joist, purlin) between two points (rvt-mcp's
# create_structural_beam). The member may be trimmed at the columns it meets: the length after creation is returned.
# inputs: type, family, from_mm [x, y, z], to_mm [x, y, z], level, usage=beam, z_justification=top, rotation_deg=0
from Autodesk.Revit.DB.Structure import StructuralType, StructuralInstanceUsage

sym = type_of(arg("type", required=True), family=arg("family"), cat=BuiltInCategory.OST_StructuralFraming,
              cls=FamilySymbol, what="structural framing type")
p1 = pt(arg("from_mm", required=True))
p2 = pt(arg("to_mm", required=True))
if p1.DistanceTo(p2) * MM < 1.0:
    raise ValueError("from_mm and to_mm coincide")
horizontal = math.hypot(p2.X - p1.X, p2.Y - p1.Y) * MM
usage = str(arg("usage", "beam") or "beam")
usages = {"beam": None, "brace": None, "girder": "Girder", "joist": "Joist", "purlin": "Purlin", "other": "Other"}
if usage not in usages:
    raise ValueError("usage must be one of %s" % ", ".join(sorted(usages)))
if horizontal < 1.0:
    raise ValueError("a vertical member is a column: use create_column (slanted_to_mm for an inclined one)")
z_just = str(arg("z_justification", "top") or "top")
# to check in Revit: Z_JUSTIFICATION integer values (0 top, 1 center, 2 origin, 3 bottom, as the ZJustification enum)
z_values = {"top": 0, "center": 1, "origin": 2, "bottom": 3}
if z_just not in z_values:
    raise ValueError("z_justification must be one of %s" % ", ".join(sorted(z_values)))
rotation = float(arg("rotation_deg", 0.0) or 0.0)
lvl = level(arg("level"), z_mm=min(p1.Z, p2.Z) * MM)
structural_type = StructuralType.Brace if usage == "brace" else StructuralType.Beam
instance_usage = getattr(StructuralInstanceUsage, usages[usage]) if usages[usage] else None


def set_bip(el, name, value):
    p = el.get_Parameter(getattr(BuiltInParameter, name))
    if p is None or p.IsReadOnly:
        raise ValueError("parameter %s cannot be set on this member" % name)
    if not p.Set(value):
        raise ValueError("Revit refused %s" % name)


with tx("create_beam"):
    activate(sym)
    beam = doc.Create.NewFamilyInstance(Line.CreateBound(p1, p2), sym, lvl, structural_type)
    if instance_usage is not None:
        # to check in Revit: FamilyInstance.StructuralUsage setter for girder, joist, purlin and other
        beam.StructuralUsage = instance_usage
    set_bip(beam, "Z_JUSTIFICATION", z_values[z_just])
    if rotation:
        set_bip(beam, "STRUCTURAL_BEND_DIR_ANGLE", math.radians(rotation))
    doc.Regenerate()
    loc = beam.Location
    curve = loc.Curve if isinstance(loc, LocationCurve) else None
    cut = beam.get_Parameter(BuiltInParameter.STRUCTURAL_FRAME_CUT_LENGTH)
    usage_now = str(beam.StructuralUsage)
result = {"id": iid(beam.Id), "type": {"id": iid(sym.Id), "name": name_of(sym), "family": sym.FamilyName},
          "usage": usage, "structural_usage": usage_now, "level": {"id": iid(lvl.Id), "name": name_of(lvl)},
          "z_justification": z_just, "rotation_deg": rotation,
          "requested": {"from_mm": pt_mm(p1), "to_mm": pt_mm(p2), "length_mm": round(p1.DistanceTo(p2) * MM, 1)},
          "start_mm": pt_mm(curve.GetEndPoint(0)) if curve is not None else None,
          "end_mm": pt_mm(curve.GetEndPoint(1)) if curve is not None else None,
          "length_mm": round(curve.Length * MM, 1) if curve is not None else None,
          "cut_length_mm": round(cut.AsDouble() * MM, 1) if cut is not None else None}
