# rift-tool: read
# Material quantities: area (m²) and volume (m³) per material from the elements' explicit materials, mass (kg) when
# the material's structural asset gives a density; painted areas apart (rvt-mcp's get_material_quantities and
# get_material_takeoff). inputs: materials, contains, categories, view, group_by=material_category, limit, offset
GROUPS = ("material", "category", "material_category", "element")
group_by = str(arg("group_by", "material_category") or "material_category")
if group_by not in GROUPS:
    raise ValueError("group_by '%s' unknown (%s)" % (group_by, ", ".join(GROUPS)))
all_materials = list(collect(Material))
wanted = None
if arg("materials"):
    wanted = set(iid(find_one(all_materials, r, "material").Id) for r in arg("materials"))
contains = str(arg("contains")).lower() if arg("contains") else None
v = view(arg("view")) if arg("view") else None
cats = [category(c) for c in (arg("categories") or [])]

SQM = 0.09290304
CUM = 0.028316846592
mat_by_id = dict((iid(m.Id), m) for m in all_materials)
density_cache = {}


def density(mid):
    """kg/m³ from the material's structural asset, or None."""
    if mid in density_cache:
        return density_cache[mid]
    d = None
    m = mat_by_id.get(mid)
    try:
        if m is not None and iid(m.StructuralAssetId) > 0:
            pse = doc.GetElement(m.StructuralAssetId)
            sa = pse.GetStructuralAsset()
            if sa is not None and sa.Density > 0:
                d = UnitUtils.ConvertFromInternalUnits(sa.Density, UnitTypeId.KilogramsPerCubicMeter)
    except Exception:
        d = None
    density_cache[mid] = d
    return d


def keep(mid):
    if wanted is not None and mid not in wanted:
        return False
    if contains is not None:
        m = mat_by_id.get(mid)
        return m is not None and contains in (m.Name or "").lower()
    return True


col = FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)
col = col.WhereElementIsNotElementType()
if cats:
    col = col.WherePasses(ElementMulticategoryFilter(id_list([c.Id for c in cats])))
elements = list(col.ToElements())

agg = {}
scanned = 0
without = 0
n = len(elements)
for k, el in enumerate(elements):
    if k % 500 == 0:
        report_progress(int(100 * k / max(1, n)), "reading materials %d/%d" % (k, n))
    c = el.Category
    if c is None or c.CategoryType != CategoryType.Model:
        continue
    scanned += 1
    try:
        mids = [iid(x) for x in el.GetMaterialIds(False)]
        painted = [iid(x) for x in el.GetMaterialIds(True)]
    except Exception:
        continue
    if not mids and not painted:
        without += 1
        continue
    for mid, is_paint in [(x, False) for x in mids] + [(x, True) for x in painted]:
        if not keep(mid):
            continue
        try:
            area = el.GetMaterialArea(to_id(mid), is_paint) * SQM
            vol = 0.0 if is_paint else el.GetMaterialVolume(to_id(mid)) * CUM
        except Exception:
            continue
        m = mat_by_id.get(mid)
        mname = m.Name if m is not None else None
        if group_by == "material":
            key = (mid,)
        elif group_by == "category":
            key = (iid(c.Id),)
        elif group_by == "material_category":
            key = (mid, iid(c.Id))
        else:
            key = (iid(el.Id), mid)
        row = agg.get(key)
        if row is None:
            row = {"area_m2": 0.0, "painted_area_m2": 0.0, "volume_m3": 0.0, "elements": set()}
            if group_by != "category":
                row["material_id"] = mid
                row["material"] = mname
            if group_by != "material":
                row["category"] = c.Name
            if group_by == "element":
                row["element_id"] = iid(el.Id)
                row["element"] = name_of(el)
            agg[key] = row
        if is_paint:
            row["painted_area_m2"] += area
        else:
            row["area_m2"] += area
            row["volume_m3"] += vol
            dens = density(mid)
            if dens is not None:
                row["mass_kg"] = row.get("mass_kg", 0.0) + vol * dens
        row["elements"].add(iid(el.Id))

rows = []
for key, row in agg.items():
    r = dict(row)
    r["elements"] = len(row["elements"])
    r["area_m2"] = round(row["area_m2"], 3)
    r["painted_area_m2"] = round(row["painted_area_m2"], 3)
    r["volume_m3"] = round(row["volume_m3"], 4)
    if "mass_kg" in r:
        r["mass_kg"] = round(r["mass_kg"], 1)
    rows.append(r)

if group_by == "material":
    order, sort_key = "material", lambda d: (str(d["material"] or "").lower(), d["material_id"])
elif group_by == "category":
    order, sort_key = "category", lambda d: str(d["category"]).lower()
elif group_by == "material_category":
    order, sort_key = "material,category", lambda d: (str(d["material"] or "").lower(), str(d["category"]).lower(), d["material_id"])
else:
    order, sort_key = "element_id,material", lambda d: (d["element_id"], str(d["material"] or "").lower())
result = page(rows, key=sort_key, order=order, name="quantities")
result.update({"group_by": group_by, "view": v.Name if v is not None else None,
               "elements_scanned": scanned, "elements_without_explicit_material": without,
               "units": {"area": "m2", "volume": "m3", "mass": "kg"},
               "note": "explicit materials only: geometry left 'By Category' is not counted; mass needs a structural asset density"})
