# rift-tool: write
# Appearance and totals of a schedule (M8, ADR-043): grand totals (with title and count), title, headers, grid lines,
# filter by sheet, linked files, striped rows, text types of title/header/body, grouped column headers, and the style
# of field columns (bold, italic, underline, colours, font, size). Only the keys given change. Revit's API has no
# conditional formatting: conditional_formats is refused with what to do instead.
# inputs: schedule, grand_totals {show, title, count, title_text}, show_title, show_headers, grid_lines,
# filter_by_sheet, include_links, striped_rows, text_types {title, header, body}, group_headers [{from, to, caption}],
# field_styles [{field, bold, italic, underline, text_color, background_color, font, size_mm}], conditional_formats
vs = schedule(arg("schedule", required=True))
defn = vs.Definition
if arg("conditional_formats"):
    raise api_limit("Revit's API does not expose conditional formatting of schedule fields",
                    "set it in Revit (Schedule Properties > Formatting > Conditional Format), or filter and sort with "
                    "set_schedule_sort_filter")
totals = arg("grand_totals")
flags = {}
for key, prop in (("show_title", "ShowTitle"), ("show_headers", "ShowHeaders"), ("grid_lines", "ShowGridLines"),
                  ("filter_by_sheet", "IsFilteredBySheet"), ("include_links", "IncludeLinkedFiles")):
    if arg(key) is not None:
        flags[prop] = bool(arg(key))
if "IsFilteredBySheet" in flags and not defn.IsValidCategoryForFilterBySheet():
    raise ValueError("this schedule's category cannot be filtered by sheet")
if "IncludeLinkedFiles" in flags and not defn.CanIncludeLinkedFiles():
    raise ValueError("this schedule cannot include linked files")
striped = arg("striped_rows")
text_types = {}
for key, prop in (("title", "TitleTextTypeId"), ("header", "HeaderTextTypeId"), ("body", "BodyTextTypeId")):
    ref = (arg("text_types") or {}).get(key)
    if ref:
        t = find_one(collect(TextNoteType), ref, "text type")
        if not vs.IsValidTextTypeId(t.Id):
            raise ValueError("text type '%s' cannot be used in a schedule" % name_of(t))
        text_types[prop] = t

if totals is not None and not isinstance(totals, dict):
    raise ValueError("grand_totals is {show, title, count, title_text}")
total_title = clean_text(totals.get("title_text"), 250) if totals and totals.get("title_text") else None

visible = [defn.GetField(i) for i in range(defn.GetFieldCount()) if not defn.GetField(i).IsHidden]


def column_of(ref):
    f = schedule_field(vs, ref)
    for n, v in enumerate(visible):
        if v.FieldId == f.FieldId:
            return n
    raise ValueError("field '%s' is hidden: a hidden field has no column" % f.GetName())


groups = []
for g in arg("group_headers") or []:
    if not isinstance(g, dict) or g.get("from") is None or g.get("to") is None:
        raise ValueError("each group header is {from, to, caption}, not %r" % (g,))
    a, b = column_of(g["from"]), column_of(g["to"])
    groups.append((min(a, b), max(a, b), clean_text(g.get("caption") or "", 250)))

styles = []
for item in arg("field_styles") or []:
    if not isinstance(item, dict) or not item.get("field"):
        raise ValueError("each field style is {field, bold, italic, underline, text_color, background_color, font, size_mm}")
    styles.append((schedule_field(vs, item["field"]), item, color(item.get("text_color")), color(item.get("background_color"))))

if totals is None and not flags and striped is None and not text_types and not groups and not styles:
    raise ValueError("nothing to change: pass grand_totals, a show_ flag, striped_rows, text_types, group_headers or field_styles")

done = []
with tx("set_schedule_appearance"):
    if totals is not None:
        if totals.get("show") is not None:
            defn.ShowGrandTotal = bool(totals["show"])
        if totals.get("title") is not None:
            defn.ShowGrandTotalTitle = bool(totals["title"])
        if totals.get("count") is not None:
            defn.ShowGrandTotalCount = bool(totals["count"])
        if total_title:
            defn.GrandTotalTitle = total_title
        done.append("grand_totals")
    for prop, value in flags.items():
        setattr(defn, prop, value)
        done.append(prop)
    if striped is not None:
        vs.HasStripedRows = bool(striped)
        done.append("striped_rows")
    for prop, t in text_types.items():
        setattr(vs, prop, t.Id)
        done.append(prop)
    if groups:
        header = vs.GetTableData().GetSectionData(SectionType.Header)
        row = header.LastRowNumber
        for left, right, caption in groups:
            if not vs.CanGroupHeaders(row, left, row, right):
                raise ValueError("Revit cannot group columns %d to %d (already grouped, or across a group)" % (left, right))
            vs.GroupHeaders(row, left, row, right, caption)
        done.append("group_headers")
    for f, item, fg, bg in styles:
        style = f.GetStyle()
        over = style.GetCellStyleOverrideOptions()
        if item.get("bold") is not None:
            style.IsFontBold = bool(item["bold"])
            over.Bold = True
        if item.get("italic") is not None:
            style.IsFontItalic = bool(item["italic"])
            over.Italics = True
        if item.get("underline") is not None:
            style.IsFontUnderline = bool(item["underline"])
            over.Underline = True
        if fg is not None:
            style.TextColor = fg
            over.FontColor = True
        if bg is not None:
            style.BackgroundColor = bg
            over.BackgroundColor = True
        if item.get("font"):
            style.FontName = str(item["font"])
            over.Font = True
        if item.get("size_mm") is not None:
            style.TextSize = float(item["size_mm"]) / MM
            over.FontSize = True
        style.SetCellStyleOverrideOptions(over)
        f.SetStyle(style)
        done.append("style of " + f.GetName())

result = {"schedule": vs.Name, "changed": done,
          "grand_totals": {"show": defn.ShowGrandTotal, "title": defn.ShowGrandTotalTitle, "count": defn.ShowGrandTotalCount,
                           "title_text": defn.GrandTotalTitle},
          "show_title": defn.ShowTitle, "show_headers": defn.ShowHeaders, "grid_lines": defn.ShowGridLines}
