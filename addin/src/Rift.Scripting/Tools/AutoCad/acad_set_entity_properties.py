# rift-tool: write
# Changes the layer, colour, linetype or lineweight of objects given by handle (at least one of them). The layer must
# exist and be unlocked (acad_edit_layers creates one); objects on locked layers are refused. One undo entry when kept.
# inputs: handles, layer, color, linetype, lineweight
ids = handles_arg("handles")
layer = arg("layer")
color = color_from(arg("color")) if arg("color") is not None else None
linetype = arg("linetype")
ltype_id = None
if linetype:
    if str(linetype).lower() in ("bylayer", "byblock"):
        ltype_id = linetype_id("ByLayer" if str(linetype).lower() == "bylayer" else "ByBlock")
    else:
        ltype_id = linetype_id(linetype)
weight = lineweight_from(arg("lineweight")) if arg("lineweight") is not None else None
if not layer and color is None and ltype_id is None and weight is None:
    raise ValueError("give at least one of layer, color, linetype, lineweight")
if layer:
    rec = layer_rec(layer)
    if rec.IsLocked:
        raise ValueError("layer %s is locked: unlock it first (acad_edit_layers)" % rec.Name)
    layer = rec.Name
targets = [writable(oid) for oid in ids]

changed = []
for ent in targets:
    if layer:
        ent.Layer = layer
    if color is not None:
        ent.Color = color
    if ltype_id is not None:
        ent.LinetypeId = ltype_id
    if weight is not None:
        ent.LineWeight = weight
    changed.append(hexh(ent))
result = {"changed": capped(changed)}
