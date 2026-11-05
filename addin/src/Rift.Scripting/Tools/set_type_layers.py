# rift-tool: write
# Set the layers of a wall, floor, roof or ceiling type (its compound structure): function, material, thickness in mm,
# core boundaries and wrapping. With new_name the type is duplicated first and the copy is changed.
# inputs: type (id or name), new_name, layers ([{function, material, thickness_mm, core=false, wraps=false}] from the
# exterior/top side to the interior/bottom side), wrapping ({inserts: none|exterior|interior|both, ends: none|exterior|interior})
FUNCTIONS = {
    "structure": MaterialFunctionAssignment.Structure, "substrate": MaterialFunctionAssignment.Substrate,
    "insulation": MaterialFunctionAssignment.Insulation, "finish1": MaterialFunctionAssignment.Finish1,
    "finish2": MaterialFunctionAssignment.Finish2, "membrane": MaterialFunctionAssignment.Membrane,
    "structural_deck": MaterialFunctionAssignment.StructuralDeck,
}
WRAP_INSERTS = {"none": getattr(OpeningWrappingCondition, "None"), "exterior": OpeningWrappingCondition.Exterior,
                "interior": OpeningWrappingCondition.Interior, "both": OpeningWrappingCondition.ExteriorAndInterior}
WRAP_ENDS = {"none": getattr(EndCapCondition, "None"), "exterior": EndCapCondition.Exterior, "interior": EndCapCondition.Interior}

ref = arg("type", required=True)
kinds = [t for t in FilteredElementCollector(doc).WhereElementIsElementType() if isinstance(t, (WallType, FloorType, RoofType, CeilingType))]
t = find_one(kinds, ref, "wall, floor, roof or ceiling type")
if isinstance(t, WallType) and t.Kind != WallKind.Basic:
    raise ValueError("'%s' is not a basic wall: curtain and stacked walls have no layers" % name_of(t))
layers = arg("layers", required=True)
if not isinstance(layers, list) or not layers:
    raise ValueError("layers must be a non-empty list")
materials = dict((m.Name.lower(), m) for m in collect(Material))


def layer_of(spec, i):
    func = FUNCTIONS.get(str(spec.get("function", "structure")).lower())
    if func is None:
        raise ValueError("layer %d: function '%s' unknown (%s)" % (i + 1, spec.get("function"), ", ".join(sorted(FUNCTIONS))))
    thickness = float(spec.get("thickness_mm", 0))
    if func == MaterialFunctionAssignment.Membrane and thickness != 0:
        raise ValueError("layer %d: a membrane has no thickness" % (i + 1))
    if func != MaterialFunctionAssignment.Membrane and thickness <= 0:
        raise ValueError("layer %d: thickness_mm must be positive" % (i + 1))
    mat_id = ElementId.InvalidElementId
    mref = spec.get("material")
    if mref:
        if is_id(mref):
            mat_id = to_id(mref)
        elif str(mref).lower() in materials:
            mat_id = materials[str(mref).lower()].Id
        else:
            raise ValueError("layer %d: no material '%s' (create_material first)" % (i + 1, mref))
    layer = CompoundStructureLayer(thickness / MM, func, mat_id)
    if spec.get("wraps"):
        layer.LayerCapFlag = True
    return layer


new_layers = List[CompoundStructureLayer]()
cores = [i for i, spec in enumerate(layers) if spec.get("core")]
if not cores:
    structure = [i for i, spec in enumerate(layers) if str(spec.get("function", "structure")).lower() == "structure"]
    if not structure:
        raise ValueError("mark at least one layer core=true (or give one the function 'structure')")
    cores = [structure[0]]
for i, spec in enumerate(layers):
    new_layers.Add(layer_of(spec, i))
exterior = min(cores)
interior = len(layers) - 1 - max(cores)

with tx("set_type_layers"):
    if arg("new_name"):
        t = t.Duplicate(arg("new_name"))
    cs = t.GetCompoundStructure()
    if cs is None:
        raise ValueError("'%s' has no compound structure" % name_of(t))
    cs.SetLayers(new_layers)
    cs.SetNumberOfShellLayers(ShellLayerType.Exterior, exterior)
    cs.SetNumberOfShellLayers(ShellLayerType.Interior, interior)
    wrapping = arg("wrapping") or {}
    if wrapping.get("inserts"):
        cs.OpeningWrapping = WRAP_INSERTS[str(wrapping["inserts"]).lower()]
    if wrapping.get("ends"):
        cs.EndCap = WRAP_ENDS[str(wrapping["ends"]).lower()]
    errors = {}
    from System.Collections.Generic import Dictionary
    err_map = Dictionary[int, CompoundStructureError]()
    two_layer = Dictionary[int, int]()
    if not cs.IsValid(doc, err_map, two_layer):
        raise ValueError("Revit refuses this structure: %s" % ", ".join("layer %d: %s" % (k + 1, v) for k, v in err_map.items()))
    t.SetCompoundStructure(cs)

cs = t.GetCompoundStructure()
read = []
for i, layer in enumerate(cs.GetLayers()):
    m = doc.GetElement(layer.MaterialId) if layer.MaterialId != ElementId.InvalidElementId else None
    read.append({"function": str(layer.Function), "material": m.Name if m is not None else None,
                 "thickness_mm": round(layer.Width * MM, 3), "core": cs.IsCoreLayer(i), "wraps": bool(layer.LayerCapFlag)})
result = {"type": name_of(t), "id": iid(t.Id), "layers": read, "thickness_mm": round(cs.GetWidth() * MM, 3)}
