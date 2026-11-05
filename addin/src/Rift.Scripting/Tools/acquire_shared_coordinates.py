# rift-tool: write
# The host takes the shared coordinates of a Revit or CAD link instance (rvt-mcp's acquire_coordinates_from_link).
# Publishing to the link file is not offered here. inputs: link (instance id or name; a link type with one instance)
link_ref = arg("link", required=True)
rvt_instances = list(collect(RevitLinkInstance))
cad_instances = [i for i in collect(ImportInstance) if i.IsLinked]
try:
    inst = find_one(rvt_instances + cad_instances, link_ref, "link instance")
except ValueError:
    types = list(collect(RevitLinkType)) + list(collect(CADLinkType))
    lt = find_one(types, link_ref, "link")
    placed = [i for i in rvt_instances + cad_instances if iid(i.GetTypeId()) == iid(lt.Id)]
    if len(placed) != 1:
        raise ValueError("link '%s' has %d instances placed: pass the instance id" % (name_of(lt), len(placed)))
    inst = placed[0]
is_revit = isinstance(inst, RevitLinkInstance)
if is_revit and inst.GetLinkDocument() is None:
    raise ValueError("Revit link '%s' is not loaded: reload it in Manage Links first" % name_of(inst))
if doc.IsFamilyDocument:
    raise ValueError("a family document has no shared coordinates")


def coordinates():
    pl = doc.ActiveProjectLocation
    pp = pl.GetProjectPosition(XYZ.Zero)
    d = {"location": pl.Name, "east_west_mm": round(pp.EastWest * MM, 1),
         "north_south_mm": round(pp.NorthSouth * MM, 1), "elevation_mm": round(pp.Elevation * MM, 1),
         "angle_deg": round(math.degrees(pp.Angle), 6)}
    try:
        site = doc.SiteLocation
        d["latitude_deg"] = round(math.degrees(site.Latitude), 6)
        d["longitude_deg"] = round(math.degrees(site.Longitude), 6)
    except Exception:
        pass
    return d


before = coordinates()
with tx("acquire_shared_coordinates"):
    try:
        doc.AcquireCoordinates(inst.Id)
    except Exception as e:
        msg = str(getattr(e, "Message", e))
        if "same" in msg.lower() and "coordinate" in msg.lower():
            raise ValueError("the host already shares the coordinate system of link '%s': nothing to acquire" % name_of(inst))
        raise ValueError("Revit refused to acquire coordinates from '%s': %s" % (name_of(inst), msg))
    doc.Regenerate()
    after = coordinates()
result = {"link": {"id": iid(inst.Id), "name": name_of(inst), "kind": "revit" if is_revit else "cad"},
          "before": before, "after": after,
          "note": "the host's shared coordinates and geolocation now come from the link"}
