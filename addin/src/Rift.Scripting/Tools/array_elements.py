# rift-tool: write
# Array elements, linear or radial, as an array group Revit keeps associated (LinearArray/RadialArray.Create) or as
# independent copies (ArrayElementsWithoutAssociation) (M8, ADR-043). Linear: by_mm is the step to the second member, or
# the vector to the last one with anchor last. Radial: the total angle about a vertical axis through center_mm.
# inputs: element_ids, kind (linear, radial), count, by_mm, anchor=second, angle_deg, center_mm, associate=false, view
MAX_MEMBERS = 200
MAX_CREATED = 2000


def elements_of(values):
    if not values:
        raise ValueError("element_ids is required")
    out, seen = [], set()
    for v in values:
        el = element(v)
        if iid(el.Id) not in seen:
            seen.add(iid(el.Id))
            out.append(el)
    return out


els = elements_of(arg("element_ids", required=True))
kind = str(arg("kind", required=True))
if kind not in ("linear", "radial"):
    raise ValueError("kind must be linear or radial, not '%s'" % kind)
count = int(arg("count", required=True))
if count < 2 or count > MAX_MEMBERS:
    raise ValueError("count is the number of members, original included: 2 to %d" % MAX_MEMBERS)
if (count - 1) * len(els) > MAX_CREATED:
    raise ValueError("%d copies in one call, more than %d: array fewer elements or fewer members"
                     % ((count - 1) * len(els), MAX_CREATED))
associate = bool(arg("associate", False))
anchor_name = str(arg("anchor", "second") or "second")
if anchor_name not in ("second", "last"):
    raise ValueError("anchor must be second or last, not '%s'" % anchor_name)
anchor = ArrayAnchorMember.Second if anchor_name == "second" else ArrayAnchorMember.Last
view_specific = [e for e in els if e.ViewSpecific]
if view_specific:
    owners = set(iid(e.OwnerViewId) for e in view_specific)
    if len(owners) > 1 or len(view_specific) != len(els):
        raise ValueError("view-specific and model elements, or elements of several views, cannot be arrayed together")
    v = doc.GetElement(view_specific[0].OwnerViewId)
    if arg("view") is not None and iid(view(arg("view")).Id) != iid(v.Id):
        raise ValueError("these elements belong to view '%s'" % v.Name)
else:
    v = require_document_view(arg("view"))
valid = LinearArray.IsValidNumberOfMembers(count, doc) if kind == "linear" else RadialArray.IsValidNumberOfMembers(count, doc)
if not valid:
    raise ValueError("Revit refuses %d members for an array" % count)
if associate:
    refused = [iid(e.Id) for e in els if not LinearArray.IsElementArrayable(doc, e.Id)]
    if refused:
        raise ValueError("elements %s cannot be in an associated array: pass associate false" % refused[:20])
pinned = [iid(e.Id) for e in els if e.Pinned]
if pinned:
    raise ValueError("elements %s are pinned" % pinned[:20])
ids = id_list([iid(e.Id) for e in els])

vec = axis = None
angle = None
if kind == "linear":
    by = arg("by_mm")
    if not by:
        raise ValueError("linear needs by_mm [dx, dy, dz]: the step to the second member (anchor last: to the last one)")
    vec = pt(by)
    if vec.GetLength() * MM < 1.0:
        raise ValueError("by_mm is shorter than 1 mm")
else:
    if arg("angle_deg") is None:
        raise ValueError("radial needs angle_deg (to the second member, or to the last one with anchor last)")
    angle = math.radians(float(arg("angle_deg")))
    if not RadialArray.IsRotationAngleValid(angle):
        raise ValueError("Revit refuses the angle %s degrees" % arg("angle_deg"))
    if not arg("center_mm"):
        raise ValueError("radial needs center_mm, a point of the vertical axis")
    axis = Line.CreateBound(pt(arg("center_mm")), pt(arg("center_mm")).Add(XYZ.BasisZ))

group = None
created = []
with tx("array_elements"):
    try:
        if kind == "linear":
            if associate:
                group = LinearArray.Create(doc, v, ids, count, vec, anchor)
            else:
                created = list(LinearArray.ArrayElementsWithoutAssociation(doc, v, ids, count, vec, anchor))
        else:
            if associate:
                group = RadialArray.Create(doc, v, ids, count, axis, angle, anchor)
            else:
                created = list(RadialArray.ArrayElementsWithoutAssociation(doc, v, ids, count, axis, angle, anchor))
    except Exception as e:
        raise ValueError("Revit refused the %s array: %s" % (kind, e))
    doc.Regenerate()
    if group is not None:
        try:
            members = set(iid(i) for i in group.GetCopiedMemberIds())
        except Exception:
            members = set()
        created = [to_id(i) for i in sorted(members)]

result = {"kind": kind, "count": count, "associate": associate, "anchor": anchor_name, "view": v.Name,
          "array_id": iid(group.Id) if group is not None else None, "created": listed([iid(i) for i in created]),
          "by_mm": pt_mm(vec) if vec is not None else None,
          "angle_deg": round(math.degrees(angle), 4) if angle is not None else None}
