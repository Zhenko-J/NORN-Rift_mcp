# rift-tool: write
# Create a line pattern from its segments, or redefine one (M8, ADR-043). Segments alternate dash or dot, then space,
# lengths in mm on paper (a dot has no length). inputs: name, segments [{kind: dash|space|dot, length_mm}],
# overwrite=false (redefine an existing pattern of that name)
name = clean_text(arg("name", required=True), 250).strip()
overwrite = bool(arg("overwrite", False))
KINDS = {"dash": LinePatternSegmentType.Dash, "space": LinePatternSegmentType.Space, "dot": LinePatternSegmentType.Dot}
segs = List[LinePatternSegment]()
plan = []
for s in arg("segments", required=True):
    if not isinstance(s, dict) or s.get("kind") not in KINDS:
        raise ValueError("each segment is {kind: dash|space|dot, length_mm}, not %r" % (s,))
    length = 0.0 if s["kind"] == "dot" else float(s.get("length_mm") or 0)
    if s["kind"] != "dot" and length <= 0:
        raise ValueError("a %s needs a positive length_mm" % s["kind"])
    segs.Add(LinePatternSegment(KINDS[s["kind"]], length / MM))
    plan.append({"kind": s["kind"], "length_mm": length})
if len(plan) < 2 or plan[0]["kind"] == "space" or any(plan[i]["kind"] == "space" for i in range(0, len(plan), 2)) \
        or any(plan[i]["kind"] != "space" for i in range(1, len(plan), 2)) or len(plan) % 2:
    raise ValueError("segments alternate a dash or dot with a space, starting with a dash or dot (an even count)")
existing = LinePatternElement.GetLinePatternElementByName(doc, name)
if existing is not None and not overwrite:
    raise ValueError("line pattern '%s' exists: pass overwrite true to redefine it (every style using it changes)" % name)

with tx("create_line_pattern"):
    pattern = LinePattern(name)
    pattern.SetSegments(segs)
    if existing is not None:
        existing.SetLinePattern(pattern)
        el = existing
    else:
        el = LinePatternElement.Create(doc, pattern)

result = {"id": iid(el.Id), "name": el.Name, "redefined": existing is not None,
          "segments": [{"kind": str(s.Type).lower(), "length_mm": round(s.Length * MM, 3)} for s in el.GetLinePattern().GetSegments()]}
