# rift-tool: write
# Edit element tags (IndependentTag): move the head by a vector or to a point, turn the leader on or off, attached or
# free leader end, change the tag type, the orientation; only the keys passed change (M8, ADR-043). Room, area and
# space tags take move_by_mm, head_mm, leader and type. inputs: tag_ids, move_by_mm, head_mm, leader, leader_end, type, orientation
CAP = 200
ORIENT = {"horizontal": TagOrientation.Horizontal, "vertical": TagOrientation.Vertical,
          "model": TagOrientation.AnyModelDirection}

tags = []
for r in arg("tag_ids", required=True):
    e = element(r, "tag")
    if not isinstance(e, (IndependentTag, SpatialElementTag)):
        raise ValueError("element %s is a %s, not a tag" % (r, cat_name(e)))
    tags.append(e)
move = pt(arg("move_by_mm")) if arg("move_by_mm") else None
head = arg("head_mm")
if move is not None and head:
    raise ValueError("pass move_by_mm or head_mm, not both")
if head and len(tags) != 1:
    raise ValueError("head_mm places one tag (%d given): use move_by_mm for several" % len(tags))
leader = arg("leader")
end_name = arg("leader_end")
if end_name is not None and end_name not in ("attached", "free"):
    raise ValueError("leader_end must be attached or free, not '%s'" % end_name)
orient = arg("orientation")
if orient is not None and orient not in ORIENT:
    raise ValueError("orientation must be horizontal, vertical or model, not '%s'" % orient)
new_type = None
if arg("type"):
    cats = set(iid(t.Category.Id) for t in tags if t.Category is not None)
    if len(cats) != 1:
        raise ValueError("the tags are of several categories: change the type of one category at a time")
    new_type = type_of(arg("type"), cls=FamilySymbol, cat=tags[0].Category, what="tag type")
if move is None and not head and leader is None and end_name is None and orient is None and new_type is None:
    raise ValueError("nothing to change: pass move_by_mm, head_mm, leader, leader_end, type or orientation")
spatial = [iid(t.Id) for t in tags if isinstance(t, SpatialElementTag)]
if spatial and (end_name is not None or orient is not None):
    raise ValueError("tags %s are room, area or space tags: they take move_by_mm, head_mm, leader and type" % spatial[:20])
if head:
    t0 = tags[0]
    v0 = doc.GetElement(t0.OwnerViewId)
    h = list(head)
    if len(h) == 3:
        head_pt = pt(h)
    else:
        cur = t0.TagHeadPosition
        head_pt = XYZ(float(h[0]) / MM, float(h[1]) / MM, cur.Z) if abs(v0.ViewDirection.Z) > 0.999 else \
            v0.Origin.Add(v0.RightDirection.Multiply(float(h[0]) / MM)).Add(v0.UpDirection.Multiply(float(h[1]) / MM))


def state(t):
    d = {"id": iid(t.Id), "type": name_of(doc.GetElement(t.GetTypeId()))}
    try:
        d["has_leader"] = bool(t.HasLeader)
    except Exception:
        d["has_leader"] = None
    d["head_mm"] = pt_mm(t.TagHeadPosition)
    d["orientation"] = str(t.TagOrientation)
    if isinstance(t, IndependentTag) and t.HasLeader:
        d["leader_end"] = str(t.LeaderEndCondition)
    return d


before = [state(t) for t in tags[:CAP]]
with tx("edit_tags"):
    for t in tags:
        try:
            if new_type is not None:
                t.ChangeTypeId(new_type.Id)
            if leader is not None:
                t.HasLeader = bool(leader)
            if end_name is not None:
                cond = LeaderEndCondition.Attached if end_name == "attached" else LeaderEndCondition.Free
                if not t.HasLeader:
                    raise ValueError("tag %d has no leader: pass leader true with leader_end" % iid(t.Id))
                if not t.CanLeaderEndConditionBeAssigned(cond):
                    raise ValueError("tag %d cannot take a %s leader end" % (iid(t.Id), end_name))
                t.LeaderEndCondition = cond
            if orient is not None:
                t.TagOrientation = ORIENT[orient]
            if move is not None:
                t.TagHeadPosition = t.TagHeadPosition.Add(move)
            elif head:
                t.TagHeadPosition = head_pt
        except Exception as e:
            if isinstance(e, ValueError):
                raise e
            raise ValueError("Revit refused the change of tag %d: %s" % (iid(t.Id), e))
    doc.Regenerate()

after = dict((iid(t.Id), state(t)) for t in tags[:CAP])
result = {"changed": listed([iid(t.Id) for t in tags]),
          "changes": [{"id": b["id"], "before": b, "after": after.get(b["id"])} for b in before],
          "changes_truncated": len(tags) > CAP}
