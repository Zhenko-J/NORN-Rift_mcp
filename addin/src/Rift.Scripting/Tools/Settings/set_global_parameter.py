# rift-tool: write
# Global parameters (M8, ADR-043): create one, set its value or formula, make it reporting, label dimensions with it,
# and associate element parameters with it (the element then follows the global value). Lengths in mm.
# get_project_standards kind global_parameters reads them. inputs: name, spec (when creating: a SpecTypeId member such
# as "Length", "Area", "Angle", "Number", "Int.Integer", "String.Text", "Boolean.YesNo"), value, formula, reporting,
# label_dimensions [dimension ids], associate [{element, parameter}], dissociate [{element, parameter}]
name = clean_text(arg("name", required=True), 250).strip()
if not GlobalParametersManager.AreGlobalParametersAllowed(doc):
    raise ValueError("this document cannot hold global parameters (a family document?)")
spec_ref = arg("spec")
value = arg("value")
formula = arg("formula")
reporting = arg("reporting")
dims = [element(d, "dimension") for d in (arg("label_dimensions") or [])]
if value is not None and formula:
    raise ValueError("pass value or formula, not both")
gid = GlobalParametersManager.FindByName(doc, name)
gp = doc.GetElement(gid) if gid is not None and iid(gid) > 0 else None
spec = None
if gp is None:
    if not spec_ref:
        raise ValueError("global parameter '%s' does not exist: pass spec to create it" % name)
    spec = SpecTypeId
    for part in str(spec_ref).split("."):
        spec = getattr(spec, part, None)
        if spec is None:
            raise ValueError("unknown spec '%s' (a SpecTypeId member: Length, Area, Number, Int.Integer, String.Text, Boolean.YesNo...)" % spec_ref)
    if not isinstance(spec, ForgeTypeId):
        raise ValueError("unknown spec '%s'" % spec_ref)
else:
    spec = gp.GetDefinition().GetDataType()
    if spec_ref:
        raise ValueError("global parameter '%s' exists: its spec cannot change" % name)


def links(key):
    out = []
    for item in arg(key) or []:
        if not isinstance(item, dict) or item.get("element") is None or not item.get("parameter"):
            raise ValueError("each %s item is {element, parameter}, not %r" % (key, item))
        out.append(find_param(element(item["element"]), item["parameter"]))
    return out


associate = links("associate")
dissociate = links("dissociate")
if gp is not None and value is None and not formula and reporting is None and not dims and not associate and not dissociate:
    raise ValueError("nothing to change: pass value, formula, reporting, label_dimensions, associate or dissociate")


def parameter_value(v):
    if spec == SpecTypeId.Length:
        return DoubleParameterValue(float(v) / MM)
    if spec == SpecTypeId.String.Text:
        return StringParameterValue(clean_text(v, 2000))
    if spec == SpecTypeId.Boolean.YesNo or spec == SpecTypeId.Int.Integer:
        return IntegerParameterValue(int(v))
    if isinstance(v, str):
        raise ValueError("value of '%s' is a number" % name)
    try:
        if UnitUtils.IsMeasurableSpec(spec):
            unit = doc.GetUnits().GetFormatOptions(spec).GetUnitTypeId()
            return DoubleParameterValue(UnitUtils.ConvertToInternalUnits(float(v), unit))
    except Exception:
        pass
    return DoubleParameterValue(float(v))


new_value = parameter_value(value) if value is not None else None
formula_text = clean_text(formula, 2000) if formula else None

with tx("set_global_parameter"):
    created = gp is None
    if created:
        gp = GlobalParameter.Create(doc, name, spec)
    if new_value is not None:
        gp.SetValue(new_value)
    if formula_text:
        if not gp.IsValidFormula(formula_text):
            raise ValueError("Revit refuses the formula %r for '%s'" % (formula_text, name))
        gp.SetFormula(formula_text)
    if reporting is not None:
        if not gp.CanChangeReporting():
            raise ValueError("'%s' cannot change between reporting and driving" % name)
        gp.IsReporting = bool(reporting)
    for d in dims:
        if not gp.CanLabelDimension(d.Id):
            raise ValueError("dimension %d cannot be labelled with '%s'" % (iid(d.Id), name))
        gp.LabelDimension(d.Id)
    for p in associate:
        if not p.CanBeAssociatedWithGlobalParameter(gp.Id):
            raise ValueError("parameter '%s' cannot follow '%s' (other type, or read-only)" % (p.Definition.Name, name))
        p.AssociateWithGlobalParameter(gp.Id)
    for p in dissociate:
        p.DissociateFromGlobalParameter()

result = {"id": iid(gp.Id), "name": name, "created": created, "spec": spec.TypeId, "formula": gp.GetFormula() or None,
          "reporting": bool(gp.IsReporting), "labelled_dimensions": sorted(iid(i) for i in gp.GetLabeledDimensions()),
          "associated": len(associate), "dissociated": len(dissociate)}
