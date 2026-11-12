# rift-tool: read
# The shape points of a floor, a roof or a toposolid (SlabShapeEditor, M8 modelling): one page of its vertices (position
# in mm, kind) and its creases (ends in mm, kind), the creases capped by limit. inputs: element, limit, offset
el = element(arg("element", required=True), "element")
if not isinstance(el, (Floor, RoofBase, Toposolid)):
    raise ValueError("element %d is a %s: shape points belong to a floor, a roof or a toposolid" % (iid(el.Id), cat_name(el)))
editor = el.GetSlabShapeEditor()
if editor is None:
    raise ValueError("element %d has no shape editor" % iid(el.Id))
cap = max(1, min(int(arg("limit", 500) or 500), 5000))
rows = []
i = 0
for v in editor.SlabShapeVertices:
    rows.append({"index": i, "position_mm": pt_mm(v.Position), "kind": str(v.VertexType).lower()})
    i += 1
creases = []
for c in editor.SlabShapeCreases:
    if len(creases) >= cap:
        break
    curve = c.Curve
    creases.append({"from_mm": pt_mm(curve.GetEndPoint(0)) if curve is not None else None,
                    "to_mm": pt_mm(curve.GetEndPoint(1)) if curve is not None else None,
                    "kind": str(c.CreaseType).lower()})
result = page(rows, key=lambda r: r["index"], order="index", name="vertices")
result.update({"element": iid(el.Id), "category": cat_name(el), "enabled": editor.IsEnabled,
               "creases": creases, "creases_total": editor.SlabShapeCreases.Size,
               "creases_truncated": editor.SlabShapeCreases.Size > len(creases)})
