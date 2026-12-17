# rift-tool: read
# The coordinate system of the document: internal origin, project base point, survey point, active and named project
# locations, site; and for a Revit or CAD link its transforms and origins in host coordinates (rvt-mcp's
# get_project_coordinate_system and get_link_coordinate_system). inputs: link, include_locations=true
link_ref = arg("link")
include_locations = bool(arg("include_locations", True))


def deg(rad):
    return round(math.degrees(rad), 6)


def vec(v):
    return [round(v.X, 9), round(v.Y, 9), round(v.Z, 9)]


def xform(t):
    return {"origin_mm": pt_mm(t.Origin), "basis_x": vec(t.BasisX), "basis_y": vec(t.BasisY), "basis_z": vec(t.BasisZ),
            "rotation_deg": deg(math.atan2(t.BasisX.Y, t.BasisX.X))}


def position(pp):
    return {"east_mm": round(pp.EastWest * MM, 1), "north_mm": round(pp.NorthSouth * MM, 1),
            "elevation_mm": round(pp.Elevation * MM, 1), "angle_to_true_north_deg": deg(pp.Angle)}


def base_point(bp):
    if bp is None:
        return None
    d = {"id": iid(bp.Id), "position_mm": pt_mm(bp.Position), "shared_position_mm": pt_mm(bp.SharedPosition)}
    try:
        d["clipped"] = bool(bp.Clipped)
    except Exception:
        d["clipped"] = None
    try:
        d["pinned"] = bool(bp.Pinned)
    except Exception:
        pass
    for key, bip in (("east_mm", "BASEPOINT_EASTWEST_PARAM"), ("north_mm", "BASEPOINT_NORTHSOUTH_PARAM"),
                     ("elevation_mm", "BASEPOINT_ELEVATION_PARAM")):
        p = bp.get_Parameter(getattr(BuiltInParameter, bip))
        d[key] = round(p.AsDouble() * MM, 1) if p is not None else None
    p = bp.get_Parameter(BuiltInParameter.BASEPOINT_ANGLETON_PARAM)
    if p is not None:
        d["angle_to_true_north_deg"] = deg(p.AsDouble())
    return d


def internal_to_shared(location, pbp):
    # to check in Revit: direction of ProjectLocation.GetTotalTransform; settled here on the base point's Position/SharedPosition.
    t = location.GetTotalTransform()
    if pbp is not None:
        if t.Inverse.OfPoint(pbp.Position).DistanceTo(pbp.SharedPosition) < t.OfPoint(pbp.Position).DistanceTo(pbp.SharedPosition):
            return t.Inverse
    return t


def locations_of(d, active):
    out = []
    for loc in d.ProjectLocations:
        row = {"id": iid(loc.Id), "name": loc.Name, "active": active is not None and iid(loc.Id) == iid(active.Id)}
        try:
            row["position"] = position(loc.GetProjectPosition(XYZ.Zero))
        except Exception:
            pass
        out.append(row)
    return sorted(out, key=lambda r: ((r["name"] or "").lower(), r["id"]))


pbp = BasePoint.GetProjectBasePoint(doc)
survey = BasePoint.GetSurveyPoint(doc)
active = doc.ActiveProjectLocation
to_shared = internal_to_shared(active, pbp) if active is not None else Transform.Identity

origin = None
try:
    io = InternalOrigin.Get(doc)
    origin = {"id": iid(io.Id), "position_mm": pt_mm(io.Position), "shared_position_mm": pt_mm(io.SharedPosition)}
except Exception:
    origin = {"position_mm": [0.0, 0.0, 0.0], "shared_position_mm": pt_mm(to_shared.OfPoint(XYZ.Zero))}

site = None
try:
    s = doc.SiteLocation
    site = {"place_name": s.PlaceName, "latitude_deg": deg(s.Latitude), "longitude_deg": deg(s.Longitude),
            "time_zone": s.TimeZone}
except Exception:
    pass

link = None
if link_ref is not None and link_ref != "":
    candidates = list(collect(RevitLinkInstance)) + list(collect(ImportInstance))

    def label(el):
        t = doc.GetElement(el.GetTypeId())
        return name_of(t) if t is not None else None

    target = None
    if is_id(link_ref):
        want = int(link_ref)
        found = [c for c in candidates if iid(c.Id) == want or iid(c.GetTypeId()) == want]
        if len(found) == 1:
            target = found[0]
        elif len(found) > 1:
            raise ValueError("link %s is placed %d times: pass the instance id (%s)" % (
                link_ref, len(found), ", ".join(str(iid(c.Id)) for c in found)))
    if target is None:
        text = str(link_ref)
        for match in (lambda c: name_of(c) == text or label(c) == text,
                      lambda c: (name_of(c) or "").lower() == text.lower() or (label(c) or "").lower() == text.lower()):
            found = [c for c in candidates if match(c)]
            if len(found) == 1:
                target = found[0]
                break
            if len(found) > 1:
                raise refusal("ambiguous", "link '%s' is ambiguous (%d instances): pass the instance id (%s)" % (
                    text, len(found), ", ".join(str(iid(c.Id)) for c in found[:20])))
    if target is None:
        raise refusal("not_found", "link '%s' not found among the Revit links and CAD instances" % link_ref)
    total = target.GetTotalTransform()
    link = {"id": iid(target.Id), "name": name_of(target), "type": label(target), "type_id": iid(target.GetTypeId()),
            "kind": "revit" if isinstance(target, RevitLinkInstance) else "cad",
            "instance_transform": xform(target.GetTransform()), "total_transform": xform(total),
            "origin_internal_mm": pt_mm(total.Origin), "origin_shared_mm": pt_mm(to_shared.OfPoint(total.Origin))}
    if isinstance(target, ImportInstance):
        link["linked"] = bool(target.IsLinked)
    else:
        ld = target.GetLinkDocument()
        link["loaded"] = ld is not None
        if ld is not None:
            lpbp = BasePoint.GetProjectBasePoint(ld)
            lsp = BasePoint.GetSurveyPoint(ld)
            if lpbp is not None:
                link["project_base_point_host_mm"] = pt_mm(total.OfPoint(lpbp.Position))
            if lsp is not None:
                link["survey_point_host_mm"] = pt_mm(total.OfPoint(lsp.Position))
            lactive = ld.ActiveProjectLocation
            link["active_location"] = lactive.Name if lactive is not None else None
            if include_locations:
                link["locations"] = locations_of(ld, lactive)

result = {"internal_origin": origin, "project_base_point": base_point(pbp), "survey_point": base_point(survey),
          "active_location": {"id": iid(active.Id), "name": active.Name,
                              "position": position(active.GetProjectPosition(XYZ.Zero)),
                              "internal_to_shared": xform(to_shared)} if active is not None else None,
          "locations": locations_of(doc, active) if include_locations else None,
          "site": site, "link": link}
