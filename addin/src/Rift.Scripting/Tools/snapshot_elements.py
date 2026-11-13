# rift-tool: read
# One page of the elements (or element types) of a scope, described for a model snapshot (M8 beyond, ADR-043): id,
# unique id, category, name, class, type, level, location and bounding box in mm, and parameters (all of them, or the
# names asked) with their raw value (lengths in mm), displayed value, storage, read-only flag and a stable reference
# (BIP name or GUID). Elements without a category are left out. Paged in id order. inputs: kind=instances|types,
# categories, view, level, element_ids, parameters (None: all; []: none), geometry=true, limit, offset
kind = arg("kind", "instances") or "instances"
if kind not in ("instances", "types"):
    raise ValueError("kind is 'instances' or 'types'")
cats = arg("categories") or []
view_ref = arg("view")
level_ref = arg("level")
wanted = arg("element_ids")
names = arg("parameters")
geometry = bool(arg("geometry", True))
types = kind == "types"

if view_ref not in (None, "") and not types:
    col = FilteredElementCollector(doc, view(view_ref).Id)
else:
    col = FilteredElementCollector(doc)
col = col.WhereElementIsElementType() if types else col.WhereElementIsNotElementType()
if cats:
    cat_ids = List[ElementId]()
    for c in cats:
        cat_ids.Add(category(c).Id)
    col = col.WherePasses(ElementMulticategoryFilter(cat_ids))
if level_ref not in (None, "") and not types:
    col = col.WherePasses(ElementLevelFilter(level(level_ref).Id))
keep = set(int(i) for i in wanted) if wanted else None
rows = []
for el in col:
    if el.Category is None:
        continue
    n = iid(el.Id)
    if keep is not None and n not in keep:
        continue
    rows.append({"id": n})


def short(p):
    """A parameter as {v, d, s, u, ro, ref}: raw value (mm for lengths, u: mm), display when it says more, storage,
    read-only flag, reference (BIP name or GUID)."""
    full = param_value(p)
    out = {"v": full.get("value"), "s": full.get("storage")}
    if isinstance(out["v"], float):
        out["v"] = round(out["v"], 6)
    shown = full.get("display")
    if shown not in (None, "") and shown != str(out["v"]):
        out["d"] = shown
    if full.get("unit"):
        out["u"] = full["unit"]
    if full.get("read_only"):
        out["ro"] = True
    if full.get("guid"):
        out["ref"] = "GUID:" + full["guid"]
    elif full.get("bip"):
        out["ref"] = full["bip"]
    return full["name"], out


def params_of(el):
    found = []
    if names is None:
        for p in el.Parameters:
            try:
                found.append(short(p))
            except Exception:
                pass
    else:
        for name in names:
            try:
                found.append(short(find_param(el, name)))
            except Exception:
                pass
    by_name = {}
    for key, value in found:
        by_name.setdefault(key, []).append(value)
    out = {}
    for key in sorted(by_name, key=str):
        same = sorted(by_name[key], key=lambda v: str(v.get("ref")))
        out[key] = same[0]
        for extra in same[1:]:
            out[key + " [" + str(extra.get("ref") or extra.get("s")) + "]"] = extra
    return out


def where(el, d):
    try:
        loc = el.Location
        if isinstance(loc, LocationPoint):
            d["point_mm"] = pt_mm(loc.Point)
            try:
                d["rotation_deg"] = round(math.degrees(loc.Rotation), 3)
            except Exception:
                pass
        elif isinstance(loc, LocationCurve) and loc.Curve is not None and loc.Curve.IsBound:
            d["curve_mm"] = [pt_mm(loc.Curve.GetEndPoint(0)), pt_mm(loc.Curve.GetEndPoint(1))]
    except Exception:
        pass
    try:
        bb = el.get_BoundingBox(None)
        if bb is not None:
            d["bbox_mm"] = [pt_mm(bb.Min), pt_mm(bb.Max)]
    except Exception:
        pass


def describe(n):
    el = doc.GetElement(to_id(n))
    d = {"id": n, "unique_id": el.UniqueId, "category": cat_name(el), "name": name_of(el), "class": el.GetType().Name}
    if types:
        try:
            d["family"] = el.FamilyName
        except Exception:
            pass
    else:
        try:
            tid = el.GetTypeId()
            if tid is not None and iid(tid) > 0:
                t = doc.GetElement(tid)
                d["type_id"] = iid(tid)
                d["type"] = name_of(t)
                try:
                    d["family"] = t.FamilyName
                except Exception:
                    pass
        except Exception:
            pass
        try:
            lid = el.LevelId
            if lid is not None and iid(lid) > 0:
                d["level"] = name_of(doc.GetElement(lid))
        except Exception:
            pass
        if geometry:
            where(el, d)
    d["parameters"] = params_of(el)
    return d


result = page(rows, name="elements")
result["elements"] = [describe(r["id"]) for r in result["elements"]]
result["kind"] = kind
result["document"] = {"title": doc.Title, "path": doc.PathName}
