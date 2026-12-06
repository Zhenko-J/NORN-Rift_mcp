# rift-tool: write
# Create a structural connection between framing, columns, plates or walls (StructuralConnectionHandler.Create with a
# connection type, or CreateGenericConnection; M8). inputs: element_ids, type
from Autodesk.Revit.DB.Structure import StructuralConnectionHandler, StructuralConnectionHandlerType

elements = []
for ref in arg("element_ids", required=True):
    el = element(ref, "element to connect")
    if all(iid(e.Id) != iid(el.Id) for e in elements):
        elements.append(el)
if len(elements) < 2:
    raise ValueError("a connection joins at least two elements")
if len(elements) > 50:
    raise ValueError("%d elements: a connection joins 50 at most" % len(elements))
ctype = find_one(collect(StructuralConnectionHandlerType), arg("type"), "structural connection type") if arg("type") else None
ids = id_list([iid(e.Id) for e in elements])
with tx("create_structural_connection"):
    try:
        if ctype is not None:
            handler = StructuralConnectionHandler.Create(doc, ids, ctype.Id)
        else:
            handler = StructuralConnectionHandler.CreateGenericConnection(doc, ids)
    except Exception as e:
        raise ValueError("Revit could not connect elements %s: %s (they must meet, and be framing, columns, plates or "
                         "walls)" % ([iid(e.Id) for e in elements], getattr(e, "Message", e)))
    if handler is None:
        raise ValueError("Revit created no connection")
    doc.Regenerate()
    connected = sorted(iid(i) for i in handler.GetConnectedElementIds())
    tname = name_of(doc.GetElement(handler.GetTypeId()))
result = {"id": iid(handler.Id), "type": tname, "generic": ctype is None, "connected": connected}
