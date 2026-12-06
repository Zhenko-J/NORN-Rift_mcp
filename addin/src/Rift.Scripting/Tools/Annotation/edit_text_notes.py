# rift-tool: write
# Edit text notes: find and replace across notes (formatting kept, each match reported, so a dry run is the report),
# set the text, add or remove leaders, change the type or the alignment; only the keys passed change (M8, ADR-043).
# Notes: given ids, or every note of a view, or of the whole document. inputs: text_ids, view, all_views=false, find,
# replace_with, match_case=false, whole_word=false, text, add_leader, remove_leaders=false, type, align
MAX_NOTES = 5000
CAP = 200
LEADERS = {"straight_left": "TNLT_STRAIGHT_L", "straight_right": "TNLT_STRAIGHT_R", "arc_left": "TNLT_ARC_L",
           "arc_right": "TNLT_ARC_R"}
ALIGN = {"left": HorizontalTextAlignment.Left, "center": HorizontalTextAlignment.Center,
         "right": HorizontalTextAlignment.Right}

ids = arg("text_ids") or []
all_views = bool(arg("all_views", False))
if ids:
    notes = []
    for r in ids:
        e = element(r, "text note")
        if not isinstance(e, TextNote):
            raise ValueError("element %s is a %s, not a text note" % (r, cat_name(e)))
        notes.append(e)
elif all_views:
    notes = list(collect(TextNote))
else:
    vv = require_document_view(arg("view"))
    notes = list(FilteredElementCollector(doc, vv.Id).OfClass(TextNote))
if len(notes) > MAX_NOTES:
    raise ValueError("%d text notes, more than %d: narrow by view or ids" % (len(notes), MAX_NOTES))

find = arg("find")
replace_with = arg("replace_with")
if (find is None) != (replace_with is None):
    raise ValueError("find and replace_with go together")
if find is not None and str(find) == "":
    raise ValueError("find is empty")
if replace_with is not None:
    replace_with = clean_text(replace_with, 2000)
match_case = bool(arg("match_case", False))
whole_word = bool(arg("whole_word", False))
new_text = clean_text(arg("text"), 8000) if arg("text") is not None else None
if new_text is not None and find is not None:
    raise ValueError("pass text or find/replace_with, not both")
add_leader = arg("add_leader")
if add_leader is not None and add_leader not in LEADERS:
    raise ValueError("add_leader must be %s, not '%s'" % (", ".join(sorted(LEADERS)), add_leader))
remove_leaders = bool(arg("remove_leaders", False))
if add_leader and remove_leaders:
    raise ValueError("add_leader and remove_leaders together make no sense")
new_type = type_of(arg("type"), cls=TextNoteType, what="text type") if arg("type") else None
align = arg("align")
if align is not None and align not in ALIGN:
    raise ValueError("align must be left, center or right, not '%s'" % align)
if find is None and new_text is None and not add_leader and not remove_leaders and new_type is None and align is None:
    raise ValueError("nothing to change: pass find/replace_with, text, add_leader, remove_leaders, type or align")


def ranges_in(ft):
    """Start indexes of every match of `find` in a FormattedText, left to right, without overlap."""
    out = []
    start = 0
    total = len(ft.GetPlainText())
    while start < total:
        r = ft.Find(str(find), start, match_case, whole_word)
        # the span from Start to End (the range's character count, not a length in the model)
        span = 0 if r is None else r.End - r.Start
        if span <= 0:
            break
        out.append((r.Start, span))
        start = r.Start + span
    return out


# work out each note's change before the transaction: the dry run is the find/replace report
plan = []
matches = 0
for n in notes:
    entry = {"note": n, "replace": None}
    if find is not None:
        ft = n.GetFormattedText()
        found = ranges_in(ft)
        if not found:
            continue
        matches += len(found)
        entry["replace"] = found
    plan.append(entry)
if find is not None and not plan:
    raise ValueError("'%s' is found in none of the %d text notes" % (find, len(notes)))
leader_kind = getattr(TextNoteLeaderTypes, LEADERS[add_leader]) if add_leader else None
before = dict((iid(e["note"].Id), {"text": e["note"].Text, "leaders": e["note"].LeaderCount,
                                   "type": name_of(e["note"].TextNoteType)}) for e in plan[:CAP])

with tx("edit_text_notes"):
    for e in plan:
        n = e["note"]
        try:
            if e["replace"]:
                ft = n.GetFormattedText()
                # right to left, so that the earlier start indexes stay valid
                for s, ln in reversed(e["replace"]):
                    ft.SetPlainText(TextRange(s, ln), replace_with)
                n.SetFormattedText(ft)
            if new_text is not None:
                n.Text = new_text
            if remove_leaders:
                n.RemoveLeaders()
            if leader_kind is not None:
                n.AddLeader(leader_kind)
            if new_type is not None:
                n.ChangeTypeId(new_type.Id)
            if align is not None:
                n.HorizontalAlignment = ALIGN[align]
        except Exception as ex:
            if isinstance(ex, ValueError):
                raise ex
            raise ValueError("Revit refused the change of text note %d: %s" % (iid(n.Id), ex))

rows = []
for e in plan[:CAP]:
    n = e["note"]
    rows.append({"id": iid(n.Id), "view_id": iid(n.OwnerViewId), "matches": len(e["replace"] or []),
                 "before": before[iid(n.Id)],
                 "after": {"text": n.Text, "leaders": n.LeaderCount, "type": name_of(n.TextNoteType)}})
result = {"notes_examined": len(notes), "changed": listed([iid(e["note"].Id) for e in plan]), "matches": matches,
          "notes": rows, "notes_truncated": len(plan) > CAP}
