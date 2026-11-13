# rift-tool: read
# The objects the user has selected in the active drawing (the pickfirst set, chosen before calling), with handle,
# class, layer, space and layout; empty when nothing is selected. The selection is not changed.
# inputs: limit, offset
from Autodesk.AutoCAD.EditorInput import PromptStatus
picked = ed.SelectImplied()
rows = []
if picked.Status == PromptStatus.OK and picked.Value is not None:
    for oid in picked.Value.GetObjectIds():
        if oid.IsNull or oid.IsErased:
            continue
        obj = get(oid)
        if not isinstance(obj, Entity):
            continue
        row = {"handle": hexh(obj), "class": dxf(obj), "layer": obj.Layer}
        try:
            owner = get(obj.BlockId)
            row["space"] = "model" if owner.Name.upper() == BlockTableRecord.ModelSpace.upper() else "paper"
            row["layout"] = "Model" if row["space"] == "model" else layout_name(owner)
        except Exception:
            pass
        rows.append(row)
result = page(rows, key=lambda r: r["handle"], order="handle", name="selection")
