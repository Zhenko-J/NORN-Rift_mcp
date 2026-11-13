# rift-tool: write
# Sets attribute values of block references: title blocks and labels. Each item names one reference by handle, or every
# reference of a block in a layout (block + layout, the title-block case), and gives tag -> value. An item whose
# reference or tag does not exist is reported in `skipped` and the others are still set (a missing tag never cancels
# the batch). One undo entry when kept; unchanged values are not rewritten.
# inputs: items[{handle? | block + layout?, values{tag: value}}]
items = list(arg("items", required=True))
if len(items) > 500:
    raise ValueError("at most 500 items at a time")


def references(item, i):
    if item.get("handle"):
        obj = get(by_handle(str(item["handle"]).strip().upper()))
        if not isinstance(obj, BlockReference):
            raise ValueError("items[%d].handle is not a block reference" % i)
        return [obj]
    block = item.get("block")
    if not block:
        raise ValueError("items[%d] needs handle, or block (and optionally layout)" % i)
    out = []
    for space, layout, ent in entities("all"):
        if isinstance(ent, BlockReference) and block_name(ent).upper() == str(block).upper():
            if item.get("layout") and layout.upper() != str(item["layout"]).upper():
                continue
            out.append(ent)
    return out


plans = []
skipped = []
for i, item in enumerate(items):
    values = dict(item.get("values") or {})
    if not values:
        raise ValueError("items[%d].values is empty" % i)
    refs = references(item, i)
    if not refs:
        skipped.append({"item": i, "reason": "no block reference matches"})
        continue
    for ref in refs:
        by_tag = {}
        for aid in ref.AttributeCollection:
            a = get(aid)
            by_tag[a.Tag.upper()] = aid
        for tag, value in values.items():
            aid = by_tag.get(str(tag).upper())
            if aid is None:
                skipped.append({"item": i, "handle": hexh(ref), "tag": str(tag), "reason": "no such attribute"})
                continue
            if get(get(aid).LayerId).IsLocked:
                skipped.append({"item": i, "handle": hexh(ref), "tag": str(tag), "reason": "on a locked layer"})
                continue
            plans.append((ref, aid, str(tag).upper(), clean_text(value, 2000)))

changed = []
for ref, aid, tag, value in plans:
    a = get(aid)
    if a.TextString == value:
        continue
    if not a.IsWriteEnabled:
        a.UpgradeOpen()
    old = a.TextString
    a.TextString = value
    changed.append({"handle": hexh(ref), "tag": tag, "old": old, "new": value})
result = {"changed": changed[:1000], "count": len(changed), "skipped": skipped[:200], "truncated": len(changed) > 1000}
