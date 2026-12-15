## beyond — snapshots, comparison, several documents, rules, rollback

Nothing has been run in Revit (Revit belongs to the user during the work). Everything below is **unchecked** and is run on SANDBOX copies, in a throwaway working folder.

### Preparation
- A SANDBOX copy of a project of a few hundred elements (walls, doors, rooms, views on sheets), open and shown.
- Two closed copies of the same project (`A_SANDBOX.rvt`, `B_SANDBOX.rvt`) and a file from an earlier year (`OLD_SANDBOX.rvt`, e.g. 2024).
- An empty output folder chosen for the test.

### 1. Snapshot and comparison
1. `rift-mcp selftest`: `beyond.snapshot_elements_page` and `beyond.rules_on_views` are `ok`.
2. `snapshot_elements {categories: ["Walls"], limit: 200}`: `total` = number of walls; a wall has `unique_id`, `type`, `level`, `curve_mm` (ends in mm as in Revit, within 0.1 mm), `bbox_mm`, and its Comments and Unconnected Height parameters with `u: "mm"`. Measure: the page of 200 elements with all parameters stays inline (no `result_ref`) and answers in under 10 s.
3. `snapshot_model {folder}` on the whole project: the file exists, `coverage.*.complete` is true, note duration and size. Two successive snapshots with no change differ only by `taken_utc`.
4. Move a wall by 1000 mm, change a door's Mark, add a wall, delete a door. `compare_snapshots {before}` (without `after`): exactly that wall `moved_mm: 1000.0`, the Mark before → after, one wall `added`, one door `removed`, nothing else in Walls and Doors; `summary.elements.by_category` confirms it.
5. The `model_diff` prompt "since this morning" leads the assistant to these calls without writing.

### 2. Rollback
1. `revert_to_snapshot {snapshot, expected_document}` (dry run): `plan.set_values` = 1 (the Mark), the move counted in `not_revertable.moved`, the deleted door in `not_revertable.removed`, the added wall in `added_left_in_place`.
2. Same call with `delete_added: true`: in Heimdall, the dry run then the keep ask for consent (deletion). Kept: **one** undo entry, the Mark is back, the added wall is gone.
3. Check that a value of type `Double` with no length unit (e.g. an entered area) comes back through its displayed value.

### 3. Several documents
1. `open_background_document {path: A}`: no window opens, no dialog remains; `close_background_document {handle}` closes it. On the shown document or with a wrong handle: refused.
2. `open_background_document` on `OLD_SANDBOX.rvt`: `upgraded: true`, `saved_in_version` = the old year. Note whether an upgrade dialog appears.
3. `for_each_document {files: [A, B], tool: "get_warnings_summary"}`: two results, `closed: true` for each, the documents open in Revit afterwards = those before.
4. `for_each_document {files: [A, B], tool: "set_element_parameters", arguments, save: true}` in Heimdall: dry runs of both files first, **a single** question (form or `CONFIRM_IN_CHAT`) listing the files and the receipts, then each file kept and saved without a new question; reopen A: the value is there.
5. Same thing with a file of the list already open by the user: it stays open, it is saved, it is not closed.
6. `for_each_document {files: [OLD], mode: "upgrade", save_to}`: new file in the current year (BasicFileInfo), source intact. Then `overwrite: true` without `save_to`: does `Document.Save()` succeed on an upgraded file? (otherwise: go through `save_as` on the same path — to fix).
7. Workshared file (central) without `detach_workshared`: refused; with it: opened detached, never saved over the central.

### 4. Rules
1. `check_rules` with the rule Doors / "Fire Rating" `has_value`: the doors with no value listed with their id.
2. Rooms: `Area greater 0` flags an unenclosed room (area 0); `Number has_value` a room without a number.
3. Workshared copy: `Workset not_equals "<name>"` compares the displayed name of the workset.
4. `save_rules_to` then `rules_file`: same result.

### 5. User activity (`get_activity`, added at integration)
1. `get_activity` (cursor 0): `enabled: true`, `recording_since` at the time Revit started.
2. By hand in Revit: move a wall, undo, redo, change view, select two doors, save. `get_activity` with the previous cursor: one `change` entry (category Walls, 1 modified, the wall's id, Revit's undo name), `undo`, `redo`, `view_activated` (view type, never its name), a single `selection` (2, Doors), `saved`. No parameter value or model text.
3. A `create_wall` as a dry run then kept by RIFT, and a read-only `for_each_document`: none of this appears (no change, no background document opening).
4. 600 successive selections on two documents alternately: 500 entries at most, `lost: true` for a cursor that is too old.
5. `"watch_activity": false` in `config.json`, Revit restarted: `enabled: false`, no entry.
