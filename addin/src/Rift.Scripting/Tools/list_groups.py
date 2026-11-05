# rift-tool: read
# Model, detail and attached detail groups, or the members of one group, paged (rvt-mcp's list_groups and
# get_group_members). inputs: kind=all|model|detail|attached, group, include_members=false, limit, offset
kind = arg("kind", "all") or "all"
if kind not in ("all", "model", "detail", "attached"):
    raise ValueError("kind is one of all, model, detail, attached, not %r" % (kind,))
group_ref = arg("group")
include_members = bool(arg("include_members", False))
cap = max(1, min(int(arg("limit", 500) or 500), 5000))

MODEL = iid(ElementId(BuiltInCategory.OST_IOSModelGroups))
DETAIL = iid(ElementId(BuiltInCategory.OST_IOSDetailGroups))
ATTACHED = iid(ElementId(BuiltInCategory.OST_IOSAttachedDetailGroups))


def valid(eid):
    return eid is not None and iid(eid) > 0


def attached_parent(g):
    try:
        return g.AttachedParentId if valid(g.AttachedParentId) else None
    except Exception:
        return None


def kind_of(g):
    cid = iid(g.Category.Id) if g.Category is not None else None
    if cid == ATTACHED or attached_parent(g) is not None:
        return "attached"
    if cid == DETAIL:
        return "detail"
    if cid == MODEL:
        return "model"
    return "detail" if valid(g.OwnerViewId) else "model"


def row(g, members=False):
    t = g.GroupType
    ids = sorted(iid(i) for i in g.GetMemberIds())
    d = {"id": iid(g.Id), "name": name_of(t) if t is not None else name_of(g),
         "type_id": iid(t.Id) if t is not None else None, "kind": kind_of(g), "member_count": len(ids)}
    if valid(g.OwnerViewId):
        ov = doc.GetElement(g.OwnerViewId)
        d["owner_view"] = {"id": iid(g.OwnerViewId), "name": name_of(ov) if ov is not None else None}
    parent = attached_parent(g)
    if parent is not None:
        d["attached_parent_id"] = iid(parent)
    try:
        if valid(g.LevelId):
            d["level"] = name_of(doc.GetElement(g.LevelId))
    except Exception:
        pass
    loc = g.Location
    if isinstance(loc, LocationPoint):
        d["origin_mm"] = pt_mm(loc.Point)
    if members:
        d["member_ids"] = ids[:cap]
        d["members_truncated"] = len(ids) > cap
    return d


groups = list(collect(Group))
counts = {"model": 0, "detail": 0, "attached": 0}
for g in groups:
    counts[kind_of(g)] += 1

if group_ref is not None and group_ref != "":
    target = None
    instances = []
    if is_id(group_ref):
        el = doc.GetElement(to_id(group_ref))
        if isinstance(el, Group):
            target = el
        elif isinstance(el, GroupType):
            instances = [g for g in groups if iid(g.GetTypeId()) == iid(el.Id)]
            if not instances:
                raise ValueError("group type %s has no placed group" % group_ref)
    if target is None and not instances:
        gt = find_one(collect(GroupType), group_ref, "group type")
        instances = [g for g in groups if iid(g.GetTypeId()) == iid(gt.Id)]
        if not instances:
            raise ValueError("group type '%s' has no placed group" % name_of(gt))
    note = None
    if target is None:
        instances.sort(key=lambda g: iid(g.Id))
        target = instances[0]
        if len(instances) > 1:
            note = "%d groups of this type are placed: members of group %d listed (pass a group id for another)" % (
                len(instances), iid(target.Id))
    rows = []
    for i in target.GetMemberIds():
        el = doc.GetElement(i)
        rows.append(summary(el) if el is not None else {"id": iid(i), "missing": True})
    list_name = "members"
    extra = {"group": row(target), "instances_of_type": sorted(iid(g.Id) for g in instances) if instances else [iid(target.Id)]}
    if note:
        extra["note"] = note
else:
    rows = [row(g, include_members) for g in groups if kind == "all" or kind_of(g) == kind]
    list_name = "groups"
    extra = {"kind": kind, "counts": counts, "group_types": sum(1 for t in collect(GroupType))}

result = page(rows, order="id", name=list_name)
result.update(extra)
