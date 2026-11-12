# rift-tool: write deletes
# Add, change (type, thickness) or remove the insulation of ducts, pipes and their fittings, or the lining of ducts
# (DuctInsulation, PipeInsulation, DuctLining; M8). Removing deletes the insulation or lining elements, never their host.
# inputs: element_ids, operation (add | set | remove), kind=insulation | lining, type, thickness_mm, limit_listed
from Autodesk.Revit.DB.Mechanical import DuctInsulation, DuctInsulationType, DuctLining, DuctLiningType
from Autodesk.Revit.DB.Plumbing import PipeInsulation, PipeInsulationType

DUCT_CATS = ("OST_DuctCurves", "OST_DuctFitting", "OST_DuctAccessory", "OST_FlexDuctCurves")
PIPE_CATS = ("OST_PipeCurves", "OST_PipeFitting", "OST_PipeAccessory", "OST_FlexPipeCurves")


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def domain_of(el):
    c = safe(lambda: el.Category)
    if c is None:
        return None
    cid = iid(c.Id)
    for names, dom in ((DUCT_CATS, "duct"), (PIPE_CATS, "pipe")):
        for n in names:
            if cid == iid(ElementId(getattr(BuiltInCategory, n))):
                return dom
    return None


def coverings(el, lining):
    ids = InsulationLiningBase.GetLiningIds(doc, el.Id) if lining else InsulationLiningBase.GetInsulationIds(doc, el.Id)
    return [doc.GetElement(i) for i in ids]


def describe(c):
    t = safe(lambda: doc.GetElement(c.GetTypeId()))
    return {"id": iid(c.Id), "type": name_of(t) if t is not None else None,
            "thickness_mm": safe(lambda: round(c.Thickness * MM, 1)), "host": safe(lambda: iid(c.HostElementId))}


operation = arg("operation", required=True)
if operation not in ("add", "set", "remove"):
    raise ValueError("operation must be add, set or remove")
lining = str(arg("kind", "insulation") or "insulation") == "lining"
if str(arg("kind", "insulation") or "insulation") not in ("insulation", "lining"):
    raise ValueError("kind must be insulation or lining")
thickness = arg("thickness_mm")
if thickness is not None:
    thickness = float(thickness)
    if thickness <= 0:
        raise ValueError("thickness_mm must be more than 0")
if operation == "add" and thickness is None:
    raise ValueError("add needs thickness_mm")
if operation == "set" and thickness is None and not arg("type"):
    raise ValueError("set needs thickness_mm or type")
hosts = []
for ref in arg("element_ids", required=True):
    el = element(ref, "duct or pipe")
    if all(iid(h.Id) != iid(el.Id) for h in hosts):
        hosts.append(el)
if len(hosts) > 2000:
    raise ValueError("%d elements: 2000 at most per call" % len(hosts))
domains = set()
for h in hosts:
    d = domain_of(h)
    if d is None:
        raise ValueError("element %d (%s) is not a duct, pipe, fitting or accessory" % (iid(h.Id), cat_name(h)))
    if lining and d != "duct":
        raise ValueError("element %d is a pipe element: lining is for ducts only" % iid(h.Id))
    domains.add(d)
type_by_domain = {}
if operation in ("add", "set") and (arg("type") or operation == "add"):
    for d in domains:
        cls = DuctLiningType if lining else (DuctInsulationType if d == "duct" else PipeInsulationType)
        if arg("type"):
            type_by_domain[d] = find_one(collect(cls), arg("type"), "%s %s type" % (d, "lining" if lining else "insulation"))
        else:
            items = sorted(collect(cls), key=lambda t: iid(t.Id))
            if not items:
                raise ValueError("the document has no %s %s type" % (d, "lining" if lining else "insulation"))
            type_by_domain[d] = items[0]
plan = []
skipped = []
for h in hosts:
    existing = coverings(h, lining)
    if operation == "add":
        if existing:
            skipped.append({"id": iid(h.Id), "reason": "already has %s %s: use set" % (
                "lining" if lining else "insulation", [iid(c.Id) for c in existing])})
        else:
            plan.append((h, None))
    elif not existing:
        skipped.append({"id": iid(h.Id), "reason": "has no %s" % ("lining" if lining else "insulation")})
    else:
        for c in existing:
            plan.append((h, c))
before = [describe(c) for h, c in plan if c is not None]
if thickness is not None and not InsulationLiningBase.IsValidThickness(thickness / MM):
    raise ValueError("Revit refuses a thickness of %.1f mm" % thickness)
touched = []
with tx("set_mep_insulation"):
    for h, c in plan:
        d = domain_of(h)
        try:
            if operation == "add":
                t = type_by_domain[d]
                if lining:
                    made = DuctLining.Create(doc, h.Id, t.Id, thickness / MM)
                elif d == "duct":
                    made = DuctInsulation.Create(doc, h.Id, t.Id, thickness / MM)
                else:
                    made = PipeInsulation.Create(doc, h.Id, t.Id, thickness / MM)
                touched.append(iid(made.Id))
            elif operation == "set":
                if thickness is not None:
                    c.Thickness = thickness / MM
                if d in type_by_domain:
                    c.ChangeTypeId(type_by_domain[d].Id)
                touched.append(iid(c.Id))
            else:
                touched.append(iid(c.Id))
                doc.Delete(c.Id)
        except Exception as e:
            raise ValueError("Revit refused to %s the %s of element %d: %s" % (
                operation, "lining" if lining else "insulation", iid(h.Id), getattr(e, "Message", e)))
    doc.Regenerate()
    after = [describe(doc.GetElement(to_id(i))) for i in touched if doc.GetElement(to_id(i)) is not None]
result = {"operation": operation, "kind": "lining" if lining else "insulation",
          "created" if operation == "add" else ("changed" if operation == "set" else "deleted"): listed(touched),
          "before": before[:50], "after": after[:50], "skipped": skipped,
          "hosts": listed([iid(h.Id) for h in hosts])}
