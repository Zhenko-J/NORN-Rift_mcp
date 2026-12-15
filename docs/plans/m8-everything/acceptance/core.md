## core — the M8 foundation and `list_scope_boxes`

Nothing has been run in Revit (Revit belongs to the user during the work). To check, on a SANDBOX copy of a project:

1. `rift-mcp selftest`: the line `core.list_scope_boxes_page` is `ok` and counts the document's scope boxes.
2. The fragment's "to check in Revit" points (`server/src/rift_mcp/m8/core.py`), copied below by the assembler.
3. The installed build contains `list_scope_boxes`: `get_context` does not say so, but `list_scope_boxes {limit: 1}` answers a page instead of `tool list_scope_boxes is not available in this build`.
