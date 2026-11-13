# rift-tool: read
# Electrical settings (M8): voltage types, distribution systems, wire types, load classifications with their demand
# factor, and demand factor definitions with their rule and table. Values in volts and VA. inputs: none
from Autodesk.Revit.DB.Electrical import (ElectricalSetting, DistributionSysType, VoltageType, WireType,
                                          ElectricalLoadClassification, ElectricalDemandFactorDefinition)


def volts(v):
    # M8 acceptance: VoltageType values are already in volts ('120' read 11.1 V once converted from internal units)
    return safe(lambda: round(float(v), 1))


def va(v):
    """An apparent power (demand factor table bound, additional load) from internal units to VA."""
    return safe(lambda: round(UnitUtils.ConvertFromInternalUnits(v, UnitTypeId.VoltAmperes), 2))


def ref_name(eid):
    el = safe(lambda: doc.GetElement(eid))
    return name_of(el) if el is not None else None


voltages = [{"id": iid(v.Id), "name": name_of(v), "actual_v": volts(v.ActualValue), "min_v": volts(v.MinValue),
             "max_v": volts(v.MaxValue), "in_use": safe(lambda: bool(v.IsInUse))} for v in collect(VoltageType)]
systems = []
for d in collect(DistributionSysType):
    l2l = safe(lambda: d.VoltageLineToLine)
    l2g = safe(lambda: d.VoltageLineToGround)
    systems.append({"id": iid(d.Id), "name": name_of(d), "phase": safe(lambda: str(d.ElectricalPhase)),
                    "configuration": safe(lambda: str(d.ElectricalPhaseConfiguration)), "wires": safe(lambda: d.NumWires),
                    "line_to_line": name_of(l2l) if l2l is not None else None,
                    "line_to_ground": name_of(l2g) if l2g is not None else None})
wires = [{"id": iid(w.Id), "name": name_of(w), "material": ref_name(safe(lambda: w.WireMaterial)),
          "insulation": ref_name(safe(lambda: w.Insulation)), "max_size": safe(lambda: w.MaxSize),
          "neutral_required": safe(lambda: bool(w.NeutralRequired)), "conduit": safe(lambda: name_of(w.Conduit)),
          "in_use": safe(lambda: bool(w.IsInUse))} for w in collect(WireType)]
factors = {}
definitions = []
for f in collect(ElectricalDemandFactorDefinition):
    rule = safe(lambda: str(f.RuleType)) or ""
    # load tables have bounds in VA (internal units in the API); quantity tables count elements
    bound = va if "Load" in rule else (lambda x: x)
    values = [{"min": bound(safe(lambda: v.MinRange)), "max": bound(safe(lambda: v.MaxRange)), "factor": safe(lambda: v.Factor)}
              for v in (safe(lambda: list(f.GetValues()), []) or [])]
    factors[iid(f.Id)] = name_of(f)
    definitions.append({"id": iid(f.Id), "name": name_of(f), "rule": safe(lambda: str(f.RuleType)), "values": values,
                        "additional_load": va(safe(lambda: f.AdditionalLoad)) if safe(lambda: f.IncludeAdditionalLoad) else None})
classes = []
for c in collect(ElectricalLoadClassification):
    fid = safe(lambda: c.DemandFactorId)
    classes.append({"id": iid(c.Id), "name": name_of(c), "abbreviation": safe(lambda: c.Abbreviation),
                    "demand_factor": {"id": iid(fid), "name": factors.get(iid(fid))} if fid is not None and iid(fid) > 0 else None,
                    "space_load_class": safe(lambda: str(c.SpaceLoadClass)), "motor": safe(lambda: bool(c.Motor))})
settings = safe(lambda: ElectricalSetting.GetElectricalSettings(doc))
general = {}
if settings is not None:
    general = {"circuit_sequence": safe(lambda: str(settings.CircuitSequence)),
               "load_calculation": safe(lambda: str(settings.CircuitLoadCalculationMethod)),
               "circuit_rating_a": safe(lambda: round(UnitUtils.ConvertFromInternalUnits(settings.CircuitRating,
                                                                                         UnitTypeId.Amperes), 1))}
result = {"settings": general, "voltage_types": sorted(voltages, key=lambda r: r["id"]),
          "distribution_systems": sorted(systems, key=lambda r: r["id"]), "wire_types": sorted(wires, key=lambda r: r["id"]),
          "load_classifications": sorted(classes, key=lambda r: r["id"]),
          "demand_factors": sorted(definitions, key=lambda r: r["id"])}
