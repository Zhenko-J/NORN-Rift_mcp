# rift-tool: write
# Text, dimension and arrowhead types beyond duplication (M8, ADR-043): font, size, width factor, bold/italic/underline,
# colour, line weight, background, leader arrowhead or tick mark, prefix/suffix and the units format of a dimension
# type, the style, size and fill of an arrowhead. new_name duplicates the type first and changes the copy. Any other
# parameter of the type goes in parameters {name or BUILT_IN_NAME: value}.
# inputs: kind=text|dimension|arrowhead, type, new_name, font, size_mm, width_factor, bold, italic, underline, color,
# line_weight, background=opaque|transparent, arrowhead (text: leader arrowhead; dimension: tick mark; an arrowhead
# type name, or "None"), prefix, suffix, units {use_project, unit, accuracy, suppress_trailing_zeros}, arrow_size_mm,
# arrow_filled, parameters
KINDS = {"text": TextNoteType, "dimension": DimensionType}
kind = arg("kind", required=True)
if kind not in ("text", "dimension", "arrowhead"):
    raise ValueError("kind is text, dimension or arrowhead, not %r" % (kind,))
ref = arg("type", required=True)
if kind == "arrowhead":
    pool = [t for t in FilteredElementCollector(doc).WhereElementIsElementType() if t.get_Parameter(BuiltInParameter.ARROW_TYPE) is not None]
    t = find_one(pool, ref, "arrowhead type")
else:
    t = find_one(collect(KINDS[kind]), ref, "%s type" % kind)
new_name = clean_text(arg("new_name"), 250).strip() if arg("new_name") else None
if new_name and any(name_of(x) == new_name for x in FilteredElementCollector(doc).OfClass(t.GetType())):
    raise ValueError("a type named '%s' already exists" % new_name)


def arrowhead_id(value):
    if value is None or str(value).lower() == "none":
        return ElementId.InvalidElementId
    heads = [x for x in FilteredElementCollector(doc).WhereElementIsElementType() if x.get_Parameter(BuiltInParameter.ARROW_TYPE) is not None]
    return find_one(heads, value, "arrowhead type").Id


sets = []  # (BuiltInParameter name, value) applied with set_param
for key, bip in (("font", "TEXT_FONT"), ("width_factor", "TEXT_WIDTH_SCALE"), ("line_weight", "LINE_PEN")):
    if arg(key) is not None:
        sets.append((bip, clean_text(arg(key), 100) if key == "font" else arg(key)))
if arg("size_mm") is not None:
    if float(arg("size_mm")) <= 0:
        raise ValueError("size_mm must be positive")
    sets.append(("TEXT_SIZE", float(arg("size_mm"))))
for key, bip in (("bold", "TEXT_STYLE_BOLD"), ("italic", "TEXT_STYLE_ITALIC"), ("underline", "TEXT_STYLE_UNDERLINE")):
    if arg(key) is not None:
        sets.append((bip, 1 if arg(key) else 0))
if arg("color") is not None:
    c = color(arg("color"))
    sets.append(("LINE_COLOR", int(c.Red) + int(c.Green) * 256 + int(c.Blue) * 65536))
if arg("background") is not None:
    if arg("background") not in ("opaque", "transparent"):
        raise ValueError("background is opaque or transparent")
    sets.append(("DIM_TEXT_BACKGROUND" if kind == "dimension" else "TEXT_BACKGROUND", 0 if arg("background") == "opaque" else 1))
if arg("arrowhead") is not None:
    if kind == "arrowhead":
        raise ValueError("arrowhead applies to text and dimension types")
    sets.append(("DIM_LEADER_ARROWHEAD" if kind == "dimension" else "LEADER_ARROWHEAD", iid(arrowhead_id(arg("arrowhead")))))
if arg("arrow_size_mm") is not None:
    sets.append(("ARROW_SIZE", float(arg("arrow_size_mm"))))
if arg("arrow_filled") is not None:
    sets.append(("ARROW_FILLED", 1 if arg("arrow_filled") else 0))
prefix, suffix, units = arg("prefix"), arg("suffix"), arg("units")
if (prefix is not None or suffix is not None or units is not None) and kind != "dimension":
    raise ValueError("prefix, suffix and units apply to dimension types")
fo = None
if units is not None:
    if not isinstance(units, dict):
        raise ValueError("units is {use_project, unit, accuracy, suppress_trailing_zeros}")
    fo = FormatOptions(t.GetUnitsFormatOptions())
    if units.get("use_project"):
        fo.UseDefault = True
    else:
        if units.get("unit"):
            want = str(units["unit"])
            found = [u for u in UnitUtils.GetValidUnits(t.GetSpecTypeId())
                     if u.TypeId == want or LabelUtils.GetLabelForUnit(u).lower() == want.lower()
                     or (hasattr(UnitTypeId, want) and getattr(UnitTypeId, want) == u)]
            if not found:
                raise ValueError("unit '%s' is not valid for this dimension type" % want)
            fo.UseDefault = False
            fo.SetUnitTypeId(found[0])
        if units.get("accuracy") is not None:
            fo.UseDefault = False
            if not fo.IsValidAccuracy(float(units["accuracy"])):
                raise ValueError("accuracy %r is not valid for this unit" % units["accuracy"])
            fo.Accuracy = float(units["accuracy"])
        if units.get("suppress_trailing_zeros") is not None:
            fo.UseDefault = False
            fo.SuppressTrailingZeros = bool(units["suppress_trailing_zeros"])
extra = arg("parameters") or {}
if not isinstance(extra, dict):
    raise ValueError("parameters is an object {name: value}")
extra = dict((k, clean_text(v, 2000) if isinstance(v, str) else v) for k, v in extra.items())
if not sets and prefix is None and suffix is None and fo is None and not extra and not new_name:
    raise ValueError("nothing to change: pass a property, units, parameters or new_name")

with tx("set_annotation_type"):
    target = t.Duplicate(new_name) if new_name else t
    changed = []
    for bip, value in sets:
        p = target.get_Parameter(getattr(BuiltInParameter, bip))
        if p is None:
            raise ValueError("this %s type has no %s parameter" % (kind, bip))
        set_param(p, value)
        changed.append(p.Definition.Name)
    if prefix is not None:
        target.Prefix = clean_text(prefix, 100)
        changed.append("Prefix")
    if suffix is not None:
        target.Suffix = clean_text(suffix, 100)
        changed.append("Suffix")
    if fo is not None:
        target.SetUnitsFormatOptions(fo)
        changed.append("Units Format")
    for pname, value in extra.items():
        p = find_param(target, pname)
        set_param(p, value)
        changed.append(p.Definition.Name)

result = {"id": iid(target.Id), "name": name_of(target), "kind": kind, "duplicated_from": name_of(t) if new_name else None,
          "changed": changed}
