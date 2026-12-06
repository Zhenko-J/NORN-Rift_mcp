# rift-tool: write
# Create a roof by extrusion (M8 modelling): an open profile drawn in a vertical reference plane (an existing one, or one
# created through from_mm - to_mm), extruded across the plane between start_mm and end_mm. inputs: level, profile_mm
# ([u, h]: u along the plane from its start, h above the level), from_mm, to_mm, reference_plane, name, start_mm,
# end_mm, type, view
lv = level(arg("level", required=True))
z0 = lv.ProjectElevation
rp_ref = arg("reference_plane")
rp = None
plane_name = clean_text(arg("name"), 200) if arg("name") else None
if rp_ref is not None and rp_ref != "":
    rp = find_one(collect(ReferencePlane), rp_ref, "reference plane")
    if abs(rp.Normal.Z) > 1e-6:
        raise ValueError("reference plane '%s' is not vertical: an extrusion roof profile is drawn in a vertical plane" % name_of(rp))
    a = rp.BubbleEnd
    d = rp.Direction
    d = XYZ(d.X, d.Y, 0.0).Normalize()
    host_view = None
else:
    a = pt(arg("from_mm", required=True))
    b = pt(arg("to_mm", required=True))
    a, b = XYZ(a.X, a.Y, z0), XYZ(b.X, b.Y, z0)
    if a.DistanceTo(b) < 1e-6:
        raise ValueError("from_mm and to_mm coincide: they set the profile's plane")
    d = (b - a).Normalize()
    view_ref = arg("view")
    if view_ref:
        host_view = require_document_view(view_ref)
    else:
        plans = [v for v in collect(ViewPlan) if not v.IsTemplate and v.GenLevel is not None and iid(v.GenLevel.Id) == iid(lv.Id)]
        host_view = plans[0] if plans else require_document_view(None)
raw = arg("profile_mm", required=True)
if len(raw) < 2 or len(raw) > 200:
    raise ValueError("profile_mm needs between 2 and 200 points [u, h] mm")
profile_points = []
for i, v in enumerate(raw):
    if len(v) != 2:
        raise ValueError("profile point %d is [u, h] mm (along the plane, above the level), not %r" % (i + 1, v))
    profile_points.append(XYZ(a.X, a.Y, 0.0) + d * (float(v[0]) / MM) + XYZ(0.0, 0.0, z0 + float(v[1]) / MM))
profile = CurveArray()
for c in lines(profile_points, False):
    profile.Append(c)
start = float(arg("start_mm", 0.0) or 0.0) / MM
end = float(arg("end_mm", required=True)) / MM
if abs(end - start) < 1e-6:
    raise ValueError("start_mm and end_mm must differ: they bound the extrusion across the plane")
type_ref = arg("type")
roof_type = type_of(type_ref, cls=RoofType, what="roof type") if type_ref else default_type("RoofType")

with tx("create_extrusion_roof"):
    if rp is None:
        # The plane holds from_mm - to_mm and the vertical (cut vector Z).
        rp = doc.Create.NewReferencePlane(a, b, XYZ.BasisZ, host_view)
        if plane_name:
            rp.Name = plane_name
    roof = doc.Create.NewExtrusionRoof(profile, rp, lv, roof_type, start, end)
    doc.Regenerate()

bb = roof.get_BoundingBox(None)
area = roof.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)
result = {"id": iid(roof.Id), "type": name_of(roof_type), "type_id": iid(roof_type.Id), "level": name_of(lv),
          "reference_plane": iid(rp.Id), "reference_plane_name": rp.Name, "profile_points": len(profile_points),
          "start_mm": round(start * MM, 1), "end_mm": round(end * MM, 1),
          "area_m2": round(area.AsDouble() * 0.09290304, 3) if area is not None else None,
          "min_mm": pt_mm(bb.Min) if bb is not None else None, "max_mm": pt_mm(bb.Max) if bb is not None else None}
