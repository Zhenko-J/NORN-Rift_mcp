# rift-tool: write
# Finds and replaces a string in texts: single-line text, multiline text (in its contents, so its formatting is kept;
# a match split by formatting codes is reported in `skipped`), attribute values and dimension text overrides, in model
# space and the paper spaces, optionally on matching layers only. Run it as a dry run first: the answer lists every
# change (old and new text) before anything is kept. Texts on locked layers are skipped. One undo entry when kept.
# inputs: find, replace, match_case, layer, space, include, limit_listed
import re
needle = str(arg("find", required=True))
replacement = clean_text(arg("replace", ""), 2000)
flags = 0 if arg("match_case", False) else re.IGNORECASE
pattern = re.compile(re.escape(needle), flags)
layer = arg("layer")
space_filter = arg("space", "all") or "all"
if space_filter not in ("model", "paper", "all"):
    raise ValueError("space must be model, paper or all")
KINDS = ("text", "mtext", "attributes", "dimensions")
include = list(arg("include") or KINDS)
for k in include:
    if k not in KINDS:
        raise ValueError("include holds some of %s" % ", ".join(KINDS))
listed_max = max(1, min(int(arg("limit_listed", 500) or 500), 5000))


def swap(text):
    return pattern.sub(lambda m: replacement, text)


plans = []
skipped = []
for space, layout, ent in entities(space_filter):
    if not like(ent.Layer, layer):
        continue
    targets = []
    if isinstance(ent, DBText) and "text" in include:
        targets.append((ent, "TextString", ent.TextString))
    elif isinstance(ent, MText) and "mtext" in include:
        if pattern.search(ent.Contents or ""):
            targets.append((ent, "Contents", ent.Contents))
        elif pattern.search(ent.Text or ""):
            skipped.append({"handle": hexh(ent), "reason": "the match is split by formatting codes"})
    elif isinstance(ent, Dimension) and "dimensions" in include:
        if ent.DimensionText:
            targets.append((ent, "DimensionText", ent.DimensionText))
    elif isinstance(ent, BlockReference) and "attributes" in include:
        try:
            for aid in ent.AttributeCollection:
                a = get(aid)
                targets.append((a, "TextString", a.TextString))
        except Exception:
            pass
    for obj, prop, text in targets:
        if not text or not pattern.search(text):
            continue
        if get(obj.LayerId).IsLocked:
            skipped.append({"handle": hexh(obj), "reason": "on a locked layer"})
            continue
        plans.append((obj, prop, text, swap(text), space, layout))

changes = []
for obj, prop, old, new, space, layout in plans:
    if not obj.IsWriteEnabled:
        obj.UpgradeOpen()
    if prop == "Contents":
        obj.Contents = new
    elif prop == "DimensionText":
        obj.DimensionText = new
    else:
        obj.TextString = new
    changes.append({"handle": hexh(obj), "class": dxf(obj), "layer": obj.Layer, "layout": layout, "old": old[:500], "new": new[:500]})
result = {"changes": changes[:listed_max], "count": len(changes), "truncated": len(changes) > listed_max,
          "skipped": skipped[:200], "dry_run": bool(rift_dry_run)}
