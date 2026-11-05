# rift-tool: write
# Join or unjoin the geometry of elements, or switch the join order of a pair (no rvt-mcp counterpart). Pairs are the
# first element with each of the others, or the explicit pairs. Answers each pair's join state before and after.
# inputs: element_ids, action=join (join, unjoin, switch_order), pairs
CAP = 500


def join_state(a, b):
    joined = bool(JoinGeometryUtils.AreElementsJoined(doc, a, b))
    d = {"joined": joined}
    if joined:
        try:
            d["first_cuts_second"] = bool(JoinGeometryUtils.IsCuttingElementInJoin(doc, a, b))
        except Exception:
            d["first_cuts_second"] = None
    return d


def boxes_touch(a, b):
    ba, bb = a.get_BoundingBox(None), b.get_BoundingBox(None)
    if ba is None or bb is None:
        return False
    tol = 0.01 / MM
    return (ba.Min.X <= bb.Max.X + tol and bb.Min.X <= ba.Max.X + tol and ba.Min.Y <= bb.Max.Y + tol
            and bb.Min.Y <= ba.Max.Y + tol and ba.Min.Z <= bb.Max.Z + tol and bb.Min.Z <= ba.Max.Z + tol)


action = str(arg("action", "join") or "join")
if action not in ("join", "unjoin", "switch_order"):
    raise ValueError("action must be join, unjoin or switch_order, not '%s'" % action)
explicit = arg("pairs")
if explicit:
    raw = []
    for p in explicit:
        if p is None or len(p) != 2:
            raise ValueError("each pair is [a, b], not %r" % (p,))
        raw.append((p[0], p[1]))
else:
    ids = arg("element_ids", required=True)
    if len(ids) < 2:
        raise ValueError("element_ids needs two or more elements")
    raw = [(ids[0], other) for other in ids[1:]]
if len(raw) > CAP:
    raise ValueError("%d pairs: at most %d in one call" % (len(raw), CAP))
pairs = []
for ra, rb in raw:
    a, b = element(ra), element(rb)
    if iid(a.Id) == iid(b.Id):
        raise ValueError("element %d is paired with itself" % iid(a.Id))
    pairs.append((a, b))

rows = []
for a, b in pairs:
    rows.append({"a": iid(a.Id), "b": iid(b.Id), "before": join_state(a, b), "status": None})
for row, (a, b) in zip(rows, pairs):
    if action == "join" and row["before"]["joined"]:
        row["status"] = "already joined"
    elif action == "join" and not boxes_touch(a, b):
        row["status"] = "skipped: the elements do not touch"
    elif action in ("unjoin", "switch_order") and not row["before"]["joined"]:
        row["status"] = "skipped: not joined"

with tx("join_elements"):
    for row, (a, b) in zip(rows, pairs):
        if row["status"] is not None:
            continue
        try:
            if action == "join":
                JoinGeometryUtils.JoinGeometry(doc, a, b)
            elif action == "unjoin":
                JoinGeometryUtils.UnjoinGeometry(doc, a, b)
            else:
                JoinGeometryUtils.SwitchJoinOrder(doc, a, b)
            row["status"] = "done"
        except Exception as e:
            row["status"] = "refused by Revit: %s" % e
    doc.Regenerate()

for row, (a, b) in zip(rows, pairs):
    row["after"] = join_state(a, b)
done = [r for r in rows if r["status"] == "done"]
result = {"action": action, "pairs": len(rows), "changed": len(done), "unchanged": len(rows) - len(done),
          "results": rows}
