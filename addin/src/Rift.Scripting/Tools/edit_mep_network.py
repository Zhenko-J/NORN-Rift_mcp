# rift-tool: write
# Network gestures Revit's API offers (M8): connect an air terminal on a duct (MechanicalUtils.ConnectAirTerminalOnDuct),
# break a duct or pipe at a point (BreakCurve), tap a branch onto a main (NewTakeoffFitting), cap the open ends of a
# segment (PlumbingUtils.PlaceCapOnOpenEnds), join placeholders at an elbow or a tee (ConnectDuct/PipePlaceholdersAt*).
# inputs: operation, element_ids, at_mm, connector {element_id, index?}, main, type
from Autodesk.Revit.DB.Mechanical import Duct, MechanicalUtils
from Autodesk.Revit.DB.Plumbing import Pipe, PlumbingUtils

OPERATIONS = ("connect_terminal", "break", "tap", "cap", "placeholder_elbow", "placeholder_tee")


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def connectors_of(el):
    cm = safe(lambda: el.ConnectorManager)
    if cm is None:
        mm = safe(lambda: el.MEPModel)
        cm = safe(lambda: mm.ConnectorManager) if mm is not None else None
    return [c for c in cm.Connectors] if cm is not None else []


def open_ends(el):
    return sum(1 for c in connectors_of(el) if safe(lambda: c.ConnectorType) == ConnectorType.End
               and not safe(lambda: c.IsConnected, True))


def ids_arg(n_min, n_max, what):
    refs = arg("element_ids", required=True)
    els = [element(r, what) for r in refs]
    if len(els) < n_min or len(els) > n_max:
        raise ValueError("%s takes %s element(s), %d given" % (operation, n_min if n_min == n_max else
                                                               "%d to %d" % (n_min, n_max), len(els)))
    return els


operation = arg("operation", required=True)
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s" % ", ".join(OPERATIONS))
els = []
point = None
branch = None
main = None
cap_type = None
if operation == "connect_terminal":
    els = ids_arg(2, 2, "element")
    if cat_name(els[0]) is None or iid(els[0].Category.Id) != iid(ElementId(BuiltInCategory.OST_DuctTerminal)):
        raise ValueError("element %d is not an air terminal" % iid(els[0].Id))
    if not isinstance(els[1], Duct):
        raise ValueError("element %d is not a duct" % iid(els[1].Id))
elif operation == "break":
    els = ids_arg(1, 1, "duct or pipe")
    if not isinstance(els[0], (Duct, Pipe)):
        raise ValueError("element %d is not a duct or pipe" % iid(els[0].Id))
    point = pt(arg("at_mm", required=True))
    c = els[0].Location.Curve
    proj = c.Project(point)
    if proj is None or proj.Distance * MM > 1.0:
        raise ValueError("at_mm is %.1f mm off the segment's axis" % ((proj.Distance * MM) if proj else -1))
    if min(point.DistanceTo(c.GetEndPoint(0)), point.DistanceTo(c.GetEndPoint(1))) * MM < 1.0:
        raise ValueError("at_mm is at an end of the segment: nothing to break")
    point = proj.XYZPoint
elif operation == "tap":
    spec = arg("connector", required=True)
    get = getattr(spec, "get", None)
    if get is None or get("element_id") is None:
        raise ValueError("connector must be {element_id, index?}")
    owner = element(get("element_id"), "branch")
    conns = connectors_of(owner)
    free = [(i, c) for i, c in enumerate(conns) if safe(lambda: c.ConnectorType) == ConnectorType.End
            and not safe(lambda: c.IsConnected, True)]
    idx = get("index")
    if idx is None:
        if not free:
            raise ValueError("element %d has no open end connector" % iid(owner.Id))
        idx = free[0][0]
    idx = int(idx)
    if idx < 0 or idx >= len(conns):
        raise ValueError("connector index %d is out of range for element %d" % (idx, iid(owner.Id)))
    branch = conns[idx]
    main = element(arg("main", required=True), "main")
    if not isinstance(main, (Duct, Pipe)):
        raise ValueError("main %d is not a duct or pipe" % iid(main.Id))
    els = [owner, main]
elif operation == "cap":
    els = ids_arg(1, 1, "duct or pipe")
    if open_ends(els[0]) == 0:
        raise ValueError("element %d has no open end to cap" % iid(els[0].Id))
    if arg("type"):
        cap_type = type_of(arg("type"), cls=FamilySymbol, what="cap type")
else:
    els = ids_arg(2, 2, "placeholder")
    for e in els:
        if not isinstance(e, (Duct, Pipe)) or not e.IsPlaceholder:
            raise ValueError("element %d is not a duct or pipe placeholder" % iid(e.Id))
    if isinstance(els[0], Duct) != isinstance(els[1], Duct):
        raise ValueError("duct and pipe placeholders cannot be joined together")
known = set(iid(e.Id) for e in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_DuctFitting)
            .WhereElementIsNotElementType()) | set(iid(e.Id) for e in FilteredElementCollector(doc)
                                                   .OfCategory(BuiltInCategory.OST_PipeFitting).WhereElementIsNotElementType())
modified = [iid(e.Id) for e in els]
new_ids = []
with tx("edit_mep_network"):
    ok = True
    try:
        if operation == "connect_terminal":
            ok = MechanicalUtils.ConnectAirTerminalOnDuct(doc, els[0].Id, els[1].Id)
        elif operation == "break":
            if isinstance(els[0], Duct):
                made = MechanicalUtils.BreakCurve(doc, els[0].Id, point)
            else:
                made = PlumbingUtils.BreakCurve(doc, els[0].Id, point)
            new_ids.append(iid(made))
        elif operation == "tap":
            fit = doc.Create.NewTakeoffFitting(branch, main)
            ok = fit is not None
            if fit is not None:
                new_ids.append(iid(fit.Id))
        elif operation == "cap":
            # to check in Revit: PlaceCapOnOpenEnds accepts a duct as well as a pipe
            PlumbingUtils.PlaceCapOnOpenEnds(doc, els[0].Id, cap_type.Id if cap_type is not None else ElementId.InvalidElementId)
        else:
            a, b = els[0], els[1]
            if isinstance(a, Duct):
                f = MechanicalUtils.ConnectDuctPlaceholdersAtElbow if operation == "placeholder_elbow" \
                    else MechanicalUtils.ConnectDuctPlaceholdersAtTee
            else:
                f = PlumbingUtils.ConnectPipePlaceholdersAtElbow if operation == "placeholder_elbow" \
                    else PlumbingUtils.ConnectPipePlaceholdersAtTee
            ok = f(doc, a.Id, b.Id)
    except Exception as e:
        raise ValueError("Revit refused %s: %s" % (operation, getattr(e, "Message", e)))
    if not ok:
        raise ValueError("Revit could not %s (geometry, sizes or routing preferences do not allow it)" % operation)
    doc.Regenerate()
    fittings = [iid(e.Id) for e in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_DuctFitting)
                .WhereElementIsNotElementType()] + [iid(e.Id) for e in FilteredElementCollector(doc)
                                                    .OfCategory(BuiltInCategory.OST_PipeFitting).WhereElementIsNotElementType()]
    added_fittings = sorted(i for i in fittings if i not in known)
    still = [i for i in modified if doc.GetElement(to_id(i)) is not None]
result = {"operation": operation, "modified": still, "created": sorted(set(new_ids)),
          "fittings_added": listed(added_fittings), "open_ends_after": [open_ends(doc.GetElement(to_id(i))) for i in still]}
