# rift-tool: write
# Change structural framing and columns (M8): start/end extensions and level offsets, justification and usage (set);
# end releases of the associated analytical member (release); coping by a cutter (cope, uncope); allow or disallow the
# join at an end (join_end); attach or detach a column top or base to a floor, roof or beam (attach, detach).
# inputs: element_ids, operation, start_extension_mm, end_extension_mm, start_offset_mm, end_offset_mm, z_justification,
# usage, release, end=both, allow_join=true, cutter, target, column_end=top
from Autodesk.Revit.DB.Structure import (StructuralInstanceUsage, StructuralFramingUtils, AnalyticalMember, ReleaseType,
                                         AnalyticalToPhysicalAssociationManager)

OPERATIONS = ("set", "release", "cope", "uncope", "join_end", "attach", "detach")
Z_VALUES = {"top": 0, "center": 1, "origin": 2, "bottom": 3}
USAGES = {"girder": "Girder", "joist": "Joist", "purlin": "Purlin", "horizontal_bracing": "HorizontalBracing",
          "other": "Other"}
RELEASES = {"fixed": "Fixed", "pinned": "Pinned", "bending_moment": "BendingMoment"}


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def is_cat(el, bic):
    return el.Category is not None and iid(el.Category.Id) == iid(ElementId(bic))


def bip_mm(el, name):
    p = el.get_Parameter(getattr(BuiltInParameter, name))
    return round(p.AsDouble() * MM, 1) if p is not None and p.HasValue else None


def state(el):
    d = {"id": iid(el.Id), "category": cat_name(el)}
    if is_cat(el, BuiltInCategory.OST_StructuralFraming):
        d.update({"start_extension_mm": bip_mm(el, "START_EXTENSION"), "end_extension_mm": bip_mm(el, "END_EXTENSION"),
                  "start_offset_mm": bip_mm(el, "STRUCTURAL_BEAM_END0_ELEVATION"),
                  "end_offset_mm": bip_mm(el, "STRUCTURAL_BEAM_END1_ELEVATION"),
                  "usage": safe(lambda: str(el.StructuralUsage)),
                  "coping": sorted(iid(i) for i in (safe(lambda: list(el.GetCopingIds()), []) or [])),
                  "join_allowed": [safe(lambda: bool(StructuralFramingUtils.IsJoinAllowedAtEnd(el, 0))),
                                   safe(lambda: bool(StructuralFramingUtils.IsJoinAllowedAtEnd(el, 1)))]})
    am = analytical(el)
    if am is not None:
        d["release"] = [safe(lambda: str(am.GetReleaseType(True))), safe(lambda: str(am.GetReleaseType(False)))]
    if is_cat(el, BuiltInCategory.OST_StructuralColumns):
        d["attached"] = {"base": safe(lambda: ColumnAttachment.GetColumnAttachment(el, 0) is not None),
                         "top": safe(lambda: ColumnAttachment.GetColumnAttachment(el, 1) is not None)}
    return d


mgr = AnalyticalToPhysicalAssociationManager.GetAnalyticalToPhysicalAssociationManager(doc)


def analytical(el):
    aid = safe(lambda: mgr.GetAssociatedElementId(el.Id))
    am = doc.GetElement(aid) if aid is not None and iid(aid) > 0 else None
    return am if isinstance(am, AnalyticalMember) else None


operation = arg("operation", required=True)
if operation not in OPERATIONS:
    raise ValueError("operation must be one of %s" % ", ".join(OPERATIONS))
elements = []
for ref in arg("element_ids", required=True):
    el = element(ref, "framing or column")
    if not isinstance(el, FamilyInstance) or not (is_cat(el, BuiltInCategory.OST_StructuralFraming)
                                                  or is_cat(el, BuiltInCategory.OST_StructuralColumns)):
        raise ValueError("element %d (%s) is not structural framing or a column" % (iid(el.Id), cat_name(el)))
    if all(iid(e.Id) != iid(el.Id) for e in elements):
        elements.append(el)
if len(elements) > 2000:
    raise ValueError("%d elements: 2000 at most per call" % len(elements))
framing_ops = ("set", "cope", "uncope", "join_end")
if operation in framing_ops:
    cols = [iid(e.Id) for e in elements if not is_cat(e, BuiltInCategory.OST_StructuralFraming)]
    if cols:
        raise ValueError("%s applies to structural framing; %s are columns" % (operation, cols))
if operation in ("attach", "detach"):
    beams = [iid(e.Id) for e in elements if not is_cat(e, BuiltInCategory.OST_StructuralColumns)]
    if beams:
        raise ValueError("%s applies to columns; %s are not columns" % (operation, beams))
ends = {"start": [0], "end": [1], "both": [0, 1]}.get(str(arg("end", "both") or "both"))
if ends is None:
    raise ValueError("end must be start, end or both")
sets = []
if operation == "set":
    for key, bip in (("start_extension_mm", "START_EXTENSION"), ("end_extension_mm", "END_EXTENSION"),
                     ("start_offset_mm", "STRUCTURAL_BEAM_END0_ELEVATION"), ("end_offset_mm", "STRUCTURAL_BEAM_END1_ELEVATION")):
        if arg(key) is not None:
            sets.append((bip, float(arg(key)) / MM))
    zj = arg("z_justification")
    if zj is not None:
        if zj not in Z_VALUES:
            raise ValueError("z_justification must be top, center, origin or bottom")
        sets.append(("Z_JUSTIFICATION", Z_VALUES[zj]))
    usage = arg("usage")
    if usage is not None and usage not in USAGES:
        raise ValueError("usage must be one of %s" % ", ".join(sorted(USAGES)))
    if not sets and usage is None:
        raise ValueError("set needs an extension, an offset, z_justification or usage")
release = None
if operation == "release":
    r = arg("release", required=True)
    if r not in RELEASES:
        raise ValueError("release must be fixed, pinned or bending_moment")
    release = getattr(ReleaseType, RELEASES[r])
    missing = [iid(e.Id) for e in elements if analytical(e) is None]
    if missing:
        raise ValueError("elements %s have no associated analytical member" % missing)
cutter = None
if operation in ("cope", "uncope"):
    cutter = element(arg("cutter", required=True), "cutter")
    if not isinstance(cutter, FamilyInstance):
        raise ValueError("cutter %d is not a framing or column instance" % iid(cutter.Id))
allow = bool(arg("allow_join", True))
target = None
column_end = 1 if str(arg("column_end", "top") or "top") == "top" else 0
if operation == "attach":
    target = element(arg("target", required=True), "target")
before = [state(e) for e in elements[:200]]
with tx("edit_structural_framing"):
    for el in elements:
        try:
            if operation == "set":
                for bip, value in sets:
                    p = el.get_Parameter(getattr(BuiltInParameter, bip))
                    if p is None or p.IsReadOnly or not p.Set(value):
                        raise ValueError("Revit refused %s on element %d" % (bip, iid(el.Id)))
                if usage is not None:
                    el.StructuralUsage = getattr(StructuralInstanceUsage, USAGES[usage])
            elif operation == "release":
                am = analytical(el)
                for e in ends:
                    am.SetReleaseType(e == 0, release)
            elif operation == "cope":
                if not el.AddCoping(cutter):
                    raise ValueError("Revit refused to cope element %d with %d" % (iid(el.Id), iid(cutter.Id)))
            elif operation == "uncope":
                if not el.RemoveCoping(cutter):
                    raise ValueError("element %d is not coped by %d" % (iid(el.Id), iid(cutter.Id)))
            elif operation == "join_end":
                for e in ends:
                    if allow:
                        StructuralFramingUtils.AllowJoinAtEnd(el, e)
                    else:
                        StructuralFramingUtils.DisallowJoinAtEnd(el, e)
            elif operation == "attach":
                ColumnAttachment.AddColumnAttachment(doc, el, target, column_end, getattr(ColumnAttachmentCutStyle, "None"),
                                                     ColumnAttachmentJustification.Minimum, 0.0)
            else:
                ColumnAttachment.RemoveColumnAttachment(el, column_end)
        except ValueError as e:
            raise ValueError(str(e))
        except Exception as e:
            raise ValueError("Revit refused %s on element %d: %s" % (operation, iid(el.Id), getattr(e, "Message", e)))
    doc.Regenerate()
    after = [state(e) for e in elements[:200]]
result = {"operation": operation, "changed": listed([iid(e.Id) for e in elements]), "before": before, "after": after}
