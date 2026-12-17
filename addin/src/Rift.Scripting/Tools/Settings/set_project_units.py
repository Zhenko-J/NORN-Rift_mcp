# rift-tool: write
# Project Units (M8, ADR-043): the format of each spec (unit, rounding, symbol, zeros, spaces, digit grouping) and the
# decimal symbol. A spec is named by its SpecTypeId member ("Length", "Area"), its label or its type id; a unit by its
# UnitTypeId member ("Millimeters"), label or type id; a symbol by its SymbolTypeId member ("Mm") or label.
# get_project_standards kind units reads them. inputs: units [{spec, unit, accuracy, symbol, suppress_trailing_zeros,
# suppress_leading_zeros, suppress_spaces, plus_prefix, digit_grouping}], decimal_symbol=dot|comma
items = arg("units") or []
decimal = arg("decimal_symbol")
if not items and decimal is None:
    raise ValueError("nothing to change: pass units or decimal_symbol")
if decimal is not None and decimal not in ("dot", "comma"):
    raise ValueError("decimal_symbol is dot or comma")
specs = list(Units.GetModifiableSpecs())


def forge(ref, cls, candidates, what):
    text = str(ref or "").strip()
    if not text:
        raise bad_argument("%s is required" % what)
    try:
        f = getattr(cls, text)
        if isinstance(f, ForgeTypeId):
            for c in candidates:
                if c == f:
                    return c
    except Exception:
        pass
    for c in candidates:
        label = None
        try:
            label = {"spec": LabelUtils.GetLabelForSpec, "unit": LabelUtils.GetLabelForUnit,
                     "symbol": LabelUtils.GetLabelForSymbol}[what](c)
        except Exception:
            pass
        if c.TypeId == text or (label or "").lower() == text.lower() or c.TypeId.split(":")[-1].split("-")[0] == text.lower():
            return c
    raise refusal("not_found", "%s '%s' not found here (get_project_standards kind units lists the specs)" % (what, text))


units = doc.GetUnits()
plans = []
for item in items:
    if not isinstance(item, dict):
        raise ValueError("each unit item is {spec, unit, accuracy, ...}, not %r" % (item,))
    spec = forge(item.get("spec"), SpecTypeId, specs, "spec")
    fo = FormatOptions(units.GetFormatOptions(spec))
    if item.get("unit"):
        unit = forge(item["unit"], UnitTypeId, list(UnitUtils.GetValidUnits(spec)), "unit")
        fo.UseDefault = False
        fo.SetUnitTypeId(unit)
    if item.get("accuracy") is not None:
        if not fo.IsValidAccuracy(float(item["accuracy"])):
            raise ValueError("accuracy %r is not valid for %s" % (item["accuracy"], spec.TypeId))
        fo.Accuracy = float(item["accuracy"])
    if item.get("symbol") is not None:
        if item["symbol"] == "":
            fo.SetSymbolTypeId(ForgeTypeId())
        else:
            fo.SetSymbolTypeId(forge(item["symbol"], SymbolTypeId, list(fo.GetValidSymbols()), "symbol"))
    for key, prop, check in (("suppress_trailing_zeros", "SuppressTrailingZeros", "CanSuppressTrailingZeros"),
                             ("suppress_leading_zeros", "SuppressLeadingZeros", "CanSuppressLeadingZeros"),
                             ("suppress_spaces", "SuppressSpaces", "CanSuppressSpaces"),
                             ("plus_prefix", "UsePlusPrefix", "CanUsePlusPrefix"), ("digit_grouping", "UseDigitGrouping", None)):
        if item.get(key) is not None:
            if check and not getattr(fo, check)():
                raise ValueError("%s does not apply to the unit of %s" % (key, spec.TypeId))
            setattr(fo, prop, bool(item[key]))
    plans.append((spec, fo))

with tx("set_project_units"):
    for spec, fo in plans:
        units.SetFormatOptions(spec, fo)
    if decimal is not None:
        units.DecimalSymbol = DecimalSymbol.Comma if decimal == "comma" else DecimalSymbol.Dot
    doc.SetUnits(units)

now = doc.GetUnits()
result = {"changed": [{"spec": s.TypeId, "unit": now.GetFormatOptions(s).GetUnitTypeId().TypeId,
                       "accuracy": now.GetFormatOptions(s).Accuracy} for s, _ in plans],
          "decimal_symbol": str(now.DecimalSymbol)}
