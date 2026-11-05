# rift-tool: read
# Open MEP ends: end connectors (ConnectorType.End) connected to nothing, one row per connector (rvt-mcp's
# find_mep_disconnects). inputs: domain=all (electrical also covers cable trays and conduits), view, categories, limit, offset
DOMAINS = {"DomainHvac": "mechanical", "DomainPiping": "piping", "DomainElectrical": "electrical",
           "DomainCableTrayConduit": "cable_tray_conduit", "DomainUndefined": "undefined"}
WANTED = {"all": None, "mechanical": ("mechanical",), "piping": ("piping",),
          "electrical": ("electrical", "cable_tray_conduit")}
MEP_CATEGORIES = ["OST_DuctCurves", "OST_FlexDuctCurves", "OST_DuctFitting", "OST_DuctAccessory", "OST_DuctTerminal",
                  "OST_PipeCurves", "OST_FlexPipeCurves", "OST_PipeFitting", "OST_PipeAccessory", "OST_PlumbingFixtures",
                  "OST_Sprinklers", "OST_MechanicalEquipment", "OST_CableTray", "OST_CableTrayFitting", "OST_Conduit",
                  "OST_ConduitFitting", "OST_ElectricalEquipment", "OST_ElectricalFixtures", "OST_LightingFixtures",
                  "OST_LightingDevices"]


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def connectors_of(el):
    cm = safe(lambda: el.ConnectorManager)
    if cm is None:
        mm = safe(lambda: el.MEPModel)
        cm = safe(lambda: mm.ConnectorManager) if mm is not None else None
    if cm is None:
        return []
    return [c for c in cm.Connectors]


def domain_of(c):
    d = safe(lambda: str(c.Domain))
    return DOMAINS.get(d, d)


dom = arg("domain", "all") or "all"
if dom not in WANTED:
    raise ValueError("domain must be all, mechanical, piping or electrical, not '%s'" % dom)
wanted = WANTED[dom]
v = view(arg("view")) if arg("view") else None
if v is not None and v.IsTemplate:
    raise ValueError("view '%s' is a view template: pass a view that shows elements" % v.Name)
cat_refs = arg("categories") or []
cat_ids = List[ElementId]()
if cat_refs:
    for ref in cat_refs:
        cat_ids.Add(category(ref).Id)
else:
    for name in MEP_CATEGORIES:
        c = safe(lambda: Category.GetCategory(doc, getattr(BuiltInCategory, name)))
        if c is not None:
            cat_ids.Add(c.Id)
try:
    col = FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)
except Exception as e:
    raise ValueError("view '%s' cannot list elements (%s): pass a plan, section or 3D view" % (v.Name, e))
elements = list(col.WhereElementIsNotElementType().WherePasses(ElementMulticategoryFilter(cat_ids)))
rows = []
scanned = 0
for n, el in enumerate(elements):
    scanned += 1
    if n % 500 == 0 and len(elements) > 500:
        report_progress(int(100.0 * n / len(elements)), "open connectors: %d of %d elements" % (n, len(elements)))
    for i, c in enumerate(connectors_of(el)):
        if safe(lambda: c.ConnectorType) != ConnectorType.End or safe(lambda: c.IsConnected, True):
            continue
        d = domain_of(c)
        if wanted is not None and d not in wanted:
            continue
        row = {"element_id": iid(el.Id), "name": name_of(el), "category": cat_name(el), "index": i,
               "connector_id": safe(lambda: c.Id), "domain": d, "shape": safe(lambda: str(c.Shape)),
               "origin_mm": safe(lambda: pt_mm(c.Origin))}
        if row["shape"] == "Round":
            row["diameter_mm"] = safe(lambda: round(2 * c.Radius * MM, 1))
        elif row["shape"] in ("Rectangular", "Oval"):
            row["width_mm"] = safe(lambda: round(c.Width * MM, 1))
            row["height_mm"] = safe(lambda: round(c.Height * MM, 1))
        s = safe(lambda: c.MEPSystem)
        row["system"] = name_of(s) if s is not None else None
        rows.append(row)
# to check in Revit: electrical connectors of circuited fixtures may report IsConnected False (circuits are logical)
result = dict(page(rows, key=lambda r: (r["element_id"], r["index"]), order="element_id,index", name="disconnects"),
              domain=dom, view=v.Name if v is not None else None, elements_scanned=scanned)
