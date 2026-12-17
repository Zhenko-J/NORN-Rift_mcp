# rift-tool: write
# Add or remove revisions assigned by hand to sheets: reads, merges and rewrites each sheet's list (rvt-mcp's
# assign_revision_to_sheet). inputs: sheets, add, remove (revisions by id, sequence number or description)
sheet_refs = arg("sheets", required=True)
if not isinstance(sheet_refs, list):
    sheet_refs = [sheet_refs]
adds = arg("add") or []
removes = arg("remove") or []
if not isinstance(adds, list):
    adds = [adds]
if not isinstance(removes, list):
    removes = [removes]
if not adds and not removes:
    raise ValueError("pass add, remove or both")

all_sheets = [s for s in collect(ViewSheet) if not s.IsTemplate]
revisions = [doc.GetElement(i) for i in Revision.GetAllRevisionIds(doc)]
revisions = [r for r in revisions if r is not None]
seq_of = dict((iid(r.Id), r.SequenceNumber) for r in revisions)


def sheet_of(ref):
    if is_id(ref):
        el = doc.GetElement(to_id(ref))
        if isinstance(el, ViewSheet) and not el.IsTemplate:
            return el
    text = str(ref)
    by_number = [s for s in all_sheets if s.SheetNumber == text]
    if len(by_number) == 1:
        return by_number[0]
    return find_one(all_sheets, ref, "sheet")


def revision_of(ref):
    if is_id(ref):
        el = doc.GetElement(to_id(ref))
        if isinstance(el, Revision):
            return el
        by_seq = [r for r in revisions if r.SequenceNumber == int(ref)]
        if len(by_seq) == 1:
            return by_seq[0]
    text = str(ref)
    for match in (lambda r: r.Description == text, lambda r: (r.Description or "").lower() == text.lower()):
        found = [r for r in revisions if match(r)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise refusal("ambiguous", "revision '%s' is ambiguous (%d revisions share the description; pass the id or "
                          "sequence number)" % (text, len(found)), candidates=candidate_rows(found))
    raise refusal("not_found", "revision '%s' not found (pass an id, a sequence number or a description)" % text)


def described(rid):
    r = doc.GetElement(to_id(rid))
    return {"id": rid, "sequence": r.SequenceNumber if r is not None else None,
            "number": r.RevisionNumber if r is not None else None,
            "description": r.Description if r is not None else None}


add_revs = []
for ref in adds:
    r = revision_of(ref)
    if iid(r.Id) not in [iid(x.Id) for x in add_revs]:
        add_revs.append(r)
remove_revs = []
for ref in removes:
    r = revision_of(ref)
    if iid(r.Id) not in [iid(x.Id) for x in remove_revs]:
        remove_revs.append(r)
both = set(iid(r.Id) for r in add_revs) & set(iid(r.Id) for r in remove_revs)
if both:
    raise ValueError("revision %s is both added and removed" % ", ".join(str(b) for b in sorted(both)))
issued = [r for r in add_revs + remove_revs if r.Issued]
if issued:
    raise ValueError("revision(s) %s are issued: Revit refuses to add or remove an issued revision (untick Issued in "
                     "Sheet Issues/Revisions first)" % ", ".join("%d (seq %d)" % (iid(r.Id), r.SequenceNumber) for r in issued))

sheets = []
for ref in sheet_refs:
    s = sheet_of(ref)
    if iid(s.Id) not in [iid(x.Id) for x in sheets]:
        sheets.append(s)

warnings = []
plans = []
for s in sheets:
    before = [iid(i) for i in s.GetAdditionalRevisionIds()]
    on_sheet = set(iid(i) for i in s.GetAllRevisionIds())
    after = list(before)
    for r in remove_revs:
        rid = iid(r.Id)
        if rid in after:
            after.remove(rid)
        elif rid in on_sheet:
            warnings.append("sheet %s: revision %d comes from revision clouds, it cannot be removed here (delete or "
                            "change the clouds)" % (s.SheetNumber, rid))
        else:
            warnings.append("sheet %s: revision %d is not on the sheet" % (s.SheetNumber, rid))
    for r in add_revs:
        rid = iid(r.Id)
        if rid not in after:
            after.append(rid)
    after.sort(key=lambda rid: (seq_of.get(rid, 0), rid))
    plans.append((s, before, after, sorted(before, key=lambda rid: (seq_of.get(rid, 0), rid)) != after))

with tx("set_sheet_revisions"):
    for s, before, after, changed in plans:
        if changed:
            s.SetAdditionalRevisionIds(id_list(after))

rows = []
involved = set()
for s, before, after, changed in plans:
    now = [iid(i) for i in s.GetAdditionalRevisionIds()]
    involved.update(before)
    involved.update(now)
    rows.append({"id": iid(s.Id), "number": s.SheetNumber, "name": s.Name, "changed": changed,
                 "before": before, "after": now, "all_on_sheet": [iid(i) for i in s.GetAllRevisionIds()]})
result = {"sheets": rows, "changed": sum(1 for r in rows if r["changed"]),
          "revisions": [described(rid) for rid in sorted(involved, key=lambda rid: (seq_of.get(rid, 0), rid))],
          "warnings": warnings}
