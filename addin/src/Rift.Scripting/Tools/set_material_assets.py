# rift-tool: write
# Give a material its thermal and/or structural asset: a new asset (from scratch, or a copy of from_asset or of the
# material's current one, so that no other material sharing it changes), values given in SI and converted to Revit's
# internal units, only the keys given change; before/after in SI (rvt-mcp's set_material_thermal_asset +
# set_material_structural_asset). inputs: material, thermal {from_asset, name, conductivity_w_mk, density_kg_m3,
# specific_heat_j_kgk, emissivity, permeability, porosity, reflectivity, resistivity}, structural {from_asset, name,
# class, young_modulus_mpa, poisson, shear_modulus_mpa, density_kg_m3, thermal_expansion_per_c, yield_mpa, tensile_mpa}
THERMAL = {"conductivity_w_mk": ("ThermalConductivity", "WattsPerMeterKelvin", None),
           "density_kg_m3": ("Density", "KilogramsPerCubicMeter", None),
           "specific_heat_j_kgk": ("SpecificHeat", "JoulesPerKilogramDegreeCelsius", None),
           "emissivity": ("Emissivity", None, None), "permeability": ("Permeability", "NanogramsPerPascalSecondSquareMeter", None),
           "porosity": ("Porosity", None, None), "reflectivity": ("Reflectivity", None, None),
           "resistivity": ("ElectricalResistivity", "OhmMeters", None)}
STRUCTURAL = {"young_modulus_mpa": ("YoungModulus", "Megapascals", "SetYoungModulus"),
              "poisson": ("PoissonRatio", None, "SetPoissonRatio"),
              "shear_modulus_mpa": ("ShearModulus", "Megapascals", "SetShearModulus"),
              "density_kg_m3": ("Density", "KilogramsPerCubicMeter", None),
              "thermal_expansion_per_c": ("ThermalExpansionCoefficient", "InverseDegreesCelsius", "SetThermalExpansionCoefficient"),
              "yield_mpa": ("MinimumYieldStress", "Megapascals", None),
              "tensile_mpa": ("MinimumTensileStrength", "Megapascals", None)}
CLASSES = {"generic": StructuralAssetClass.Generic, "concrete": StructuralAssetClass.Concrete,
           "wood": StructuralAssetClass.Wood, "metal": StructuralAssetClass.Metal,
           "plastic": StructuralAssetClass.Plastic, "gas": StructuralAssetClass.Gas,
           "liquid": StructuralAssetClass.Liquid}

m = find_one(collect(Material), arg("material", required=True), "material")
psets = list(collect(PropertySetElement))
taken = set(name_of(p) for p in psets)


def unit(name):
    if name is None:
        return None
    u = getattr(UnitTypeId, name, None)
    if u is None:
        raise ValueError("unit %s is not in this Revit's API" % name)
    return u


def read_asset(asset, table):
    if asset is None:
        return None
    out = {}
    for key, (prop, uname, _) in sorted(table.items()):
        try:
            v = getattr(asset, prop)
            if isinstance(v, XYZ):
                v = v.X
            u = unit(uname)
            out[key] = round(UnitUtils.ConvertFromInternalUnits(v, u), 6) if u is not None else round(v, 6)
        except Exception:
            out[key] = None
    if table is STRUCTURAL:
        try:
            out["class"] = str(asset.StructuralAssetClass)
        except Exception:
            pass
    out["name"] = asset.Name
    return out


def asset_of(pse, aspect):
    if pse is None:
        return None
    try:
        return pse.GetThermalAsset() if aspect == "thermal" else pse.GetStructuralAsset()
    except Exception:
        return None


def plan(aspect, table, spec, current_id):
    """Everything the aspect needs, resolved before the transaction."""
    if not isinstance(spec, dict) or not spec:
        raise ValueError("%s is a dictionary of values (see the tool's description)" % aspect)
    extra = ("from_asset", "name", "class") if aspect == "structural" else ("from_asset", "name")
    bad = [k for k in spec if k not in table and k not in extra]
    if bad:
        raise ValueError("%s: unknown keys %s (%s)" % (aspect, ", ".join(sorted(bad)), ", ".join(sorted(list(table) + list(extra)))))
    current = doc.GetElement(current_id) if current_id is not None and iid(current_id) > 0 else None
    source = None
    if spec.get("from_asset"):
        source = find_one([p for p in psets if asset_of(p, aspect) is not None], spec["from_asset"], "%s asset" % aspect)
    elif asset_of(current, aspect) is not None:
        source = current
    if spec.get("name"):
        new_name = clean_text(spec["name"], 200)
        if new_name in taken:
            raise ValueError("an asset named '%s' already exists: choose another name" % new_name)
    else:
        stem = "%s %s" % (m.Name, aspect)
        new_name, k = stem, 2
        while new_name in taken:
            new_name, k = "%s %d" % (stem, k), k + 1
    taken.add(new_name)
    values = []
    for key in sorted(spec):
        if key in extra:
            continue
        try:
            v = float(spec[key])
        except Exception:
            raise ValueError("%s.%s must be a number" % (aspect, key))
        if v < 0 and key not in ("thermal_expansion_per_c",):
            raise ValueError("%s.%s must not be negative" % (aspect, key))
        prop, uname, setter = table[key]
        u = unit(uname)
        values.append((key, prop, setter, UnitUtils.ConvertToInternalUnits(v, u) if u is not None else v))
    cls = None
    if aspect == "structural" and spec.get("class"):
        cls = CLASSES.get(str(spec["class"]).lower())
        if cls is None:
            raise ValueError("structural.class '%s' unknown (%s)" % (spec["class"], ", ".join(sorted(CLASSES))))
    return {"aspect": aspect, "table": table, "source": source, "name": new_name, "values": values, "class": cls,
            "before": read_asset(asset_of(current, aspect), table)}


jobs = []
if arg("thermal") is not None:
    jobs.append(plan("thermal", THERMAL, arg("thermal"), m.ThermalAssetId))
if arg("structural") is not None:
    jobs.append(plan("structural", STRUCTURAL, arg("structural"), m.StructuralAssetId))
if not jobs:
    raise ValueError("pass thermal and/or structural")


def apply_values(asset, job):
    for key, prop, setter, v in job["values"]:
        if setter is not None:
            getattr(asset, setter)(v)
        else:
            setattr(asset, prop, v)


created = {}
with tx("set_material_assets"):
    for job in jobs:
        aspect = job["aspect"]
        try:
            if job["source"] is not None:
                # to check in Revit: PropertySetElement.Duplicate(doc, name) then SetThermalAsset/SetStructuralAsset on the copy
                dup = job["source"].Duplicate(doc, job["name"])
                pse = doc.GetElement(dup) if isinstance(dup, ElementId) else dup
                asset = asset_of(pse, aspect)
                if job["class"] is not None and asset.StructuralAssetClass != job["class"]:
                    asset.StructuralAssetClass = job["class"]
                apply_values(asset, job)
                if aspect == "thermal":
                    pse.SetThermalAsset(asset)
                else:
                    pse.SetStructuralAsset(asset)
            else:
                if aspect == "thermal":
                    asset = ThermalAsset(job["name"], ThermalMaterialType.Solid)
                else:
                    asset = StructuralAsset(job["name"], job["class"] if job["class"] is not None else StructuralAssetClass.Generic)
                    asset.Behavior = StructuralBehavior.Isotropic
                apply_values(asset, job)
                pse = PropertySetElement.Create(doc, asset)
            m.SetMaterialAspectByPropertySet(MaterialAspect.Thermal if aspect == "thermal" else MaterialAspect.Structural, pse.Id)
        except Exception as e:
            if isinstance(e, ValueError):
                raise e
            raise ValueError("material '%s': Revit refused the %s asset (%s)" % (m.Name, aspect, e))
        created[aspect] = pse

out = {}
for job in jobs:
    aspect = job["aspect"]
    pse = created[aspect]
    out[aspect] = {"asset_id": iid(pse.Id), "asset": name_of(pse),
                   "copied_from": name_of(job["source"]) if job["source"] is not None else None,
                   "before": job["before"], "after": read_asset(asset_of(pse, aspect), job["table"])}
result = {"id": iid(m.Id), "name": m.Name, "assets": out, "created": listed([iid(p.Id) for p in created.values()]),
          "units": {"conductivity": "W/(m.K)", "density": "kg/m3", "specific_heat": "J/(kg.K)", "stress": "MPa",
                    "thermal_expansion": "1/C", "permeability": "ng/(Pa.s.m2)", "resistivity": "ohm.m"}}
