# rift-tool: write
# Project location (M8, ADR-043): the angle from project north to true north and the named site (location) it belongs
# to, the site's place, latitude, longitude and time zone. A site named that does not exist is created as a copy of the
# active one. The project base point's coordinates are set with set_project_base_point.
# inputs: site (name of a named location; made active, created when missing), rename_site, angle_to_true_north_deg,
# latitude_deg, longitude_deg, place_name, time_zone (hours from UTC)
site_name = clean_text(arg("site"), 250).strip() if arg("site") else None
rename = clean_text(arg("rename_site"), 250).strip() if arg("rename_site") else None
angle = arg("angle_to_true_north_deg")
lat, lon = arg("latitude_deg"), arg("longitude_deg")
place = clean_text(arg("place_name"), 250) if arg("place_name") else None
tz = arg("time_zone")
if doc.IsFamilyDocument:
    raise ValueError("a family document has no project location")
if lat is not None and not (-90 <= float(lat) <= 90):
    raise ValueError("latitude_deg is between -90 and 90")
if lon is not None and not (-180 <= float(lon) <= 180):
    raise ValueError("longitude_deg is between -180 and 180")
if tz is not None and not (-12 <= float(tz) <= 14):
    raise ValueError("time_zone is between -12 and 14 hours")
if all(v is None for v in (site_name, rename, angle, lat, lon, place, tz)):
    raise ValueError("nothing to change: pass site, rename_site, angle_to_true_north_deg or a site field")
target = None
if site_name:
    for loc in doc.ProjectLocations:
        if loc.Name == site_name:
            target = loc
if rename and any(loc.Name == rename for loc in doc.ProjectLocations):
    raise ValueError("a named location '%s' already exists" % rename)
before = doc.ActiveProjectLocation
before_angle = math.degrees(before.GetProjectPosition(XYZ.Zero).Angle)


def site_elevation_mm():
    """The site's height above sea level (SiteLocation.Elevation, read-only: Revit derives it from the place)."""
    try:
        return round(doc.SiteLocation.Elevation * MM, 1)
    except Exception:
        return None


before_elevation = site_elevation_mm()

with tx("set_project_location"):
    created = False
    if site_name and target is None:
        target = doc.ActiveProjectLocation.Duplicate(site_name)
        created = True
    if target is not None:
        doc.ActiveProjectLocation = target
    loc = doc.ActiveProjectLocation
    if rename:
        loc.Name = rename
    if angle is not None:
        pos = loc.GetProjectPosition(XYZ.Zero)
        loc.SetProjectPosition(XYZ.Zero, ProjectPosition(pos.EastWest, pos.NorthSouth, pos.Elevation, math.radians(float(angle))))
    site = doc.SiteLocation
    if lat is not None:
        site.Latitude = math.radians(float(lat))
    if lon is not None:
        site.Longitude = math.radians(float(lon))
    if place:
        site.PlaceName = place
    if tz is not None:
        site.TimeZone = float(tz)

loc = doc.ActiveProjectLocation
site = doc.SiteLocation
pos = loc.GetProjectPosition(XYZ.Zero)
result = {"site": loc.Name, "created": created, "previous_site": before.Name,
          "east_west_mm": round(pos.EastWest * MM, 1), "north_south_mm": round(pos.NorthSouth * MM, 1),
          "elevation_mm": round(pos.Elevation * MM, 1),
          "angle_to_true_north_deg": {"before": round(before_angle, 6),
                                      "after": round(math.degrees(loc.GetProjectPosition(XYZ.Zero).Angle), 6)},
          "place_name": site.PlaceName, "latitude_deg": round(math.degrees(site.Latitude), 6),
          "longitude_deg": round(math.degrees(site.Longitude), 6), "time_zone": site.TimeZone}
after_elevation = site_elevation_mm()
result["site_elevation_mm"] = {"before": before_elevation, "after": after_elevation}
if before_elevation is not None and after_elevation is not None and abs(after_elevation - before_elevation) > 0.5:
    result["warning"] = ("Revit recomputed the site's elevation above sea level from the new place (%s mm -> %s mm); "
                         "its API cannot set it back: the project base point and shared coordinates are not changed "
                         "(set_project_base_point), but anything reading the site elevation (sun, energy) follows the "
                         "new value" % (before_elevation, after_elevation))
