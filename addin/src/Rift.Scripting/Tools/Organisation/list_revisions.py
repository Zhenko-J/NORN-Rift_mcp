# rift-tool: read
# The revisions of the document in sequence order, with their numbering, visibility and the sheets each is on
# (rvt-mcp's list_revisions). inputs: include_sheets=true, limit, offset
include_sheets = bool(arg("include_sheets", True))

VISIBILITY = {"CloudAndTagVisible": "cloud_and_tag", "TagVisible": "tag", "Hidden": "hidden"}


def numbering(rev):
    d = {"sequence_id": None, "sequence_name": None, "type": None}
    try:
        sid = rev.RevisionNumberingSequenceId
        seq = doc.GetElement(sid) if sid is not None and iid(sid) > 0 else None
        if seq is not None:
            d["sequence_id"] = iid(seq.Id)
            d["sequence_name"] = name_of(seq)
            d["type"] = str(seq.NumberType).lower()
        else:
            d["type"] = "none"
    except Exception:
        try:
            d["type"] = str(getattr(rev, "NumberType")).lower()
        except Exception:
            pass
    return d


on_sheets = {}
if include_sheets:
    for s in collect(ViewSheet):
        if s.IsTemplate:
            continue
        by_hand = set(iid(i) for i in s.GetAdditionalRevisionIds())
        for rid in s.GetAllRevisionIds():
            on_sheets.setdefault(iid(rid), []).append({"id": iid(s.Id), "number": s.SheetNumber, "name": s.Name,
                                                       "by_hand": iid(rid) in by_hand})

rows = []
for rid in Revision.GetAllRevisionIds(doc):
    rev = doc.GetElement(rid)
    if rev is None:
        continue
    d = {"id": iid(rev.Id), "sequence": rev.SequenceNumber, "number": rev.RevisionNumber,
         "description": rev.Description, "date": rev.RevisionDate, "issued_by": rev.IssuedBy,
         "issued_to": rev.IssuedTo, "issued": bool(rev.Issued), "numbering": numbering(rev),
         "visibility": VISIBILITY.get(str(rev.Visibility), str(rev.Visibility))}
    if include_sheets:
        sheets = sorted(on_sheets.get(iid(rev.Id), []), key=lambda x: (x["number"] or "", x["id"]))
        d["sheet_count"] = len(sheets)
        d["sheets"] = sheets
    rows.append(d)
result = page(rows, key=lambda d: (d["sequence"], d["id"]), order="sequence", name="revisions")
