# rift-tool: write
# Create a revision at the end of the sequence (rvt-mcp's create_revision).
# inputs: description, date, issued_by, issued_to, numbering=numeric|alphanumeric|none, visibility=cloud_and_tag|tag|hidden
description = clean_text(arg("description", required=True), 1000)
date = clean_text(arg("date"), 200) if arg("date") is not None else None
issued_by = clean_text(arg("issued_by"), 200) if arg("issued_by") is not None else None
issued_to = clean_text(arg("issued_to"), 200) if arg("issued_to") is not None else None
numbering = arg("numbering", "numeric") or "numeric"
visibility = arg("visibility", "cloud_and_tag") or "cloud_and_tag"

NUMBERING = {"numeric": "Numeric", "alphanumeric": "Alphanumeric", "none": "None"}
VISIBILITY = {"cloud_and_tag": "CloudAndTagVisible", "tag": "TagVisible", "hidden": "Hidden"}
if numbering not in NUMBERING:
    raise ValueError("numbering is numeric, alphanumeric or none, not %r" % (numbering,))
if visibility not in VISIBILITY:
    raise ValueError("visibility is cloud_and_tag, tag or hidden, not %r" % (visibility,))
if doc.IsFamilyDocument:
    raise ValueError("a family document has no revisions: open a project")
vis_value = getattr(RevisionVisibility, VISIBILITY[visibility])

# Revit 2022+: the numbering is a RevisionNumberingSequence (its NumberType), no longer the revision's NumberType.
warnings = []
sequence = None
sequences = None
try:
    sequences = sorted(collect(RevisionNumberingSequence), key=lambda s: iid(s.Id))
except Exception:
    sequences = None
if numbering != "none" and sequences is not None:
    matching = [s for s in sequences if str(s.NumberType) == NUMBERING[numbering]]
    if matching:
        sequence = matching[0]
    else:
        warnings.append("no %s numbering sequence in the document: Revit's default sequence kept (create one in Sheet "
                        "Issues/Revisions)" % numbering)

with tx("create_revision"):
    rev = Revision.Create(doc)
    rev.Description = description
    if date is not None:
        rev.RevisionDate = date
    if issued_by is not None:
        rev.IssuedBy = issued_by
    if issued_to is not None:
        rev.IssuedTo = issued_to
    rev.Visibility = vis_value
    if sequences is None:
        try:
            setattr(rev, "NumberType", getattr(RevisionNumberType, NUMBERING[numbering]))
        except Exception as e:
            warnings.append("numbering not set: %s" % e)
    elif numbering == "none":
        # to check in Revit: an invalid RevisionNumberingSequenceId gives a revision without number.
        try:
            rev.RevisionNumberingSequenceId = ElementId.InvalidElementId
        except Exception as e:
            warnings.append("Revit kept a numbering sequence: %s" % e)
    elif sequence is not None:
        rev.RevisionNumberingSequenceId = sequence.Id

seq_el = None
try:
    sid = rev.RevisionNumberingSequenceId
    seq_el = doc.GetElement(sid) if sid is not None and iid(sid) > 0 else None
except Exception:
    pass
result = {"id": iid(rev.Id), "sequence": rev.SequenceNumber, "number": rev.RevisionNumber,
          "description": rev.Description, "date": rev.RevisionDate, "issued_by": rev.IssuedBy, "issued_to": rev.IssuedTo,
          "numbering": {"requested": numbering, "sequence_id": iid(seq_el.Id) if seq_el is not None else None,
                        "sequence_name": name_of(seq_el) if seq_el is not None else None},
          "visibility": visibility, "warnings": warnings}
