# rift-tool: write deletes
# Convert duct or pipe placeholders into real ducts or pipes with fittings from the routing preferences of their type
# (MechanicalUtils.ConvertDuctPlaceholders, PlumbingUtils.ConvertPipePlaceholders; M8). The placeholders are deleted and
# replaced: the new ids are listed. inputs: element_ids, limit_listed
from Autodesk.Revit.DB.Mechanical import Duct, MechanicalUtils
from Autodesk.Revit.DB.Plumbing import Pipe, PlumbingUtils

ducts, pipes = [], []
for ref in arg("element_ids", required=True):
    el = element(ref, "placeholder")
    if isinstance(el, Duct) and el.IsPlaceholder:
        target = ducts
    elif isinstance(el, Pipe) and el.IsPlaceholder:
        target = pipes
    else:
        raise ValueError("element %d (%s) is not a duct or pipe placeholder" % (iid(el.Id), cat_name(el)))
    if iid(el.Id) not in [iid(e.Id) for e in target]:
        target.append(el)
if ducts and pipes:
    raise ValueError("duct and pipe placeholders together: convert one domain per call")
items = ducts or pipes
if len(items) > 2000:
    raise ValueError("%d placeholders: 2000 at most per call" % len(items))
ids = List[ElementId]()
for e in items:
    ids.Add(e.Id)
replaced = [iid(e.Id) for e in items]
with tx("convert_mep_placeholders"):
    try:
        if ducts:
            made = MechanicalUtils.ConvertDuctPlaceholders(doc, ids)
        else:
            made = PlumbingUtils.ConvertPipePlaceholders(doc, ids)
    except Exception as e:
        raise ValueError("Revit could not convert the placeholders: %s (check the routing preferences of their type)"
                         % getattr(e, "Message", e))
    doc.Regenerate()
    created = sorted(iid(i) for i in (made or []))
    left = [i for i in replaced if doc.GetElement(to_id(i)) is not None]
result = {"domain": "duct" if ducts else "pipe", "deleted": listed(replaced), "created": listed(created),
          "placeholders_left": left}
