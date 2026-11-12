# rift-tool: write
# Match an element's properties onto others, like Revit's Match Type Properties: the source's type (same category), and
# on request the values of named instance parameters (M8, ADR-043). Answers each target's type and values before and
# after. inputs: source, element_ids, match_type=true, parameters
CAP = 200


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


def snapshot(el):
    d = {"id": iid(el.Id), "type_id": iid(el.GetTypeId()) if el.GetTypeId() is not None else None}
    t = doc.GetElement(el.GetTypeId()) if el.GetTypeId() is not None and iid(el.GetTypeId()) > 0 else None
    d["type"] = name_of(t) if t is not None else None
    vals = {}
    for n in names:
        try:
            vals[n] = param_value(find_param(el, n)).get("value")
        except ValueError:
            vals[n] = None
    if vals:
        d["parameters"] = vals
    return d


src = element(arg("source", required=True), "source")
targets = elements_of(arg("element_ids", required=True))
if any(iid(t.Id) == iid(src.Id) for t in targets):
    raise ValueError("the source is among the targets")
match_type = bool(arg("match_type", True))
names = [str(n) for n in (arg("parameters") or [])]
if not match_type and not names:
    raise ValueError("nothing to match: match_type true, or parameters [names]")
if src.Category is None:
    raise ValueError("source %d has no category" % iid(src.Id))
wrong = [iid(t.Id) for t in targets if t.Category is None or iid(t.Category.Id) != iid(src.Category.Id)]
if wrong:
    raise ValueError("elements %s are not of the source's category (%s)" % (wrong[:20], src.Category.Name))
grouped = [iid(t.Id) for t in targets if iid(t.GroupId) > 0]
if grouped:
    raise ValueError("elements %s are in a group: edit the group in Revit" % grouped[:20])
src_type = src.GetTypeId()
if match_type:
    if src_type is None or iid(src_type) <= 0:
        raise ValueError("source %d has no type" % iid(src.Id))
    invalid = [iid(t.Id) for t in targets if not t.IsValidType(src_type)]
    if invalid:
        raise ValueError("the source's type is not valid for elements %s (another family kind)" % invalid[:20])
values = []
for n in names:
    p = find_param(src, n)
    if p.StorageType == getattr(StorageType, "None"):
        raise ValueError("parameter '%s' holds no value" % n)
    v = param_value(p)
    raw = v.get("value")
    if p.StorageType == StorageType.Double and not is_length(p):
        raw = p.AsDouble()
    values.append((n, p.StorageType, raw, is_length(p)))
    for t in targets:
        tp = find_param(t, n)
        if tp.IsReadOnly:
            raise ValueError("parameter '%s' is read-only on element %d" % (n, iid(t.Id)))
before = [snapshot(t) for t in targets[:CAP]]
replaced = {}

with tx("match_element_properties"):
    for t in targets:
        cur = t
        if match_type and iid(t.GetTypeId()) != iid(src_type):
            new_id = t.ChangeTypeId(src_type)
            if new_id is not None and iid(new_id) > 0 and iid(new_id) != iid(t.Id):
                replaced[iid(t.Id)] = iid(new_id)
                cur = doc.GetElement(new_id)
        for n, st, raw, length in values:
            tp = find_param(cur, n)
            if st == StorageType.Double and not length:
                ok = tp.Set(float(raw))
                if not ok:
                    raise ValueError("Revit refused the value of '%s' on element %d" % (n, iid(cur.Id)))
            else:
                set_param(tp, raw)

after = []
for t in targets[:CAP]:
    now = doc.GetElement(to_id(replaced.get(iid(t.Id), iid(t.Id))))
    after.append(snapshot(now) if now is not None else None)
result = {"source": iid(src.Id), "source_type": name_of(doc.GetElement(src_type)) if src_type is not None and iid(src_type) > 0 else None,
          "matched": listed([iid(t.Id) for t in targets]), "parameters": names,
          "changes": [{"id": b["id"], "before": b, "after": a} for b, a in zip(before, after)],
          "changes_truncated": len(targets) > CAP,
          "replaced": [{"id": k, "new_id": replaced[k]} for k in sorted(replaced)]}
