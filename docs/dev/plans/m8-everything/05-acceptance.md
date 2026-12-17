# M8 acceptance — to run in Revit

File assembled by `tools/assemble_acceptance.py` from `acceptance/<domain>.md` and the
`to_check_in_revit` notes of the fragments (`server/src/rift_mcp/domains/<domain>.py`): do not edit
it by hand, edit the domain's source then rerun the assembler.

Common rules: a SANDBOX copy of a project or of a template open in Revit 2026; Heimdall mode; each
write first as a dry run (receipt read), then kept; `rift-mcp selftest --write` on the copy before
and after the wave. A point that has been run is ticked here with the date and the result.

## Where to start (once Revit is closed)

1. Install the add-in for the right year: `pwsh -File setup.ps1 -CheckOnly`, then
   `pwsh -File setup.ps1 -Year 2026` (Revit and AutoCAD closed); restart Revit, "Always Load".
2. `rift-mcp doctor`: one live Revit instance, the right version, no ignored registration.
3. `rift-mcp selftest` on any document (reads only), then open a SANDBOX copy and
   `rift-mcp selftest --write`.
4. `rift-mcp selftest --tools` on the SANDBOX copy: each typed tool run once, writes as dry
   runs; read the `failed` ones, then the `skipped` ones for lack of an element (add the element
   to the copy and run again with `--only`).
5. `tools/prototypes/model_recette.py` (M7): the 3 steps still to pass.
6. The M8 points where wrong behaviour would make the tool dangerous or useless, in this
   order:
   1. a stairs dry run (`create_stairs`) leaves nothing in the model;
   2. `capture_view` with a region: the cropping is done in a rolled-back transaction, the
      user's view is unchanged;
   3. `cancel_job` while waiting for a long `run_modify`: the job stops, nothing is kept;
   4. AutoCAD: a kept `acad_*` is undone by a single `U`; a dry run leaves no undo entry;
   5. `for_each_document` leaves the documents the user had open open and intact, and only
      closes what it opened;
   6. worksharing (`enable_worksharing`, `worksharing_operation`) only on a throwaway
      central/local pair, never on a real shared model;
   7. `print_sheets` never to a real printer (a virtual PDF printer is refused);
   8. `get_activity`: a change made by hand appears, a change made by RIFT does not appear;
      `watch_activity: false` turns the recording off.
7. Then the rest, domain by domain, in the order of this file.

## autocad — kept writes in AutoCAD

Nothing has been run in AutoCAD or in Revit (they belong to the user during the work). Every check below is done on a **throwaway copy** of a drawing (name marked `SANDBOX`), in the mode chosen by the user, after the user has installed the build. Every AutoCAD API name used by the scripts was checked by reflection on the `AutoCAD.NET` 25.1.0 reference assemblies; the C# is compiled against them. What follows can only be checked by running it.

### Modification path (ADR-044)

1. **One undo entry.** `acad_edit_layers {operation: create, items: [{name: "RIFT-TEST"}]}` as a dry run then kept (same arguments, `dry_run: false`): the command line shows a line `RIFT kept "acad_edit_layers": 1 added…`; a single `U` makes the layer disappear (`acad_list_layers` identical to before).
2. **Dry run without a trace.** After a dry run of each write: the undo drop-down list gains no `EXECUTEFUNCTION` entry (the dry run runs in the application context); `acad_describe_drawing` is identical; no `*Cancel*` on the command line.
3. **Receipt.** `acad_create_entities` of three lines on a layer `A`: `changes.added == 3`, `by_category.LINE.added == 3`, `by_layer.A.added == 3`, three samples carrying `handle` and `layer`; the handles answer `acad_get_entities`.
4. **No finalizer.** Chain 20 reads and 10 dry-run writes then force a garbage collection (let AutoCAD run for 2 min): no "unhandled exception" box (ADR-039: the prelude now goes through `rift_tx`, the wrapper that owns the transaction).
5. **Nested transaction.** When `run_modify` is opened to AutoCAD (see the changelog, "For the integrator"): a script that opens and commits a nested transaction must be kept. If it comes back `rolled_back` with the note `outside_transaction:N`, AutoCAD raises object events on the nested commit: note it; the guard will have to ignore events while its transaction is open.
6. **Wrong drawing.** Two drawings open, dry run on A, the user activates B, keep: `DOCUMENT_MISMATCH`, B untouched.
7. **Cancellation in progress.** `cancel_job` on a long write (2000 entities): `rolled_back`, reason `cancelled`, nothing remains.

### Tools

8. `acad_transform_entities mirror` of a circle and a text: the copied circle keeps a normal `(0,0,1)` (mirror through a vertical plane, not through a 3D line).
9. `acad_insert_block` of a block with attributes: the given values are visible, the others keep the definition's default value.
10. `acad_set_block_attributes {items: [{block: "<title block>", layout: "A1", values: {...}}]}`: only the values that change are rewritten; a missing tag is in `skipped`, the rest is done.
11. `acad_edit_layouts create` then `add_viewport` (scale 0.01): the viewport is on and shows the model around `view_center` at 1:100; the active layout does not change; as a dry run, the layout is not created (LayoutManager under the guard's transaction, to check).
12. `acad_replace_text` as a dry run: the `changes` list (old → new) is complete; a formatted MText whose match is split by a code is in `skipped`.
13. `acad_purge` as a dry run lists the empty layers; kept (Heimdall asks for consent), they disappear; one `U` brings them back.
14. `acad_get_selection` after a selection made by hand: the handles match; the selection stays.

### Operations outside undo

15. `acad_export_pdf` of two layouts into a chosen folder: two PDFs, `BACKGROUNDPLOT` returns to its value, no progress window remains, the layouts do not change (page setup intact).
16. `acad_edit_xrefs reload` then `detach` of an external reference; `attach` of a DWG at point `[0,0]`: the reference is inserted in model space. Heimdall asks for consent before each one.
17. `acad_save_drawing save_as` to a new `.dwg`; `acad_close_drawing save: false` on a second drawing, then on the active drawing (consent asked in Heimdall).
18. `acad_open_drawing` of a `.dwg`: it becomes active; a `.dwt` is refused.

Added at integration (routing and drawing name):

19. Revit and AutoCAD open, no `pid`: `acad_save_drawing` goes to AutoCAD, `save_document` to Revit; with the other host's `pid`, `WRONG_HOST` without sending anything.
20. `run_modify`, `get_change_records`, `record_change`, `list_jobs` and `cancel_job` with AutoCAD's `pid`: served by AutoCAD.
21. `expected_document: "plan.dwg"` (the file name alone) on `run_modify` and on an `acad_*` write: accepted for the active drawing `plan.dwg`, `DOCUMENT_MISMATCH` for `other.dwg`; the full path works too.
22. `get_context` in AutoCAD: `policy.milestone` is `M8`, `run_modes` `[query, modify]`.

Points declared by the fragment `autocad`:

- [ ] AutoCAD (throwaway copy of a drawing): acad_edit_layers create then keep, a single U removes the layer; the line "RIFT kept" appears on the command line.
- [ ] AutoCAD: a dry run of each write (dry_run true) leaves no EXECUTEFUNCTION entry in the undo list and acad_describe_drawing stays identical.
- [ ] AutoCAD: the receipt of acad_create_entities (3 lines on one layer) gives added 3, by_category LINE 3, by_layer <layer> 3 and samples with handle.
- [ ] AutoCAD: run_modify (once run_modify is multi-host) that opens and commits a nested transaction is kept; if it is condemned "outside_transaction", note the case (the object events would fire at the nested commit).
- [ ] AutoCAD: acad_export_pdf of two layouts writes two PDFs, BACKGROUNDPLOT returns to its value, no progress window stays open.
- [ ] AutoCAD: acad_edit_xrefs reload and detach on a throwaway copy; acad_close_drawing save false on a second open drawing.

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

Points declared by the fragment `beyond`:

- [ ] snapshot_elements on a project of a few hundred elements: total equals the elements with a category; a wall has unique_id, type, level, curve_mm (ends in mm as in Revit), bbox_mm, and its Comments and Unconnected Height parameters with u: mm; a page of 200 elements with every parameter stays inline (no result_ref) and takes under 10 s.
- [ ] snapshot_model then move one wall 1000 mm and change a door's Mark: compare_snapshots (no after) reports exactly that wall moved_mm 1000.0 and that door's Mark before -> after, nothing else under Walls and Doors.
- [ ] revert_to_snapshot on that state: the dry run lists one value to set (the Mark) and the wall's move under not_revertable; kept, it is one undo entry and the Mark is back.
- [ ] open_background_document on a closed .rvt of an older Revit year: upgraded true, saved_in_version is the old year, no window opens, no dialog stays open; close_background_document closes it; a document shown in Revit is refused.
- [ ] for_each_document with tool get_warnings_summary on two closed files: each opened and closed (closed true), Revit's open documents afterwards are the same as before.
- [ ] for_each_document upgrade of two files of an older year to a save_to folder: two new files in the current year (BasicFileInfo), sources untouched; saving an upgraded file in place (overwrite, no save_to) succeeds with Document.Save().
- [ ] for_each_document set_element_parameters with save in Heimdall: dry runs of every file first, one question (form or CONFIRM_IN_CHAT) listing the files, then each file kept and saved, none asked again.
- [ ] check_rules with a Workset rule on a workshared copy: the Workset parameter is compared by its displayed workset name; a rule on Rooms Area greater 0 flags an unenclosed room.

## core — the M8 foundation and `list_scope_boxes`

Nothing has been run in Revit (Revit belongs to the user during the work). To check, on a SANDBOX copy of a project:

1. `rift-mcp selftest`: the line `core.list_scope_boxes_page` is `ok` and counts the document's scope boxes.
2. The fragment's "to check in Revit" points (`server/src/rift_mcp/m8/core.py`), copied below by the assembler.
3. The installed build contains `list_scope_boxes`: `get_context` does not say so, but `list_scope_boxes {limit: 1}` answers a page instead of `tool list_scope_boxes is not available in this build`.

Points declared by the fragment `core`:

- [ ] list_scope_boxes on a project with two scope boxes, one rotated: names, ids and the bounding box in mm match Revit's properties (a rotated box reports its axis-aligned extents, `rotated: true`).
- [ ] list_scope_boxes include_users: a plan whose Scope Box parameter names a box, and a grid limited by it, are listed under that box.

## editing_annotation_views — editing, annotation and views

Nothing has been run in Revit (Revit belongs to the user during the work). The API names (types, methods, overloads, properties, enumeration values) of the 25 scripts were checked by reflection on `RevitAPI.dll` 2026.3; what remains to be seen is the behaviour. To run on a SANDBOX copy of a project that has walls, doors, columns, a floor, grids on two levels, ducts and pipes, rooms with a colour scheme, a sheet with two viewports and an unissued revision.

Each write is first run as a dry run (`dry_run` true, receipt read), then kept; Ctrl+Z undoes the "Agent: …" entry in one go.

### Editing (`model`)

1. **reshape_elements** — `trim_corner` on two walls in an L that overshoot by 300 and 500 mm: both ends on the intersection of the location lines, Revit joins them. `extend_to` of three walls to a grid: each nearest end on the grid. Measure with a dimension.
2. `split` of a wall without inserts at two points: three walls whose lengths add up to the original; of a wall hosting a door: refused with the message "Split Element". `split` of a duct: `BreakCurve` gives two ducts; note whether Revit places a fitting and which piece keeps the original id (the script finds the right piece at each cut).
3. `offset` by 1000 mm of a straight wall with a door: the copy is 1000 mm to the left of the wall's direction, door included; of a detail line arc: same side. `copy: false` moves.
4. `scale` 2 of a detail line: length doubled, midpoint fixed; of an image: width doubled, centre fixed.
5. **align_elements** — three columns on a grid (`center`), then `lock: true` in a plan: moving the grid drags the columns. `wall_face: exterior` of a wall whose location line is not the centreline: the exterior face on the grid. Check that a column whose insertion point is not on its central reference plane locks (otherwise Revit's message is returned).
6. **array_elements** — linear 5 × 1000 mm of a desk, `associate: false`: 4 copies; `associate: true`: an array group whose count Revit changes; radial 6 × 60° around a point; check that an array of model elements accepts the active view passed to the API.
7. **match_element_properties** — from one door to three doors of another type, `parameters: ["Comments"]`: types and comments identical; from a wall to a door: refused (category).
8. **copy_elements_between** — `to_views`: detail lines and text of a plan pasted into two other plans at the same coordinates. `to_levels`: walls and floor of level 1 to level 2: on level 2, base offset kept, doors only once; note what becomes of a wall whose top is constrained to a level (the script resets the position, the height is to be looked at).
8b. **align_elements, walls and lock (R15, R16)** — `reference` = a wall, `lock: true` in a plan: the elements are moved, no lock, `warnings` says why (a wall's location line is not a reference). Same test with `reference_face: exterior` (then `interior`): the alignment exists, moving the wall drags the element. A wall aligned with `lock` without `wall_face`: moved, warning. A family whose origin is not on its central plane, `center` + `lock: true`: moved by its insertion point, lock refused by Revit, `warnings` says so and the alignment is not created; if Revit accepts, note the gap between the insertion point and the plane.

### Annotation (`annotation`)

9. **create_spot_dimension** — `elevation` on a floor in a plan, 3 points: three spot elevations reading the top of the floor; `coordinate`: N/E; `kind: slope`: the refusal. Try a family (table): the faces of an instance come from `GetInstanceGeometry`, check that their references are accepted.
10. **create_revision_cloud** — on a sheet around a viewport (`around_element_ids`), and in a plan from a polygon: the cloud carries the revision, the title block lists it; an issued revision is refused.
11. **place_line_based_detail** — a break line across a section: one instance per segment, given length; a point-based detail component points to `place_family_instance`. Insulation: if it is a loaded line-based detail family, it goes here.
12. **edit_text_notes** — `find: "EXIST"`, `replace_with: "EXISTING"` in a view: as a dry run, the list of notes and the number of occurrences; kept, the notes' bold and underline remain. `add_leader`, `remove_leaders`, `type`, `align`.
13. **edit_dimensions** — `prefix` and `value_override: "EQ"` on segment 1 of a chain of three: only that segment changes; `""` restores the value; `reset_text_position`.
14. **edit_tags** — `move_by_mm [500, 0, 0]` and `leader: true` on door tags; `leader_end: free`; type change; a room tag takes `move_by_mm` and `head_mm`.
15. **list_annotations** — reads back the above (per-segment overrides, tag heads).
16. **set_datum_extents** / **get_datum_extents** — in a plan: grids in `view_specific`, bubbles at the start only, `propagate_all_parallel`: the plans of the other levels show the same 2D extents; `curve_mm` shortens a grid in the view; `get_datum_extents` reads it all back.
17. **create_keynote_legend** — a keynote legend with its default fields; `place_view_on_sheet` places it.
17b. **create_dimension, walls (R14)** — two parallel walls without `reference`: `reference: auto` in the receipt, each wall gives its two faces (4 references, segments thickness / gap / thickness). `reference: exterior`, then `interior`: one face per wall. `reference: center` on a wall: refused with the message that points to `auto`; if Revit returns a centreline reference, say so to re-enable the centre. A wall + a door in `auto`: faces of the wall, centre of the door. `references: [{id: <wall>}, {id: <wall>}]` without `kind`: faces (default kind `auto`), `reference` null in the receipt. A stacked wall (parent): does `GetSideFaces` return usable faces? A curtain wall in `auto`: note the refusal message (or the reference returned).

### Views and sheets (`views and sheets`)

18. **set_plan_view_range** — `cut {offset_mm: 1500}`, `depth {level: "below", offset_mm: 0}`: Revit's « Plage de vue » box (French install) shows the same thing; an invalid range (top below the cut) is refused before anything; `underlay: "none"` clears the underlay; a template that controls the range: refused.
19. **set_3d_view** — `orientation: iso_sw`, then `section_box {mode: elements, element_ids: [walls of a room], margin_mm: 500}`, then `lock: true`: view locked, box tight on the walls; in a perspective view, `eye_mm`/`target_mm` move the camera.
20. **duplicate_views** — `as_dependent`, `copies: 2` on a plan: two dependent views "<plan> - 1/2"; `duplicate` of a legend: a new legend.
21. **set_view_crop_shape** — L-shaped polygon in a plan: Revit shows the L-shaped crop (check the elevation Revit expects for a plan's crop curves: the script takes that of the current crop); `reset_shape` restores the rectangle; annotation crop offsets in paper mm; `scope_box` assigns, `"none"` removes.
22. **list_color_fill_schemes** / **edit_color_fill** — room schemes with entries and colours; `set_scheme` on a plan shows the fill; `set_entries` changes a colour; `place_legend` places the legend at the point.
23. **set_temporary_view_mode** — `temporary_properties` with a template, `reveal_hidden`, then the ends: note whether Revit keeps a temporary mode set in a transaction after a dry run.
24. **set_viewport_properties** — viewport type, `label_offset_mm` and line length move the title, `rotation: clockwise`, detail number unique on the sheet.
25. **set_sheet_titleblock** — another title block type on three sheets; on a sheet without a title block it is placed at the origin; `guide_grid` assigns an existing guide grid.
26. **get_view_settings** — on a plan, a section and a 3D view: range, crop, scope box, camera and section box identical to Revit's properties.

Points declared by the fragment `editing_annotation_views`:

- [ ] reshape_elements trim_corner on two walls meeting at an L, one 300 mm short and one 500 mm long past the corner: both ends land on the intersection of their location lines and Revit joins them; extend_to on three walls to a grid: each nearer end on the grid.
- [ ] reshape_elements split of a wall without inserts at two points: three walls whose lengths add up to the original; split of a duct at one point: BreakCurve leaves two ducts (and a union fitting?) and the response lists the new id.
- [ ] reshape_elements offset of a straight wall by 1000 mm: the copy is 1000 mm to the left of the wall's direction, doors copied with it; of an arc detail line: same side.
- [ ] reshape_elements scale 2 of a detail line about its midpoint: length doubled, midpoint fixed; of an image: width doubled, centre fixed.
- [ ] align_elements of three columns to a grid (center) then with lock true in a plan: they sit on the grid and moving the grid drags them; wall_face exterior of a wall whose location line is not its centre: the exterior face lands on the grid.
- [ ] array_elements linear count 5 by_mm [1000, 0, 0] of a desk, associate false: 4 copies 1000 mm apart; associate true: an array group whose number Revit can edit; radial 6 at 60 degrees about a point.
- [ ] match_element_properties from a door to three doors of another type with parameters ['Comments']: types and comments match; a wall to a door is refused (category).
- [ ] copy_elements_between to_views: detail lines and a text note of a plan pasted into two other plans at the same coordinates; to_levels: walls and a floor of level 1 copied to level 2 sit on level 2 with their base offset kept (doors come once, with their walls).
- [ ] create_spot_dimension elevation on a floor in a plan at 3 points: three spots reading the top of the floor; coordinate in a plan reads N/E; kind slope answers the refusal.
- [ ] create_revision_cloud on a sheet around a viewport (around_element_ids) and in a plan from a polygon: the cloud carries the revision and the sheet lists it in its revision block.
- [ ] place_line_based_detail with a break line family across a section: one instance per segment, length as given; a point-based detail component is refused towards place_family_instance.
- [ ] edit_text_notes find 'EXIST' replace_with 'EXISTING' in a view: dry run lists each note and the count of matches; kept, bold and underline of the notes survive.
- [ ] edit_dimensions prefix 'EQ' and value_override 'EQ' on segment 1 of a three-segment string: only that segment changes; '' restores the value.
- [ ] edit_tags move_by_mm [500, 0, 0] and leader true on door tags; leader_end free; type change to another door tag type.
- [ ] list_annotations kinds ['dimension'] contains 'EQ' in the view above: lists the string edited by edit_dimensions with its segment overrides; kinds ['tag'] gives head positions matching Revit's.
- [ ] set_datum_extents in a plan: grids switched to view_specific, bubbles at start only, propagated to the plans of the other levels (propagate_all_parallel): the other plans show the same 2D extents; get_datum_extents reads them back.
- [ ] set_plan_view_range cut {offset_mm: 1500}, depth {level: 'below', offset_mm: 0}: Revit's View Range dialog shows the same; an invalid range (top below cut) is refused before anything changes; underlay 'none' clears the underlay.
- [ ] set_3d_view orientation iso_sw then section_box {mode: elements, element_ids: [a room's walls], margin_mm: 500} then lock true: the view is locked and the box hugs the walls; eye_mm/target_mm in a perspective view moves the camera.
- [ ] duplicate_views option as_dependent copies 2 on a plan: two dependents named '<plan> - 1/2'; option duplicate of a legend: a new legend (an empty one cannot be created).
- [ ] set_view_crop_shape shape_mm an L-shaped polygon in a plan: Revit shows the L crop (check the Z Revit wants for plan crop curves); reset_shape gives back the rectangle; annotation_crop offsets in paper mm; scope_box assigns and 'none' clears.
- [ ] list_color_fill_schemes category Rooms: the schemes, their parameter and entries with colours; edit_color_fill set_scheme on a plan shows the fill, set_entries changes a colour, place_legend places the legend at the point.
- [ ] set_temporary_view_mode temporary_properties with a template, reveal_hidden, then end: check whether Revit keeps a temporary mode made inside a transaction after a dry run.
- [ ] set_viewport_properties on a sheet: viewport type change, label_offset_mm and line length move the title, rotation clockwise, detail number unique on the sheet.
- [ ] set_sheet_titleblock to another A1 title block type on three sheets; on a sheet without one it is placed at the origin; guide_grid assigns an existing guide grid.
- [ ] create_keynote_legend name 'Keynotes': a keynote legend schedule with its default fields; place_view_on_sheet places it.
- [ ] get_view_settings on a plan, a section and a 3D view: view range, crop shape, scope box, camera and section box match Revit's properties.

## know — know rather than guess

Nothing has been run in Revit (Revit belongs to the user during the work). Checked outside Revit: the logic of `describe_api` on the Revit 2026.3 reference assembly (`DescribeApiTests`, `ApiIndexTests`), the server (`test_m8_know.py`). To run, in order, on the open project (read) then on a SANDBOX copy (import):

1. **Installed build.** `describe_api {name: "Wall"}` answers (and not `tool api.describe is not available in this build`). Measure the duration of the first call (reading the metadata of RevitAPI.dll and RevitAPIUI.dll) and of the second (cache): expected < 2 s then < 0.3 s. Note `api_version` (expected 26.x for Revit 2026).
2. **Type.** `describe_api {name: "Wall"}`: `kind` class, `base` `Autodesk.Revit.DB.HostObject`, `api_bases` contains `Element`; each overload of `Create` is `static`, with its named parameters and `returns: Wall`; `Flipped` `get: true, set: false`; `Name` `declared_in: Element`.
3. **Missing member.** `describe_api {name: "DimensionStyleType.Aligned"}`: `total: 0`, `suggestions` not empty; `describe_api {name: "DimensionStyleType"}`: `Linear`, `Angular`… with their integers (compare with `int(DimensionStyleType.Linear)` read by `run_query`).
4. **Policy.** `describe_api {name: "UIApplication.PostCommand"}`: `heimdall` says refused; `{name: "Document.Save"}`: `blocked_in_run` says `save`; `{name: "Autodesk.Revit.DB.IUpdater"}`: `type.heimdall.python` and `.csharp` filled in. A `run_query` script that names `PostCommand` is indeed refused (PolicyError): the answer of `describe_api` says the same thing as the guard.
5. **Outside the API.** `describe_api {name: "System.IO.File"}`: `found: false`, note "only the Revit API assemblies". No other assembly is described.
6. **Assemblies loaded later.** After an IFC export (which loads `RevitAPIIFC` if it is not loaded), `describe_api {name: "IFCExportOptions"}` finds it; note whether `assemblies` (in a `found: false` answer) lists RevitAPIIFC.
7. **Lint W040.** `run_query` with `x = DimensionStyleType.Aligned`: warning W040 in the answer, then IronPython's error (`AttributeError`); with `DimensionStyleType.Linear`: no W040.
8. **`find_elements_by_key`.** On three walls whose UniqueId is read (`run_query`), `{keys: [<uid1>, <uid2>, "unknown"], by: "unique_id"}`: two `ids` of one element, one empty; `{keys: ["A101"], by: "parameter", parameter: "Sheet Number", category: "Sheets"}` finds the sheet.
9. **CSV round trip (SANDBOX copy).** `export_elements_csv {category: "Walls", parameters: ["Comments", "Mark", "Unconnected Height"]}`; in the file, change the Comments of three rows and the height of one row (same unit as the export), delete a wall from the model; `import_parameters {path, expected_document}`: `summary` = 4 `to_apply` at most, 1 `not_found`, the rest `unchanged`; change receipt; `dry_run: false` (Heimdall: after the dry run): **a single** undo entry `Agent: set_element_parameters`, values as in the file; a second import of the same file: everything `unchanged`, nothing is sent.
10. **Type.** Export with `include_type: true`, change a `Type: Type Mark` column: the value goes to the type (all its walls), a second row of the same type with another value is `conflict`.
11. **XLSX.** The same file saved by Excel as .xlsx (with a sheet before the data sheet, `sheet` named): same result as with CSV; a number cell (height) entered in Excel arrives without `.0`.
12. **Key by parameter.** `match_by: "parameter", key_column: "Mark"` with two walls with the same Mark: the row is `ambiguous_key`; an `Area` column: `read_only`.
13. **Consent beyond a thousand elements.** An import that modifies more than 1000 walls in Heimdall: the dry run passes, the keep asks for consent (form or CONFIRM_IN_CHAT), as for `set_element_parameters`.
14. **Toolsets in session.** Claude Code with `rift-mcp serve --toolsets-on-demand`: the first list contains only the core (about 40 tools); `list_toolsets` shows `model` disabled; `enable_toolsets ["model"]`; `create_wall` becomes callable without restarting the client (`tools/list_changed` notification taken into account). Note if the client does not take it into account (in that case: restart the session, and report it).
15. **`describe_tool`.** `describe_tool {name: "set_element_parameters"}` in on-demand mode: full schema, example with `dry_run: true`, `listed: false` and the `enable_toolsets` hint.

Points declared by the fragment `know`:

- [ ] describe_api name 'Wall' in Revit 2026: kind class, base HostObject, every Wall.Create overload static with its parameters; the answer comes in under 2 s on the first call and under 0.3 s afterwards (metadata cached).
- [ ] describe_api name 'DimensionStyleType.Aligned': total 0 and suggestions; 'DimensionStyleType' lists Linear, Angular... with their integers.
- [ ] describe_api name 'UIApplication.PostCommand': heimdall says refused; 'Document.Save': blocked_in_run says save.
- [ ] import_parameters on a CSV written by export_elements_csv (Walls, Comments changed on three rows, one id deleted from the model): dry run reports 3 to_apply, 1 not_found, the rest unchanged; kept with dry_run false: one undo entry 'Agent: set_element_parameters', Comments as in the file.
- [ ] import_parameters on an XLSX saved by Excel with match_by parameter, key_column Mark: a duplicated Mark is reported ambiguous_key; a read-only column (Area) read_only.
- [ ] serve --toolsets-on-demand in Claude Code: the first tool list holds the core only; enable_toolsets ['model'] makes create_wall callable without restarting the client (tools/list_changed honoured).

## mep_structure — MEP (circuits, insulation, sizes, networks, zones) and structure (trusses, area reinforcement, analytical model, loads)

Nothing has been run in Revit (Revit belongs to the user during the work). The API names were checked by reflection on the Revit 2025, 2026 and 2027 reference assemblies (API NuGet packages); the behaviour remains to be observed. Everything is run on a **SANDBOX copy** of an MEP template (duct, pipe, insulation types, panels) and of a structural template (trusses, rebar, load natures), in Heimdall: each write as a dry run first, read, then kept with the same arguments.

### 0. M7 defect of `create_mep_segment` ("The referenced object is not valid")

Cause retained (reading of the code and of the API): the script read, before the transaction, the `Connector` objects of the neighbouring open ends (`open_at`), created the duct, regenerated the document, then reconnected to those objects; a `Connector` is a transient API object that does not necessarily survive regeneration. When the connection failed, the `except` branch re-read `other.Owner.Id` on the invalid object: the exception "The referenced object is not valid" then escaped the `try` and made the whole tool fail. The case occurs as soon as another duct has an open end at the start or end point (repeated pass of the M7 acceptance run: same duct at the same points). Fix: the connectors are stored by (owner id, connector id, index) before the transaction and found again after regeneration; the messages only use these identifiers; a duct whose two ends would meet the same element (overlapping duct) is only connected at the start, with a warning.

To run:
1. Duct A `[0,6000,2500] → [8000,6000,2500]`, 300 × 200: kept.
2. Duct B `[8000,6000,2500] → [8000,9000,2500]`: kept, `connected` = `[{end: start, element_id: A}]`, no error.
3. Duct C at the same points as A: kept, `warnings` contains "overlapping segment", never "The referenced object is not valid".
4. If step 2 still fails: note the exact message and the state of `A` (open connectors via `get_mep_connectors`) — next hypothesis: `Duct.Create` refuses a start point coinciding with an open end (in that case, go through `from_connector`).

### 1. Electrical

1. `create_circuit` on two receptacles (`element_ids`), `panel` = a panel, `load_name` "RIFT test", `rating_a` 16: the panel's `get_panel_schedule` lists the circuit, its load name, 16 A.
2. `edit_circuit add` of a third receptacle, then `remove` of it: members read again; `remove` of the remaining two refused ("would delete circuit").
3. `edit_circuit wires` in the level's plan: wires appear (number in `wires.count`); in 2027 `set wire_type` is refused (the property has disappeared from the API).
4. `create_panel_schedule` without a template then with one: view created, `panel_shown` = id of the panel.
5. `get_electrical_settings`: voltages in V, load classifications and demand factors consistent with « Paramètres électriques » (French install).

### 2. Ventilation and plumbing

1. `set_mep_insulation add` (25 mm) on a duct and its elbow, `set` 40 mm, `remove`: thicknesses read again; `remove` only deletes the insulation (Heimdall asks for consent). Same for `kind lining` on a duct; refused on a pipe.
2. `create_mep_flex flex_duct` from an air terminal (open connector) to the end of a duct: `connected` has two entries.
3. `create_mep_placeholder` ×2 in an L, `edit_mep_network placeholder_elbow`, then `convert_mep_placeholders`: real ducts and elbow, ids listed, no placeholder left.
4. `set_mep_size` of a pipe to Ø 50 then Ø 47 (refused with a clear message); `slope_pct` 1: end moved, slope read back 1 % (−1 % if `slope_down`), `disconnected` flags an end that would have come loose.
5. `create_mep_system mechanical` with an AHU as `base_equipment` and two air terminals: `BaseEquipment` read back.
6. `edit_mep_system_type duplicate` then `set` colour `#D93611`, abbreviation, `calculation flow`: read back on the type.
7. `edit_mep_zone create` with two spaces, `remove` of one; `get_space_loads`: W, L/s, m² equal to the spaces' properties.
8. `get_routing_preferences` of a pipe type; `set_routing_preference add` of an elbow (range 15–50 mm) then `remove`: visible then absent in « Préférences de routage ».
9. `edit_mep_network connect_terminal` (air terminal on the face of a duct), `break` at mid-length (two ducts), `tap` of a duct on a main, `cap` on the open ends of a pipe then of a duct (`PlaceCapOnOpenEnds` is a method of `PlumbingUtils`: to be observed for a duct).
10. `get_mep_sections` of a calculated system: flow and pressure drop per section in L/s and Pa, critical path.

### 3. Structure

1. `create_truss` of 8000 mm on a level, then at a height off the level (horizontal plane): chords created.
2. `create_beam_system` in a 6000 × 4000 bay, `direction_edge` 0, beam type given: beams parallel to the first side.
3. `create_surface_reinforcement` `area`, `path`, `fabric_area`, `fabric_sheet` in a structural slab: each created; for `fabric_sheet`, observe whether the sheet is placed in the host (`FabricSheet.Create(doc, host, type)`), otherwise `PlaceInHost` will be needed.
4. `set_rebar_cover cover_mm 35`: type "Cover 35 mm" found or created, common cover read back; `get_rebar_details` returns it.
5. `set_rebar_visibility unobscured` in a 3D view, `presentation first_last` on a set: visible.
6. `create_structural_connection` generic beam/column, then with a type.
7. `create_analytical_element member` associated with a beam: `get_analytical_model` returns the association both ways; `panel` on a planar outline.
8. `create_structural_load point` free (without host: `InvalidElementId` to be observed), `line` on an analytical element, `area` on a panel: read back by `list_structural_loads` in kN.
9. `edit_load_cases create_nature`, `create_case`, `create_combination` 1.35 G + 1.5 Q: factors read back by `get_structural_settings`; in 2025, `state accidental` cleanly refused.
10. `create_boundary_condition point` at the end of an analytical element (end reference of its curve, to be observed) and `area` on a panel.
11. `edit_structural_framing set` (100 mm extensions, offsets), `release pinned`, `cope` by a column, `join_end` disabled, `attach` of a column to a slab then `detach`.

### 4. Summary

`get_warnings_summary` before/after with no unexpected new warning; one undo entry "Agent: <tool>" per kept write; as a dry run, no element added.

Points declared by the fragment `mep_structure`:

- [ ] create_mep_segment (M7 defect fixed in M8): on a SANDBOX copy with a duct [0,6000,2500]->[8000,6000,2500] already there, create a second duct from [8000,6000,2500] to [8000,9000,2500]: kept, connected at its start to the first one, no 'referenced object is not valid'; repeat with the same points as the first duct: kept with a warning, not an error (the end over the first duct is listed in not_connected with the reason).
- [ ] create_circuit on two receptacles with a panel: get_panel_schedule lists the circuit with its load name and rating; edit_circuit remove of the last element is refused.
- [ ] edit_circuit wires in a plan view: NewWires draws one wire run per circuit (arc or chamfer); when it draws none, the call is refused with the members visible in the view.
- [ ] create_panel_schedule without a template: the view is created and GetPanel() is the panel.
- [ ] set_mep_insulation add then set then remove on a duct and its elbow: thickness read back in mm; remove deletes the insulation only (Heimdall asks first).
- [ ] create_mep_flex from an air terminal connector to a duct end: both ends connected.
- [ ] create_mep_placeholder then convert_mep_placeholders: the placeholders are replaced by ducts with fittings and the new ids are listed.
- [ ] set_mep_size on a pipe with slope_pct 1: the end point moves, the slope parameter reads 1 %; a size outside the pipe segment's table is refused with the sizes.
- [ ] create_mep_system with base_equipment: BaseEquipment of the new system is that equipment.
- [ ] edit_mep_system_type set line_color and calculation: read back on the type.
- [ ] edit_mep_zone create with two spaces: the zone lists them; remove one.
- [ ] get_space_loads: values in W, L/s and m2 match the space properties in Revit.
- [ ] set_routing_preference add then remove an elbow rule: the type's routing preferences show it, then not.
- [ ] edit_mep_network connect_terminal (air terminal on a duct face), break at a point (two ducts), tap, cap on a pipe's open ends (and on a duct: PlaceCapOnOpenEnds is a PlumbingUtils method).
- [ ] get_mep_sections on a calculated duct system: flow and pressure loss per section in L/s and Pa.
- [ ] create_truss on a level and create_beam_system in a 6000 x 4000 bay: members created.
- [ ] create_surface_reinforcement area, path, fabric_area and fabric_sheet in a structural floor: each created, bar type and type read back.
- [ ] set_rebar_cover cover_mm 35: a cover type of 35 mm is found or created and the host's common cover reads it.
- [ ] set_rebar_visibility unobscured in a 3D view, presentation first_last on a set.
- [ ] create_structural_connection generic between a beam and a column.
- [ ] create_analytical_element member with physical: the association reads back both ways.
- [ ] create_structural_load point and line on an analytical member: kN values read back by list_structural_loads.
- [ ] edit_load_cases create_case then create_combination 1.35 G + 1.5 Q: factors read back by get_structural_settings.
- [ ] create_boundary_condition point at the end of an analytical member (end reference from AnalyticalElement.GetReference with a start/end point selector) and area on an analytical panel.
- [ ] edit_structural_framing set extensions, release pinned, cope, join_end, attach a column top to a floor and detach it.

## modelling — stairs, railings, openings, curtain walls, toposolids, shapes, extrusion roofs, model lines, reference planes, DirectShape, walls, parts and assemblies

Nothing has been run in Revit (Revit belongs to the user during the work). The API names were all checked by reflection on the Revit 2026.3 reference assembly that the solution references; what follows is **behaviour**, to run on a **SANDBOX copy** of a project that has two levels 3000 mm apart (« Niveau 1 », « Niveau 2 », French install), a straight basic wall, a curtain wall without a grid, a floor, a sloped roof, a beam and a stacked wall type with one instance. Heimdall mode: each write first as a dry run, then kept with the same arguments.

### 0. Prerequisite
1. `rift-mcp selftest --write` on the SANDBOX copy: `modelling.list_stairs_page` and `modelling.list_openings_page` are `ok`; `modelling.direct_shape_dry_run` is `ok` (volume 1.0 m³, nothing remains in the model).
2. The 22 tools answer (`list_stairs {limit: 1}` returns a page, not "tool … is not available in this build").

### 1. Stairs (`StairsEditScope`, architecture point)
1. `create_stairs {kind: straight, base_level: "Niveau 1", top_level: "Niveau 2", start_mm: [0, 0], riser_count: 18, width_mm: 1000}` **as a dry run**: the answer gives 18 risers, height 166.7 mm, one run; **after** the call, no stairs in the model (`list_stairs` total unchanged), no transaction left open (a second write goes through). This proves that the edit scope nests inside the run's transaction group and is rolled back with it.
2. The same, **kept**: a single undo entry "Agent: …"; Ctrl+Z removes it whole.
3. `kind: l_shape`, then `u_shape` (`gap_mm: 200`): two runs and a landing; `landing: automatic` expected. Measure that the second run starts on the `turn` side and that the landing is `landing_depth_mm` deep (default: the width).
4. Relative height: redo 1. with a base level at +3000 mm (Niveau 2 → Niveau 3); the stairs must **not** be offset by 3000 mm (the z of the run line is relative to the stairs' base, like the « Hauteur de base relative » parameters).
5. `kind: sketched`: one run (left/right boundaries, 18 riser lines, path) and a landing at `base_offset_mm: 1500`; Revit accepts the sketch.
6. `railings: true`: note whether the railings are created **inside** the scope (field `railings.count > 0`) or whether the warning points to `create_railing`; also note whether Revit adds railings by itself when `railings: false`.
7. A deliberate error (`first_run_risers: 17` for 18 risers): readable refusal, and the scope is rolled back (a following write goes through, no ghost stairs).

### 2. Railings
1. `create_railing {path_mm: [[0,0],[3000,0],[3000,2000]], level: "Niveau 1"}`: a railing on the level, length 5000 mm.
2. `create_railing {host: <id of the stairs>, position: stringer}`: placed on the stringer.

### 3. Openings
1. `create_opening {kind: shaft, base_level, top_level, boundary_mm: square 1000}`: the shaft cuts the floors between the two levels.
2. `kind: host` on the floor, then on the sloped roof with `perpendicular: true` and `false`: vertical or perpendicular cut.
3. `kind: wall, along_mm: 1000, width_mm: 900, height_mm: 2100` on the straight wall: opening measured 900 × 2100 at 1000 mm from the wall's origin.
4. `kind: structural, face: y` on the beam with a profile in its plane.
5. `list_openings`: all four, with host, levels (shaft) and footprint.

### 4. Curtain walls
1. `edit_curtain_grid {operation: add_grid_lines, direction: horizontal, positions_mm: [1200]}` then `vertical, [1500]` on the curtain wall **without** a grid: check that the line is indeed horizontal then vertical (the script reads the orientation and swaps U/V once if needed); `get_curtain_grid` returns `position_mm` 1200 and 1500.
2. `add_mullions` (all lines): mullions on each line.
3. `remove_segments {grid_lines: [id], near_mm: [...]}`: a single segment disappears; `add_segments` without a point restores it.
4. `set_panel_types` to a curtain wall door family: panel replaced; a pinned panel is unpinned (warning).
5. `get_curtain_grid {part: panels}`: `u_line` and `v_line` filled in (`ref` parameters of `Panel.GetRefGridLines` returned as a tuple by IronPython); if they stay `null`, note it.

### 5. Toposolid and shapes
1. `create_toposolid {level, boundary_mm: 20 m square, points_mm: 5 points including [10000, 10000, 1500]}`: the point peaks at the level's elevation + 1500 mm.
2. `edit_toposolid subdivide` (sub-region) then `excavate` by a floor: the terrain is dug out; `remove_excavation` fills it back.
3. `edit_slab_shape add_points [[x, y, 300]]` on a floor: the point is 300 mm **above** the unmodified top (semantics of `ModifySubElement`); `set_offsets` moves the nearest vertex; `add_split_lines` between two corners; `reset`; `get_slab_shape` lists them.

### 6. Extrusion roof, lines, reference planes
1. `create_extrusion_roof {level, from_mm: [0,0], to_mm: [8000,0], profile_mm: [[0,3000],[4000,5000],[8000,3000]], end_mm: 10000, name: "RP gable"}`: named reference plane created in the level's plan, two-slope roof over 10 m.
2. `create_model_lines` on a level, on "RP gable", and through three 3D points; `create_reference_plane` vertical then through a third point; a name already taken is refused.

### 7. DirectShape
1. A box, an extrusion and a closed tetrahedron (`solid: true`) in Generic Models, named: selectable, schedulable, volume returned.

### 8. Walls
1. `attach_walls {walls: [wall], target: roof, location: top}` then `detach`: height returned before/after.
2. `edit_wall_profile set` on the straight wall **without** a profile (`SketchEditScope.StartWithNewSketch` in the run's group) with a gable and an opening; as a dry run first (wall unchanged afterwards), then kept, then `reset`. If Revit refuses `StartWithNewSketch`, the message asks for a manual « Modifier le profil »: note it.
3. `create_wall_sweep` horizontal at 900 mm on the exterior side; a vertical `reveal` at 1200 mm.
4. `list_stacked_walls`: the stacked type, its members from bottom to top read on the instance; `{wall: id}` returns the member walls.

### 9. Parts and assemblies
1. `create_parts {elements: [wall]}` then `divide` by a level and a sketched line: parts listed.
2. `create_assembly {elements: [...], name: "ASM-01"}`: note whether the name applies before commit or whether the warning points to `rename_family_type`; keep.
3. `create_assembly_views {assembly, views: [3d, elevation_front, part_list], sheet: true}`: views and sheet created; on an assembly that was not kept, readable refusal.

### 10. Transaction rolled back by Revit (field-delivery audit R12, 2026-12-11; nothing run in Revit)
1. A `with tx(...)` tool whose commit causes a Revit error (e.g. `create_wall` whose curve exactly overlaps an existing wall of the same type, or an impossible join): the answer is an error "Revit rolled back the transaction 'rift: …' (status RolledBack) …" with `failure_messages` in the receipt, `outcome` not kept, `reason: revit_failure`; no receipt that announces the element anymore.
2. `create_stairs` with a run too short for the height (or an impossible landing): error "Revit rolled back the transaction 'create_stairs'" quoting the Revit message collected by `WarningsRemover.errors`; no more `AttributeError` on `stairs.GetStairsRuns()`.
3. `edit_wall_profile set` with an open or self-intersecting outline: same form of error ("'edit_wall_profile'") with Revit's message.
4. Check that `EditScope.Commit(pre)` does return `TransactionStatus` (and not `None`) in all three years: otherwise the status test raises wrongly; note it.

### 11. Level elevations and ceiling plan template (field-delivery audit R9, R10, 2026-12-11; nothing run in Revit)
1. Project whose level type is in "Survey Point" (or whose project base point is moved in Z): `list_levels` returns `elevation_mm` (value displayed by Revit) and `internal_elevation_mm` (internal coordinates: internal origin, the one of the Z of the points [x, y, z]); the two differ by the offset. `create_level {elevation_mm: <internal elevation of an existing level>}` warns "already at" and the receipt returns both values the same way.
2. Same project: `create_level {elevation_mm: 5000}` creates a level on which the Z of a point placed on it (`place_family_instance` with `level`, `create_wall` on that level) is indeed 5000; `create_room {all_enclosed: true}` and `create_room_separator` find the rooms and draw at the right Z; `place_family_instance` without a level picks the level just below the requested elevation.
3. `create_level {view_plans: true, plan_template: <floor plan template>}`: floor plan with the template, ceiling plan without a template and a warning that quotes `ceiling_template`, without error. With `ceiling_template: <ceiling plan template>`: the ceiling plan gets it. A template of another view type: warning "not valid for the …", level and plans created.

Points declared by the fragment `modelling`:

- [ ] create_stairs straight (base Level 1, top Level 2, 3000 mm apart, riser_count 18, width 1000) as a dry run: the answer gives 18 risers, riser height 166.7 mm, one run, and nothing remains in the model afterwards (the stairs edit scope is rolled back with the run's transaction group); kept: one undo entry 'Agent: ...' removes the whole stairs.
- [ ] create_stairs l_shape and u_shape: the two runs meet an automatic landing (landing: automatic), the second run starts at the landing on the turn side; the run line's z is taken relative to the stairs base (a stair whose base level is not at 0 is not shifted).
- [ ] create_stairs sketched: one run from left/right boundaries, 18 riser lines and a path, plus a landing at base_offset_mm 1500: Revit accepts the sketch, risers counted 18.
- [ ] create_stairs railings true: say whether Revit creates the railings inside the stairs edit, or the answer's warning sends to create_railing; and whether Revit adds default railings on its own (railings listed with railings false).
- [ ] create_railing on a path of 3 points on a level (height and base level right) and on a stairs host (treads and stringer).
- [ ] create_opening: shaft between two levels cuts the floors between; host opening in a floor and in a sloped roof (perpendicular true and false); wall opening 900 x 2100 at along 1000 mm; a beam opening with face y; list_openings lists all four with host and extents.
- [ ] edit_curtain_grid add_grid_lines horizontal at 1200 mm and vertical at 1500 mm on a curtain wall without grid: lines are horizontal and vertical as asked (the U/V mapping is read back, and swapped once on an empty grid); add_mullions on them; remove_segments near a point removes one segment; set_panel_types to a door panel family (pinned panels are unpinned first).
- [ ] get_curtain_grid panels: u_line and v_line come back from Panel.GetRefGridLines (ref parameters returned as a tuple in IronPython).
- [ ] create_toposolid from a boundary and 5 points (z above the level): the points' z land at level elevation + z; edit_toposolid subdivide and excavate by a floor.
- [ ] edit_slab_shape add_points [x, y, 300] on a floor: the point is 300 mm above the unmodified top (ModifySubElement offset semantics); set_offsets moves the nearest vertex; add_split_lines between two corners; get_slab_shape lists them.
- [ ] create_extrusion_roof with from_mm/to_mm and a gable profile: the reference plane is created in the level's plan, named, and the roof spans start_mm to end_mm across it.
- [ ] create_model_lines on a level, on a named reference plane and on three 3D points; create_reference_plane vertical and through a third point, name unique.
- [ ] create_direct_shape: a box, an extrusion and a closed tetrahedron mesh (solid true) in Generic Models, named; volume reported; the shape is selectable and scheduled.
- [ ] attach_walls top to a sloped roof then detach; edit_wall_profile set on a straight wall without a profile (SketchEditScope.StartWithNewSketch inside the run's group) and reset; dry run leaves the wall unchanged.
- [ ] create_wall_sweep horizontal at 900 mm, exterior, and a vertical reveal at 1200 mm; list_stacked_walls on a stacked type with one instance lists its members bottom up.
- [ ] create_parts on a wall then divide by a level and a sketched line; create_assembly (name applied before commit, or the warning), kept, then create_assembly_views 3d, elevation_front, part_list and a sheet.

## reliability — make what exists reliable

Nothing has been run in Revit (Revit and AutoCAD belong to the user during the work). Everything below is **unchecked in Revit**; what is proven outside Revit is proven by `test_m8_reliability.py` (fake add-in, real named pipe) and `ReliabilityTests.cs` (real `PipeListener`, real IronPython engine, real C# engine). To run on a SANDBOX copy of a project, with the add-in of this branch installed (no test build in the working Revit: distinct version, Revit restarted).

### 1. Cancel while waiting (`list_jobs`, `cancel_job`)

1. Heimdall mode. Call A: `run_query {script: "i = 0\nwhile True:\n    i += 1\n", timeout_s: 120}`.
2. While it runs (within 10 s), call B: `list_jobs`. Expected: `waiting` contains a line `tool: run_query`, a non-empty `job_id`, `state: running`, `age_s` growing from one call to the next; `jobs` (add-in side) contains the same `job_id`, `tool: run_query`.
3. Call C: `cancel_job {job_id}`. Expected: `cancel: requested` in under 3 s (the pipe is no longer held for 25 s by call A).
4. Expected on call A: it ends within the following 3 s, on a stop (`TIMEOUT`/`cancelled`, depending on the engine's current answer), Revit responsive.
5. Same thing with a `run_modify` that creates levels in a 30 s loop: after the cancellation, no `Agent: …` entry in the undo stack, no level created.
6. MCP client that shows progress (Claude Code): while waiting for call A, a notification of the kind `run_query: job <id> running; cancel_job <id> stops it`. To note if the client does not show it (not a blocker: `list_jobs` is enough).
7. Revit activity card: during a long job, no more `running` line every two seconds; the end of the job is shown once.

### 2. Rediscovery in the same call

1. `get_context` (without `pid`), note `target.pid`.
2. Close Revit (by the user), restart it, reopen the SANDBOX copy, wait for the RIFT ribbon.
3. `get_context` without `pid`: expected `ok: true` **on the first call**, with `rediscovered: {from_pid, to_pid, reason: TARGET_LOST}`; no more `TARGET_LOST` followed by a second call.
4. With `switch_target` pinned to the old pid: expected `TARGET_LOST` (rediscovery never moves a target chosen by the user).
5. A `run_modify` in progress when Revit is closed: expected an error, never a second run on the new instance (the history of the new instance does not contain that change).

### 3. Pipe timeouts and secret rotation

1. `rift-mcp doctor` answers as before (`health` probe capped at 10 s).
2. Rotation: send 25 badly signed frames in under a minute (test script outside Revit on the pipe name); expected a single rotation (`generation` +1 in the discovery file), the add-in log traces the hold-back; the MCP client keeps working. After 5 minutes, ten new failures rotate the secret a second time.
3. A client that connects to the pipe without sending anything is disconnected after 10 s (log: `the client stalled`); during those 10 s RIFT's calls wait then go through.

### 4. Regular expressions and other calls without a trace event

In `run_query`, Heimdall and Loki mode (ADR-052: the match timeout applies in Loki too; run points 1, 2 and 5 in both modes), `timeout_s: 60`:

1. `import re\nresult = re.match(r'^(a+)+$', 'a' * 40 + '!')` → error `RegexMatchTimeout` ("a regular expression ran longer than 5 s…") in about 5 s; Revit stays responsive.
2. `from System.Text.RegularExpressions import Regex\nresult = Regex.IsMatch('a' * 40 + '!', r'^(a+)+$')` → same error.
3. `import re\nresult = re.sub(r'\s+', ' ', 'a  b')` → `'a b'` (ordinary patterns work, with no visible cost on `audit_families`, which compiles many of them: compare its duration before and after).
4. `import time\ntime.sleep(600)` with `timeout_s: 3`, in Heimdall and in Loki (ADR-053) → `TIMEOUT` in 3 to 4 s; `cancel_job` also stops the script during the `sleep`. A call whose own job exceeds its timeout answers `TIMEOUT` with `details.job_id` and `own_job: true`, never `TARGET_BUSY`.
5. C#: `return System.Text.RegularExpressions.Regex.IsMatch("aaa", "a+");` → compilation refused "needs a match timeout"; with `TimeSpan.FromSeconds(1)` as last argument, the script runs.
6. Typed tool that compiles a pattern supplied by the assistant: `analyze_view_names {pattern: "^(a+)+$"}` on a project where a view is called `aaaa…a!` (40 a) → script error in about 5 s instead of a frozen Revit.

### 5. `rift-mcp selftest --tools`

1. On the SANDBOX copy, Heimdall or Loki mode held by the add-in: `rift-mcp selftest --tools`. Expected: one `probe` line (`n reference(s)`), then **one line per typed tool** (≈160), each `ok`, `refused`, `failed` (with the error) or `skipped` (with the reason: "the model has no link…", "changes the user's active view…").
2. Afterwards: Revit's undo stack is unchanged; `get_change_records` shows only `dry_run` receipts.
3. On a document that is not a SANDBOX copy: a single line `tools failed: needs a SANDBOX copy…`, no tool run.
4. Collect the `failed` ones: they are broken tools **or** minimal arguments to fix in `SELFTEST_ARGS` (`server/src/rift_mcp/selftest_tools.py`). The arguments that cannot be checked outside Revit, to confirm here: family template `Metric Generic Model` (name depending on the installed language), `set_material_assets {thermal: {conductivity}}`, `create_rebar` on the first floor (must be a concrete host), `create_dimension` on the first two walls (parallel or not), `create_mep_fitting` on the first two ducts.
5. `rift-mcp selftest --tools --only create_wall,list_levels`: two tool lines only.

### 6. The working mode only changes through the lease holder (audit R7)

Revit just opened (no mode held, ribbon `mode` button on "no mode"), two MCP clients on the same Revit: A (the assistant) and B (a second client, server started with a retained Loki mode, or a read-only `rift-mcp`).

1. A makes a write (dry run of a `create_text_note`) without having called `choose_mode`: `MODE_REQUIRED` on the server side, nothing changes in Revit.
2. B makes a read (`get_context`, `list_levels`) declaring Loki: the read goes through, the ribbon stays on "no mode", B's `get_context` shows `mode: null`; the add-in log traces no mode change.
3. A calls `choose_mode heimdall`: ribbon on Heimdall ("set by" A's name). B reads again in Loki: the read goes through, the ribbon stays Heimdall; a write by B answers `LEASE_HELD`, and so does a `choose_mode loki` by B.
4. A, its server restarted with its retained mode after a Revit restart: its first write (dry run) sets the mode on the add-in; its reads before that write do not set it.

### 7. Heimdall asks before keeping assistant code that deletes (audit R8, ADR-051)

On a SANDBOX copy, Heimdall mode:

1. `run_modify` that deletes two detail lines (`doc.Delete(...)`), as a dry run: receipt `deleted: 2`. The same call with `dry_run: false`: client form ("… deletes or cannot be undone from Revit. Go ahead? Dry run: 0 added, 0 modified, 2 deleted. First deleted ids: …") or `CONFIRM_IN_CHAT` with a token; the ids quoted are indeed those of the two lines; nothing is kept before `confirm_change`. After consent: kept, one undo entry `Agent: …`.
2. A `run_modify` that only renames (receipt `deleted: 0`) is kept after its dry run without a question. Same test with a baked command (`run_baked_tool`) that deletes: the guard asks.
3. `edit_curtain_grid {operation: remove_segments}`: asks for consent; `add_grid_lines`: kept without a question.
4. Typed tools whose receipt counts deletions caused by Revit, **without** an expected question: `edit_wall_profile` (old sketch lines), `change_element_type` on a curtain wall, `set_mep_size` / `connect_mep_elements` (fittings replaced), `edit_family` reloading a family; alone or in a `batch`. Flag any typed tool that deletes the user's elements without saying so by its name or its arguments: it must go into `DELETES` or `REMOVING_ARGUMENTS`.
5. Loki mode: the same `run_modify` is kept on the first request, without a question.

### 8. The interface never brings Revit down (audit R23, R24)

1. Leave the Status window and the activity window open for an hour during normal work: Revit reports no exception, the window updates; the add-in log contains no `ui: ... refresh failed` line, or at most an isolated one.
2. Toggle pause / resume then Heimdall / Loki about twenty times in a row (ribbon and chat): the three LEDs and the mode button's image follow every time, no `ribbon: toggle LEDs failed` line.
3. Switch Revit from the light theme to the dark theme and back, windows open: LEDs, ribbon icons and windows follow, with no failing `ui:` or `ribbon:` line.
4. If `ui: ... refresh failed (n in a row)` lines appear, the window refreshes more slowly (up to 30 s) but Revit stays up, and the normal pace comes back as soon as the cause disappears; note the cause given in the line.

Points declared by the fragment `reliability`:

- [ ] cancel_job while a call waits: run_query `while True: pass` with timeout_s 120; while it runs, list_jobs (another call) shows the job (tool run_query, state running, age growing); cancel_job with its job_id answers cancel requested and the first call ends within 3 s with outcome cancelled.
- [ ] A long run_modify (a 30 s loop that creates levels) cancelled by cancel_job: the answer says cancelled, no 'Agent: ...' undo entry appears, no created level stays.
- [ ] Rediscovery: get_context once, close and restart Revit (same document), wait for the RIFT ribbon, call get_context without pid: ok at the first call, with rediscovered {from_pid, to_pid}; no TARGET_LOST.
- [ ] A catastrophic regular expression in a Heimdall run_query, `import re; result = re.match(r'^(a+)+$', 'a' * 40 + '!')` with timeout_s 60: error RegexMatchTimeout after about 5 s, Revit stays responsive; the same with System.Text.RegularExpressions.Regex.IsMatch.
- [ ] Activity card: during a long job it no longer shows a 'running' line every two seconds (quiet polls are not reported).
- [ ] rift-mcp selftest --tools on a SANDBOX copy: every typed tool appears once as ok, refused, failed or skipped; afterwards Revit's undo list is unchanged and RIFT's history holds dry-run receipts only.

## see — see Revit, read and answer a modal dialog box

Nothing has been run in Revit (Revit belongs to the user during the work): everything below is **unchecked**. Checked outside Revit: pure decisions (`DialogInspectorTests`, `CaptureMathTests`), routing on the pipe thread while a task does not start (`DialogInspectorTests.Dialog_tools_answer_on_the_pipe_thread…`), server-side tools (`test_m8_see.py`). Revit API names checked in the 2026.3 reference documentation (`ImageExportOptions.FitDirection`, `FitDirectionType`, `View.CropBox`, `BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP`, `WorksharingUtils.GetCheckoutStatus`, `UIApplication.DialogBoxShowing`, `TaskDialogShowingEventArgs.Message`, `MessageBoxShowingEventArgs.Message`). To run on a SANDBOX copy of a project, with the installed build containing the slice:

### capture_view
1. `rift-mcp selftest`: `see.capture_active_view` is `ok` ("256xN px of <view>") and `see.dialog_read` is `ok` ("no dialog").
2. `capture_view` with no argument on a floor plan: the image received shows the active view as on screen (the view's visual style), long side 1568 px (`width` or `height`), `bytes` < 655 360, `downscaled` false for a line-drawing plan. Revit's Undo list has not changed; `%TEMP%` contains no `rift-capture-*` folder.
3. Same call on a 3D view, shaded then realistic, and on an A0 sheet: the image arrives (no `PAYLOAD_TOO_LARGE`); if `downscaled` is true, `bytes` stays < 655 360. Note the duration.
4. `capture_view {view: "<sheet number>"}` and `{view: <id>}`: the right sheet; `{view: "nonexistent"}`: a readable `BAD_REQUEST`.
5. `capture_view {elements: [<id of a wall>], margin_mm: 1000}` on a plan that has a scope box and a visible crop region: the image is cropped around the wall (1 m margin). **Point to check first**: does `Document.ExportImage` accept being called inside an open transaction, and does the image reflect the crop region changed before the rollback? If Revit refuses (`EXPORT_FAILED` with "Exporting is not allowed…"), note the message: capture by region will have to work differently (cropping the image). After the call: crop region, crop region visibility and the view's "Zone de définition" parameter (French install) identical to before; Undo list unchanged.
6. `capture_view {region_mm: [[0, 0], [10000, 8000]]}` on a plan: the region matches the project's internal coordinates (check with a dimension).
7. Same region on a section: readable refusal if the region is seen edge-on ("flat in this view"); 3D region `[[0,0,0],[10000,0,3000]]` accepted on a section parallel to X.
8. Workshared model: a view borrowed by another user → refusal "borrowed by another user"; a free view → capture done **and** the view is no longer borrowed by us after the call (Worksets dialog / « Afficher l'historique »). To check: a rolled-back transaction keeps no borrowing.
9. Perspective view, schedule, legend: clear refusal for a region; the whole view exports (or an explicit `EXPORT_FAILED` for a schedule).

### get_dialog / answer_dialog (modal box)
10. Open a Revit modal box by hand (e.g. Gérer > Paramètres du projet, or a warning « Les éléments se chevauchent » by drawing two overlapping walls) then call `get_context`: `REVIT_BUSY` with the title. `get_dialog` answers **without waiting** (< 5 s): `open: true`, `title`, `message`, `buttons` with `answerable`, `kind`, `reader` (`uia` expected; note if `win32` or `none`), `revit_window` (does the caption of the main window contain the document's title? otherwise `answer_dialog` will refuse with `DOCUMENT_MISMATCH`: note the exact caption).
11. For each kind, note what `get_dialog` reads: Revit's yellow warning (buttons « OK », « Supprimer les éléments », « Annuler »), Revit's `TaskDialog` (command links), Windows box (`MessageBox`), Revit WPF box, « Enregistrer sous » dialog (must come out as `file_dialog`), « Enregistrer les modifications ? » prompt when closing a modified family (must come out as `save_prompt`), box with an input field (e.g. rename: `form`). (Quoted labels are those of a French install.)
12. Heimdall: `answer_dialog {button: "OK", dialog_key, expected_document}` → form or `CONFIRM_IN_CHAT`; after the yes, the button is pressed, the box closes (`closed: true`) and `get_context` no longer answers `REVIT_BUSY`. The add-in log carries "dialog answered: OK in "<title>"".
13. Loki: same call pressed at once. With no mode chosen: `MODE_REQUIRED`.
14. Refusals without pressing anything: `dialog_key` of a previous box (`DIALOG_CHANGED`), « Enregistrer » in « Enregistrer sous » (`DIALOG_REFUSED`), « OK » in a box with an input field (`DIALOG_REFUSED`), « Non » to a save prompt without `confirm_button` (`DIALOG_REFUSED`), then with `confirm_button: "Non"`: pressed.
15. `dialog_id`: the recorder is armed when the add-in starts (M8 integration; add-in log: "dialog events recorded (DialogBoxShowing) at start-up"). Without any prior `capture_view`, trigger a warning: `get_dialog` gives `dialog_id` and `id_source: DialogBoxShowing`; note the identifiers seen (e.g. `TaskDialog_…`). `dialog_id_note` appears only if arming failed (log: "dialog events unavailable").
16. Robustness: call `get_dialog` during a long computation with no box (regeneration of a large model): quick answer, `open: false` or Revit's progress window (note which), Revit undisturbed. Check that no other application (AutoCAD open alongside) is touched: only the windows of the Revit process are read.

Points declared by the fragment `see`:

- [ ] capture_view on a floor plan, a 3D view and a sheet: the image shows what Revit shows, its long side is 1568 px by default, the undo list is unchanged and no file is left in %TEMP% (rift-capture-*).
- [ ] capture_view with elements=[a wall id] margin_mm 1000 on a plan with a scope box: the image is cropped around the wall, and afterwards the view's crop region, crop visibility and scope box are as before (nothing in the undo list).
- [ ] With a Revit warning dialog open, get_dialog answers within 5 s with its title, message and buttons (reader uia or win32), and answer_dialog presses the chosen button: the dialog closes and the next call no longer answers REVIT_BUSY.
- [ ] In Heimdall, answer_dialog asks first (form or CONFIRM_IN_CHAT); a Save As dialog is only cancelled; a 'save changes?' prompt is refused without confirm_button.

## settings_schedules_worksharing_documents — schedules, project settings and standards, worksharing, document files

Nothing has been run in Revit (Revit belongs to the user during the work). The API names of the scripts were checked by reflection on the Revit 2026.3 reference assembly; the C# code compiles against it. To run on a **SANDBOX copy** of a project (and, for worksharing, on a SANDBOX central/local pair created for the test), in Heimdall then in Loki. Never print to a real printer during the acceptance run: `print_sheets` is run towards a PDF printer with `to_file`.

1. `rift-mcp selftest`: lines `settings_schedules_worksharing_documents.project_units` and `.worksharing_state` at `ok`.
2. Read: `get_project_standards` for each of the 14 `kind`s answers a page; compare `units`, `line_styles`, `object_styles`, `fill_patterns` (grids in mm of a known `.pat` pattern) with Revit's dialog boxes; `line_weights` answers the numbers used and the note on the unexposed table.
3. Schedules: keys (Rooms, `key_parameter`), material takeoff (Walls), sheet list, view list, note block, keynote legend; revision schedule in a title block opened in the background. `edit_key_schedule`: one row added per key, `Key Name` filled in, then `assign` on two rooms whose values follow the key. **API point to confirm**: `TableSectionData.InsertRow(LastRowNumber + 1)` on the body section of a key schedule does create the row element, owned by the view (`OwnerViewId`).
4. `add_schedule_calculated_field`: percentage of Area by Level, combined parameter Number + Name; `kind formula` refused without changing anything. `set_schedule_appearance`: grand totals with title and count, grouped headers (header row = last row of the header section: to confirm), bold red style of a column, also visible on the sheet. `remove_schedule_field` asks for consent in Heimdall. `duplicate_schedule`. `split_schedule segments 3` then placement of segment 1 on another sheet.
5. Settings: line style (weight 3, red, pattern), line pattern, fill patterns (lines, crosshatch, grids), object styles (cut weight, new subcategory), units (Length in m to 0.01, decimal comma), text and dimension types (is `DIM_LEADER_ARROWHEAD` indeed « Marque de cote » (French install)? read the name returned in `changed`), location (true north 30°, new named site, latitude/longitude), starting view, phase filter, global parameter (creation, value 3000 mm, formula, labelled dimension, associated wall parameter).
6. `transfer_standards` between two open projects: dry run (copy/skip/rename list), then keep; view templates, filters, text types, drafting view with its content. Check: the source document is not modified (nothing to save); `rename` leaves the destination document its own element under its name; do line styles go through `CopyElements` of their `GraphicsStyle` (otherwise note it); do legends copy between documents.
7. Worksharing (SANDBOX pair): `enable_worksharing` asks for consent, creates two worksets; `save_document_as as_central` writes the central; `edit_worksets` (creation, renaming, default visibility, hidden in a view; Revit's undo removes them); `set_active_workset` (status bar); `worksharing_operation` borrow (owner seen by `get_worksharing_info`), relinquish, sync with comment and compact, reload_latest. `AGENT_CONFLICT` refusal when another agent extension is loaded.
8. Documents: `new_document` with a template and without (metric) — file written, closed, reopened and shown; refused on an existing file. `save_document_as` (compact, `max_backups 1`), overwrite only with `overwrite` and consent. `open_document_with_options` detached keeping worksets, audit, `worksets these`. `get_file_info` on a file from an earlier version without opening it.
9. `print_sheets` to a virtual PDF printer (with or without `to_file`): clear refusal that points to `export_pdf`, nothing is printed, the session's printer is restored (run in Revit 2026: such a printer ignores the file name and opens a Windows window); unreachable printer: an error, not a receipt.

Points declared by the fragment `settings_schedules_worksharing_documents`:

- [ ] get_project_standards: every kind answers a page on a project; units match Manage > Project Units; line_styles match Manage > Additional Settings > Line Styles (weight, colour, pattern); fill_patterns grids in mm match a known .pat pattern.
- [ ] create_special_schedule: key (Rooms) with key_parameter, material_takeoff (Walls), sheet_list, view_list, note_block (a generic annotation family), keynote_legend; revision_schedule inside a title block family opened in the background.
- [ ] edit_key_schedule add_rows adds exactly one row per key (InsertRow on the body section at LastRowNumber + 1), its Key Name is set; assign gives rooms the key and their keyed values follow.
- [ ] add_schedule_calculated_field: combined of Number and Name with a separator (no trailing separator); kinds formula and percentage are refused before anything changes.
- [ ] set_schedule_appearance: grand totals with count and title; group_headers groups the two columns' headers (header section last row); a field style in bold red shows in the schedule and on the sheet.
- [ ] remove_schedule_field asks in Heimdall (CONFIRM_IN_CHAT), removes the column and its sorting; duplicate_schedule copies fields, sorting and filters.
- [ ] split_schedule segments 3, then place segment 1 on another sheet: segments listed with their heights in mm; ScheduleSheetInstance.Create with a segment index.
- [ ] set_line_style creates a style under Lines (weight 3, red, Dash) visible in Line Styles; create_line_pattern and create_fill_pattern (lines, crosshatch, grids from a .pat line) appear in their dialogs with the lengths given (drafting on paper, model real size).
- [ ] set_object_style: Walls cut weight and a new subcategory of Doors, as Object Styles shows; set_project_units Length in m with 0.01 and the symbol; decimal comma.
- [ ] set_annotation_type: text type duplicated, font, 2.5 mm, bold, colour; the dimension 'tick mark' is DIM_LEADER_ARROWHEAD (check the parameter label reported); units format of a dimension type in cm.
- [ ] set_project_location: angle to true north 30 deg on a new named site; latitude and longitude show in Manage > Location; set_starting_view and set_phase_filter (Phase Filters dialog).
- [ ] set_global_parameter: Length created, value 3000 mm, formula, labels a dimension, a wall parameter associated follows the value.
- [ ] transfer_standards between two open projects: dry run lists copy/skip/rename; kept, view templates, filters, text types and a drafting view with its content arrive; rename keeps the destination's name on its own element; the source document shows no change (not modified, nothing to save); check whether line styles copy (GraphicsStyle ids).
- [ ] edit_worksets on a workshared copy: create two, rename, default visibility off, hidden in one view; Revit's undo removes them.
- [ ] enable_worksharing on a SANDBOX copy: asks in Heimdall, two worksets exist, then save_document_as as_central writes a central model.
- [ ] worksharing_operation on a central/local pair: borrow elements and a workset (owner shown by get_worksharing_info), relinquish, sync with comment and compact, reload_latest.
- [ ] set_active_workset changes the active workset shown in the status bar; refused for a closed workset.
- [ ] new_document with a template and with none (metric): the file is written, closed, then opened and shown; refused over an existing file.
- [ ] save_document_as with compact and max_backups 1, and over an existing file only with overwrite after agreement.
- [ ] open_document_with_options: detach preserve_worksets, audit, worksets these; the document opens detached with only those worksets open.
- [ ] get_file_info on a central model of an older version: version, central path, worksets, without opening it.
- [ ] print_sheets to a virtual PDF printer (to_file or not) is refused with a pointer to export_pdf, nothing is printed and the session printer is back as it was; an unreachable printer answers an error. Never on a real printer in tests.

## years — RIFT for Revit 2025, 2026 and 2027

Nothing has been run in Revit (Revit belongs to the user during the work; only Revit 2026 is installed on the maintainer's machine). What is proven outside Revit: `Release R25` and `Release R26` build without warnings or errors and are staged in `addin/dist/2025` and `addin/dist/2026` with their `SHA256SUMS.txt`; the C# code of `Rift.Revit` and `Rift.Addin` compiles without errors or warnings against the 2027 API and the .NET 10 reference assemblies (Roslyn check outside the SDK, the .NET 10 SDK not being installed); `ScriptApiYearsTests` passes on the embedded scripts; `install.ps1` puts each year in its own folder on temporary folders.

To check, year by year, on a SANDBOX copy of a project:

### Revit 2026 (non-regression)

1. `dotnet build addin/rift.sln -c "Release R26"`, Revit closed, `pwsh -File install.ps1 -Years 2026`: the `NORN` / `RIFT` ribbon appears, `get_context` answers `version: 2026`.
2. `rift-mcp selftest` then `rift-mcp selftest --write` on the SANDBOX copy: same results as before the wave (no line newly failing).
3. `create_rebar` on a concrete column or beam (straight shape, `layout: single`), as a dry run then kept: the bar is created as before (`RebarHookOrientation` path unchanged in 2026).

### Revit 2025 (machine where Revit 2025 is installed)

4. `pwsh -File setup.ps1 -CheckOnly -Year 2025`: every check passes ("Revit 2025 installed (Release R25)", SDK 8.0.400 or later).
5. `pwsh -File setup.ps1 -Year 2025` (Revit closed): `%APPDATA%\Autodesk\Revit\Addins\2025\rift.addin` and `rift\SHA256SUMS.txt` present; Revit 2025 starts, "Always Load" once, the `RIFT` panel appears.
6. `rift-mcp doctor`: the instance carries `"revit": "2025"`; `get_context` answers `version: 2025`.
7. `rift-mcp selftest` then `--write` on a SANDBOX copy: count the `ok`, `skip` and `fail` lines; any failing line that passes in 2026 is an API difference to note here with the message.
8. `run_query` with `result = doc.Application.VersionNumber`: `"2025"`; `list_view_templates`, `list_sheets`, `audit_template` preset `all`: complete answers (no `AttributeError` in the run log).
9. `create_rebar` (straight shape): `RebarHookOrientation` path (2025 does not have `BarTerminationsData`), bar created.

### Revit 2027 (machine where Revit 2027 and the .NET 10 SDK are installed)

10. `dotnet --list-sdks` shows an SDK 10; `dotnet build addin/rift.sln -c "Release R27"`: 0 warnings, 0 errors (the SDK 10 analysis rules are pinned to the 8.0 set; if a new IDE rule breaks the build, note it here).
11. `dotnet test addin/tests/Rift.Tests -c "Release R27"`: the tests run under .NET 10 (IronPython 3.4.2 engine included); note the total and the failures.
12. `pwsh -File setup.ps1 -Year 2027` (Revit closed) then start Revit 2027: the `RIFT` panel appears, the activity card and the Status window open (WPF under .NET 10), `get_context` answers `version: 2027`.
13. `rift-mcp selftest` then `--write` on a SANDBOX copy: as in point 7.
14. `create_rebar` (straight shape and stirrup): `BarTerminationsData` path (no hook); check that the bar has the default terminations and the right orientation.
15. A C# script (`run_query` `language: csharp`): it compiles in memory under .NET 10 (embedded Roslyn 4.8) and answers.
