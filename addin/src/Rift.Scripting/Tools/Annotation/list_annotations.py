# rift-tool: read
# Text notes, dimensions, spot dimensions and tags of a view (or of every view), with their text or value, overrides,
# type, leader and position in mm: what edit_text_notes, edit_dimensions and edit_tags change (M8, ADR-043). Paged by
# id. inputs: view, all_views=false, kinds (text_note, dimension, spot_dimension, tag), contains, limit, offset
KINDS = ("text_note", "dimension", "spot_dimension", "tag")

all_views = bool(arg("all_views", False))
v = None if all_views else require_document_view(arg("view"))
kinds = arg("kinds") or list(KINDS)
bad = [k for k in kinds if k not in KINDS]
if bad:
    raise ValueError("kinds are %s, not %s" % (", ".join(KINDS), bad))
needle = (arg("contains") or "").lower()


def scope(cls):
    col = FilteredElementCollector(doc, v.Id) if v is not None else FilteredElementCollector(doc)
    return col.OfClass(cls)


def type_name(e):
    t = doc.GetElement(e.GetTypeId()) if e.GetTypeId() is not None and iid(e.GetTypeId()) > 0 else None
    return name_of(t) if t is not None else None


rows = []
if "text_note" in kinds:
    for n in scope(TextNote):
        rows.append({"id": iid(n.Id), "kind": "text_note", "view_id": iid(n.OwnerViewId), "type": type_name(n),
                     "text": n.Text, "leaders": n.LeaderCount, "at_mm": pt_mm(n.Coord),
                     "align": str(n.HorizontalAlignment)})
if "dimension" in kinds or "spot_dimension" in kinds:
    for d in scope(Dimension):
        spot = isinstance(d, SpotDimension)
        if (spot and "spot_dimension" not in kinds) or (not spot and "dimension" not in kinds):
            continue
        row = {"id": iid(d.Id), "kind": "spot_dimension" if spot else "dimension", "type": type_name(d),
               "view_id": iid(d.OwnerViewId)}
        if d.NumberOfSegments <= 1:
            row["value"] = d.ValueString
            row["overrides"] = {"prefix": d.Prefix, "suffix": d.Suffix, "above": d.Above, "below": d.Below,
                                "value_override": d.ValueOverride}
        else:
            segs = []
            for i in range(d.NumberOfSegments):
                s = d.Segments[i]
                segs.append({"index": i, "value": s.ValueString, "overrides": {"prefix": s.Prefix, "suffix": s.Suffix,
                             "above": s.Above, "below": s.Below, "value_override": s.ValueOverride}})
            row["segments"] = segs
        try:
            row["has_leader"] = bool(d.HasLeader)
        except Exception:
            row["has_leader"] = None
        rows.append(row)
if "tag" in kinds:
    for cls in (IndependentTag, SpatialElementTag):
        for t in scope(cls):
            row = {"id": iid(t.Id), "kind": "tag", "class": t.GetType().Name, "type": type_name(t),
                   "view_id": iid(t.OwnerViewId), "text": t.TagText, "has_leader": bool(t.HasLeader),
                   "head_mm": pt_mm(t.TagHeadPosition), "orientation": str(t.TagOrientation)}
            if isinstance(t, IndependentTag):
                try:
                    row["tagged_ids"] = sorted(iid(i) for i in t.GetTaggedLocalElementIds())[:20]
                except Exception:
                    row["tagged_ids"] = []
            rows.append(row)


def text_of(r):
    parts = [r.get("text") or "", r.get("value") or "", r.get("type") or ""]
    for o in [r.get("overrides") or {}] + [s["overrides"] for s in r.get("segments", [])]:
        parts.extend(x or "" for x in o.values())
    return " ".join(parts).lower()


if needle:
    rows = [r for r in rows if needle in text_of(r)]
result = page(rows, order="id", name="annotations")
result["view"] = v.Name if v is not None else None
