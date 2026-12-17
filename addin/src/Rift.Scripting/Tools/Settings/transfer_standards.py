# rift-tool: write
# Transfer of project standards between two open documents (M8, ADR-043): copies view templates, filters, line styles,
# line and fill patterns, text, dimension and filled region types, materials, family types, schedules, legends and
# drafting views (with their content) from the source into the document named by expected_document, with
# ElementTransformUtils.CopyElements. The source document is only read, never changed. A dry run lists what would be
# copied, skipped or renamed. Names already in the destination follow duplicates: skip (the default: keep the
# destination's, copy nothing), use_destination (copy; dependent and same-named types map to the destination's), rename
# (copy under "<name><rename_suffix>"; not for line styles and family types, whose names Revit's API cannot change).
# Types the copied items depend on (patterns of a template, a material of a type) always map to the destination's
# when their name exists there. inputs: source (title or path of an open document), items [{kind, names [..] (default:
# all of that kind)}], duplicates=skip|use_destination|rename, rename_suffix=" (transferred)", with_content=true
KINDS = ("view_templates", "filters", "line_styles", "line_patterns", "fill_patterns", "text_types", "dimension_types",
         "filled_region_types", "materials", "family_types", "schedules", "legends", "drafting_views")
NO_RENAME = ("line_styles", "family_types")
src_ref = str(arg("source", required=True)).strip()
policy = arg("duplicates", "skip") or "skip"
if policy not in ("skip", "use_destination", "rename"):
    raise ValueError("duplicates is skip, use_destination or rename, not %r" % (policy,))
# Characters Revit refuses in an element name ("Name cannot include prohibited characters").
PROHIBITED = "\\:{}[]|;<>?`~\"\n\t"


def legal_name(text):
    """The name with every character Revit refuses replaced by '-'."""
    return "".join("-" if ch in PROHIBITED else ch for ch in text)


raw_suffix = clean_text(arg("rename_suffix", " (transferred)") or " (transferred)", 60)
suffix = legal_name(raw_suffix)
if not suffix.strip():
    raise ValueError("rename_suffix %r leaves nothing once the characters Revit refuses in a name (%s) are removed"
                     % (raw_suffix, " ".join(PROHIBITED.strip())))
with_content = bool(arg("with_content", True))
wanted = arg("items", required=True)

src = None
matches = []
for d in doc.Application.Documents:
    if d.IsLinked or d.Equals(doc):
        continue
    if d.Title == src_ref or (d.PathName or "").lower() == src_ref.lower():
        matches.append(d)
if len(matches) != 1:
    raise ValueError("source '%s' %s (get_context lists the open documents; the destination is expected_document)"
                     % (src_ref, "is not an open document" if not matches else "is ambiguous: pass its path"))
src = matches[0]


def of_kind(d, kind):
    col = lambda cls: list(FilteredElementCollector(d).OfClass(cls))
    if kind == "view_templates":
        return [(v.Name, v) for v in col(View) if v.IsTemplate]
    if kind == "filters":
        return [(f.Name, f) for f in col(FilterElement)]
    if kind == "line_styles":
        lines_cat = Category.GetCategory(d, BuiltInCategory.OST_Lines)
        out = []
        for s in lines_cat.SubCategories:
            gs = s.GetGraphicsStyle(GraphicsStyleType.Projection)
            if gs is not None:
                out.append((s.Name, gs))
        return out
    if kind == "line_patterns":
        return [(p.Name, p) for p in col(LinePatternElement)]
    if kind == "fill_patterns":
        return [(p.Name, p) for p in col(FillPatternElement)]
    if kind == "text_types":
        return [(name_of(t), t) for t in col(TextNoteType)]
    if kind == "dimension_types":
        return [(name_of(t), t) for t in col(DimensionType)]
    if kind == "filled_region_types":
        return [(name_of(t), t) for t in col(FilledRegionType)]
    if kind == "materials":
        return [(m.Name, m) for m in col(Material)]
    if kind == "family_types":
        return [("%s: %s" % (t.FamilyName, name_of(t)), t) for t in col(FamilySymbol)]
    if kind == "schedules":
        return [(s.Name, s) for s in col(ViewSchedule) if not s.IsTemplate and not s.IsTitleblockRevisionSchedule
                and not s.IsInternalKeynoteSchedule]
    if kind == "legends":
        return [(v.Name, v) for v in col(View) if not v.IsTemplate and v.ViewType == ViewType.Legend]
    return [(v.Name, v) for v in col(ViewDrafting) if not v.IsTemplate]


plan = []  # (kind, name, source element, destination element of that name or None, action, new name)
notes = []
taken = {}  # kind -> names used in the destination (existing and planned), for unique renamed copies


def renamed(kind, n):
    """A legal name for the copy, unique among the destination's names of that kind."""
    base = legal_name(n + suffix)
    candidate, i = base, 2
    while candidate in taken[kind]:
        candidate = "%s %d" % (base, i)
        i += 1
    taken[kind].add(candidate)
    return candidate


for item in wanted:
    if not isinstance(item, dict) or item.get("kind") not in KINDS:
        raise ValueError("each item is {kind, names}, kind one of %s; not %r" % (", ".join(KINDS), item))
    kind = item["kind"]
    source_items = of_kind(src, kind)
    dest_names = dict(of_kind(doc, kind))
    taken.setdefault(kind, set(dest_names.keys()))
    names = item.get("names")
    if names:
        by_name = dict(source_items)
        missing = [n for n in names if n not in by_name]
        if missing:
            raise refusal("not_found", "%s not found in '%s': %s" % (kind, src.Title, ", ".join(missing)))
        source_items = [(n, by_name[n]) for n in names]
    if not source_items:
        notes.append("no %s in '%s': nothing to transfer for that kind" % (kind.replace("_", " "), src.Title))
    for n, el in source_items:
        dest = dest_names.get(n)
        action = "copy" if dest is None else {"skip": "skip", "use_destination": "copy", "rename": "rename"}[policy]
        if action == "rename" and kind in NO_RENAME:
            raise api_limit("duplicates rename does not apply to %s (Revit's API cannot rename them; '%s' exists in "
                            "this document)" % (kind, n), "use skip or use_destination")
        if action == "copy":
            taken[kind].add(n)
        plan.append((kind, n, el, dest, action, renamed(kind, n) if action == "rename" else None))
if len(plan) > 2000:
    raise ValueError("%d items: transfer at most 2000 at a time (narrow names)" % len(plan))


class Duplicates(IDuplicateTypeNamesHandler):
    """Types the copied items bring along that already exist by name: the destination's are used."""

    def OnDuplicateTypeNamesFound(self, args):
        return DuplicateTypeAction.UseDestinationTypes


options = CopyPasteOptions()
options.SetDuplicateTypeNamesHandler(Duplicates())
identity = Transform.Identity
done = []
# The destination's element is renamed aside while its namesake is copied in; a legal, unlikely name.
temp_stamp = "rift-transfer-%s" % System.Guid.NewGuid().ToString("N")[:8]


def owned_by(d, view_id):
    """The elements drawn in a view (detail lines, regions, text, components...), not the view itself."""
    return [x.Id for x in FilteredElementCollector(d).OwnedByView(view_id).WhereElementIsNotElementType()
            if not isinstance(x, View) and x.Category is not None]


with tx("transfer_standards"):
    for kind, n, el, dest, action, new_name in plan:
        row = {"kind": kind, "name": n, "action": action}
        if action == "skip":
            done.append(row)
            continue
        if action == "rename":
            dest.Name = temp_stamp
        copied = ElementTransformUtils.CopyElements(src, List[ElementId]([el.Id]), doc, identity, options)
        new = [doc.GetElement(i) for i in copied]
        main = None
        for x in new:
            if x is not None and x.GetType() == el.GetType():
                main = x
                break
        if action == "rename":
            if main is not None:
                main.Name = new_name
            dest.Name = n
        if main is not None and with_content and isinstance(el, View) and kind in ("legends", "drafting_views"):
            # Copying a view between documents brings the view alone: its content follows view to view.
            doc.Regenerate()
            source_content = owned_by(src, el.Id)
            already = len(owned_by(doc, main.Id))
            row["content_in_source"] = len(source_content)
            if source_content and already == 0:
                try:
                    pasted = ElementTransformUtils.CopyElements(el, List[ElementId](source_content), main, identity, options)
                    row["content_copied"] = pasted.Count
                except Exception as ex:
                    row["content_copied"] = 0
                    row["content_error"] = clean_text(str(ex), 200)
            else:
                row["content_copied"] = already
        row["id"] = iid(main.Id) if main is not None else None
        row["as"] = name_of(main) if main is not None else None
        row["elements_added"] = len(new)
        done.append(row)

counts = {}
for r in done:
    counts[r["action"]] = counts.get(r["action"], 0) + 1
result = {"source": src.Title, "destination": doc.Title, "duplicates": policy, "counts": counts,
          "items": done[:500], "truncated": len(done) > 500, "source_changed": False}
if notes:
    result["notes"] = notes
