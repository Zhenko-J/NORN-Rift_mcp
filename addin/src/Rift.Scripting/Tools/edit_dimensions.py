# rift-tool: write
# Edit dimensions and spot dimensions: text overrides (prefix, suffix, above, below, replace the value with text; an
# empty string clears), of the whole dimension or of some segments, the type, the leader, the text position reset; only
# the keys passed change. Witness line gaps and extensions are not exposed by Revit's API (set them in the dimension
# type) (M8, ADR-043). inputs: dimension_ids, prefix, suffix, above, below, value_override, segments, type,
# has_leader, reset_text_position=false
CAP = 200
TEXTS = ("prefix", "suffix", "above", "below", "value_override")
ATTR = {"prefix": "Prefix", "suffix": "Suffix", "above": "Above", "below": "Below", "value_override": "ValueOverride"}

dims = []
for r in arg("dimension_ids", required=True):
    e = element(r, "dimension")
    if not isinstance(e, Dimension):
        raise ValueError("element %s is a %s, not a dimension" % (r, cat_name(e)))
    dims.append(e)
texts = {}
for k in TEXTS:
    if arg(k) is not None:
        texts[k] = clean_text(arg(k), 500)
segments = arg("segments")
new_type = None
if arg("type"):
    styles = set(str(d.DimensionType.StyleType) for d in dims)
    cands = [t for t in collect(DimensionType) if str(t.StyleType) in styles]
    new_type = find_one(cands, arg("type"), "dimension type")
has_leader = arg("has_leader")
reset = bool(arg("reset_text_position", False))
if not texts and new_type is None and has_leader is None and not reset:
    raise ValueError("nothing to change: pass prefix, suffix, above, below, value_override, type, has_leader or "
                     "reset_text_position")
if segments is not None and not texts:
    raise ValueError("segments only applies to the text overrides")
pinned = [iid(d.Id) for d in dims if d.Pinned]
if pinned:
    raise ValueError("dimensions %s are pinned" % pinned[:20])


def targets(d):
    """The objects the text keys apply to: the dimension itself, or the chosen segments of a multi-segment one."""
    if d.NumberOfSegments <= 1:
        return [d]
    segs = [d.Segments[i] for i in range(d.NumberOfSegments)]
    if segments is None:
        return segs
    out = []
    for i in segments:
        i = int(i)
        if i < 0 or i >= len(segs):
            raise ValueError("dimension %d has %d segments; segment %d does not exist" % (iid(d.Id), len(segs), i))
        out.append(segs[i])
    return out


def snap(d):
    out = {"id": iid(d.Id), "type": name_of(d.DimensionType), "value": d.ValueString if d.NumberOfSegments <= 1 else None}
    objs = targets(d) if texts else [d]
    out["texts"] = [dict((k, getattr(o, ATTR[k])) for k in TEXTS) for o in objs[:20]]
    try:
        out["has_leader"] = bool(d.HasLeader)
    except Exception:
        out["has_leader"] = None
    return out


plan = [(d, targets(d)) for d in dims]
before = [snap(d) for d in dims[:CAP]]
with tx("edit_dimensions"):
    for d, objs in plan:
        try:
            for o in objs:
                for k, val in texts.items():
                    setattr(o, ATTR[k], val)
            if new_type is not None:
                d.DimensionType = new_type
            if has_leader is not None:
                d.HasLeader = bool(has_leader)
            if reset:
                if d.NumberOfSegments <= 1:
                    if d.IsTextPositionAdjustable():
                        d.ResetTextPosition()
                else:
                    for s in objs:
                        if s.IsTextPositionAdjustable():
                            s.ResetTextPosition()
        except Exception as e:
            raise ValueError("Revit refused the change of dimension %d: %s" % (iid(d.Id), e))
    doc.Regenerate()

after = [snap(d) for d in dims[:CAP]]
result = {"changed": listed([iid(d.Id) for d in dims]), "keys": sorted(texts) + (["type"] if new_type else [])
          + (["has_leader"] if has_leader is not None else []) + (["reset_text_position"] if reset else []),
          "changes": [{"id": b["id"], "before": b, "after": a} for b, a in zip(before, after)],
          "changes_truncated": len(dims) > CAP}
