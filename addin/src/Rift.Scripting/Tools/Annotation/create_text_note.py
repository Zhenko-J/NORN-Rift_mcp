# rift-tool: write
# Create a text note in a view, optionally wrapped, rotated, aligned and with a leader (rvt-mcp's create_text_note).
# inputs: view, at_mm, text, type, width_mm, rotation_deg=0, align=left, leader_to_mm
v = require_document_view(arg("view", required=True))
if isinstance(v, ViewSchedule) or isinstance(v, View3D) or v.ViewType == ViewType.ProjectBrowser:
    raise ValueError("view '%s' is a %s: text notes go in a plan, section, elevation, drafting view, legend or sheet" % (v.Name, v.ViewType))


def view_point(value, what):
    """[x, y] in the view's plane (model x, y for a plan, drafting view or sheet; right, up from the view origin for a
    section or elevation), or [x, y, z] model coordinates, all in mm."""
    if value is None:
        raise bad_argument("%s is required" % what)
    value = list(value)
    if len(value) == 3:
        return pt(value)
    if len(value) != 2:
        raise ValueError("%s is [x, y] or [x, y, z] in mm, not %r" % (what, value))
    if abs(v.ViewDirection.Z) > 0.999:
        return XYZ(float(value[0]) / MM, float(value[1]) / MM, v.Origin.Z)
    return v.Origin.Add(v.RightDirection.Multiply(float(value[0]) / MM)).Add(v.UpDirection.Multiply(float(value[1]) / MM))


at = view_point(arg("at_mm", required=True), "at_mm")
text = clean_text(arg("text", required=True), 4000)
if not text.strip():
    raise ValueError("text is empty")
note_type = type_of(arg("type"), cls=TextNoteType, what="text type") if arg("type") else default_type("TextNoteType")
width = arg("width_mm")
width_ft = None
if width is not None:
    width_ft = float(width) / MM
    lo = TextNote.GetMinimumAllowedWidth(doc, note_type.Id)
    hi = TextNote.GetMaximumAllowedWidth(doc, note_type.Id)
    if width_ft < lo or width_ft > hi:
        raise ValueError("width_mm %.1f is outside what type '%s' allows (%.1f to %.1f mm on paper)" % (float(width), name_of(note_type), lo * MM, hi * MM))
rotation = float(arg("rotation_deg", 0.0) or 0.0)
align = arg("align", "left") or "left"
ALIGN = {"left": HorizontalTextAlignment.Left, "center": HorizontalTextAlignment.Center, "right": HorizontalTextAlignment.Right}
if align not in ALIGN:
    raise ValueError("align must be left, center or right, not '%s'" % align)
leader_to = view_point(arg("leader_to_mm"), "leader_to_mm") if arg("leader_to_mm") is not None else None
opts = TextNoteOptions(note_type.Id)
opts.HorizontalAlignment = ALIGN[align]
opts.Rotation = math.radians(rotation)
with tx("create_text_note"):
    if width_ft is not None:
        note = TextNote.Create(doc, v.Id, at, width_ft, text, opts)
    else:
        note = TextNote.Create(doc, v.Id, at, text, opts)
    has_leader = False
    if leader_to is not None:
        ld = note.AddLeader(TextNoteLeaderTypes.TNLT_STRAIGHT_L)
        ld.End = leader_to
        has_leader = True
    doc.Regenerate()
    width_out = round(note.Width * MM, 1)
result = {"id": iid(note.Id), "view": v.Name, "type": name_of(note_type), "at_mm": pt_mm(at), "width_mm": width_out,
          "rotation_deg": rotation, "align": align, "leader": has_leader, "text_length": len(text)}
