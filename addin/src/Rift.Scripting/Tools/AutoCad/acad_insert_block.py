# rift-tool: write
# Inserts a block defined in the drawing at a point (drawing units), with a scale and a rotation in degrees, in model
# space or in the paper space of a layout, and fills its attributes (tag -> value; tags not given keep the definition's
# default). An unknown tag is refused before anything is inserted. One undo entry when kept.
# inputs: block, point, scale, rotation, space, layout, layer, attributes
name = str(arg("block", required=True))
blocks = block_table()
if not blocks.Has(name):
    raise ValueError("no block named %r in the drawing (acad_list_blocks gives them)" % name)
definition = get(blocks[name])
if definition.IsLayout or definition.IsFromExternalReference:
    raise ValueError("%r is a layout or an external reference, not a block" % name)
at = pt(arg("point", required=True))
scale = num(arg("scale", 1.0), "scale", True)
rotation = radians(arg("rotation", 0), "rotation")
values = dict(arg("attributes") or {})
defs = []
for oid in definition:
    obj = get(oid)
    if isinstance(obj, AttributeDefinition) and not obj.Constant:
        defs.append(obj)
tags = set(d.Tag.upper() for d in defs)
unknown = [t for t in values if str(t).upper() not in tags]
if unknown:
    raise ValueError("block %s has no attribute %s (its tags: %s)" % (name, ", ".join(map(str, unknown)), ", ".join(sorted(tags)) or "none"))
upper = dict((str(k).upper(), v) for k, v in values.items())
layer = arg("layer")
target = space_record(arg("space", "model"), arg("layout"))

ref = BlockReference(at, definition.ObjectId)
ref.ScaleFactors = Scale3d(scale, scale, scale)
ref.Rotation = rotation
handle = append(target, ref, layer)
filled = {}
for d in defs:
    att = AttributeReference()
    att.SetAttributeFromBlock(d, ref.BlockTransform)
    if d.Tag.upper() in upper:
        att.TextString = clean_text(upper[d.Tag.upper()], 2000)
    ref.AttributeCollection.AppendAttribute(att)
    tx().AddNewlyCreatedDBObject(att, True)
    filled[att.Tag] = att.TextString
result = {"handle": handle, "block": name, "point": xyz(at), "attributes": filled}
