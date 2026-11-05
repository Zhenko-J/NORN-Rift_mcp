# rift-tool: read
# Entries of the document's keynote table (key, text, parent) and the keynote file it is loaded from (rvt-mcp's
# list_keynotes). inputs: prefix, contains, limit, offset
prefix = arg("prefix") or None
contains = (arg("contains") or "").lower() or None
table = KeynoteTable.GetKeynoteTable(doc)
if table is None:
    raise ValueError("the document has no keynote table (Annotate > Keynote > Keynoting Settings in Revit)")
source = None
try:
    ref = table.GetExternalFileReference()
    if ref is not None:
        source = ModelPathUtils.ConvertModelPathToUserVisiblePath(ref.GetAbsolutePath())
except Exception:
    source = None
try:
    entries = list(table.GetKeyBasedTreeEntries())
except Exception as e:
    raise ValueError("the keynote table is not loaded (%s): reload it in Revit (Keynoting Settings)" % getattr(e, "Message", str(e)))
rows = []
for en in entries:
    key = en.Key
    try:
        text = en.KeynoteText
    except Exception:
        text = None
    if prefix is not None and not (key or "").startswith(prefix):
        continue
    if contains is not None and contains not in (key or "").lower() and contains not in (text or "").lower():
        continue
    rows.append({"key": key, "text": text, "parent": en.ParentKey or None})
result = page(rows, key=lambda d: d["key"] or "", order="key", name="keynotes")
# the keynote file path is model data shown to the user, never a file this script opens
result["keynote_file"] = source
