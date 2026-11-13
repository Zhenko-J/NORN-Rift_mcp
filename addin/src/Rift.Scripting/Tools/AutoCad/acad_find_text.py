# rift-tool: read
# Texts that contain a string: single-line text, multiline text (its plain text), attribute values of block references
# and dimension text overrides, in model space and the paper spaces; with handle, class, layer, layout and the text.
# inputs: find, match_case, layer, space, limit, offset
import re
needle = str(arg("find", required=True))
flags = 0 if arg("match_case", False) else re.IGNORECASE
pattern = re.compile(re.escape(needle), flags)
layer = arg("layer")
space_filter = arg("space", "all") or "all"
if space_filter not in ("model", "paper", "all"):
    raise ValueError("space must be model, paper or all")


def texts(ent):
    """(where, text) pairs of an entity that hold text."""
    if isinstance(ent, DBText):
        yield "text", ent.TextString
    elif isinstance(ent, MText):
        yield "mtext", ent.Text
    elif isinstance(ent, Dimension):
        if ent.DimensionText:
            yield "dimension_override", ent.DimensionText
    elif isinstance(ent, BlockReference):
        try:
            for aid in ent.AttributeCollection:
                a = get(aid)
                yield "attribute:" + a.Tag, a.TextString
        except Exception:
            return


rows = []
for space, layout, ent in entities(space_filter):
    if not like(ent.Layer, layer):
        continue
    for where, text in texts(ent):
        if text and pattern.search(text):
            row = summary(space, layout, ent)
            row["where"] = where
            row["text"] = text[:500]
            row["matches"] = len(pattern.findall(text))
            rows.append(row)
result = page(rows, key=lambda r: (r["layout"], r["handle"]), order="layout, handle", name="texts")
