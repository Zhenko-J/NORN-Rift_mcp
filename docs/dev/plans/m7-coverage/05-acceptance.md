# Acceptance in Revit — M7 (to run)

Status as of 2026-11-05: **nothing has been run in Revit yet** (Revit closed during the work). The code is verified outside Revit: build, 1,833 xUnit tests (including `TypedToolConventionTests` on every M7 script), 336 server tests (including `test_m7.py`). The acceptance is run on a SANDBOX copy of a template, in the mode chosen by the user, with the selftest first.

## First pass in Revit (2026-11-05, add-in `4e64932`)

Revit 2026.3, Heimdall, SANDBOX copy never saved; `rift-mcp selftest --write`: 26 ok, 3 skipped by design (including `paginated_read` and `model_create_dry_run` ok). `tools/prototypes/model_recette.py` (each action dry-run then kept, read back by a read tool): **21 steps out of 24 ok in 30 s**.

| Step | Result |
|---|---|
| Levels, grids, walls | 2 levels and their plans, 4 grids, 4 walls of exactly 8000 / 5000 mm |
| Floor, ceiling | floor of 40.00 m² (outline on grids), ceiling at 2700 mm |
| Door, window | placed in their host walls (hosted types) |
| Rooms | separator, manual room, automatic room: 18.72 m² and 18.72 m² |
| Tags, text | rooms tagged, door tagged, 0 empty tags; note placed |
| Section, 3D, sheet, revision | created; sheet with 2 viewports; revision assigned (before/after returned) |
| Phase, group, selection, material | done, before/after returned; colour read back [217, 54, 17] |
| Measurements | distance between facing walls: exactly 4800 mm |
| Clashes | a duct crossing two walls: 2 clashes, depth 200 mm; two crossing walls are not a clash (Revit joins them) |
| Pin, join | done |
| Link | linked, 3 levels read in the link, unloaded; on the next pass reloaded then unloaded |
| Structure, MEP | column, 8000 mm beam, 300 × 200 duct, Ø50 pipe |
| Pagination, survey | disjoint pages; `survey` complete in 0.14 s (joins, dimensions) |

Defects found and fixed in the code (**not yet reinstalled**: Revit must be closed):
- `create_dimension`: `DimensionStyleType` has no `Aligned` member in Revit 2026; an aligned dimension has the `Linear` style, a linear dimension `LinearFixed`.
- `export_views` DWF / DWFx: Revit requires a modifiable document; the export now runs in a transaction that is always rolled back (as for IFC).

To pick up again:
- `create_mep_segment` fails ("The referenced object is not valid") when another duct already exists in the model; to reproduce after reinstallation.
- Warnings: 0 → 2 after the acceptance run (MEP systems without equipment: flow direction cannot be computed); expected for bare networks, to be excluded from the "zero warnings" criterion or avoided by connecting the networks.

## Points marked "to check in Revit" in the scripts (43)

| Tool | Line | To check |
|---|---|---|
| `arrange_viewports` | 47 | whether GetBoxOutline already includes the viewport title; the union covers both cases |
| `create_beam` | 21 | Z_JUSTIFICATION integer values (0 top, 1 center, 2 origin, 3 bottom, as the ZJustification enum) |
| `create_beam` | 43 | FamilyInstance.StructuralUsage setter for girder, joist, purlin and other |
| `create_callout` | 20 | CreateCallout in a section or elevation takes model points lying in the parent's plane |
| `create_ceiling` | 29 | Ceiling.Create takes the openings as inner loops of the same list, as Floor.Create does |
| `create_column` | 89 | NewFamilyInstance(Curve, symbol, level, StructuralType.Column) builds a slanted column |
| `create_dimension` | 135 | a wall's location line comes back as a referenceable Line in its non-visible view geometry |
| `create_dimension` | 184 | a grid's axis reference comes from its view geometry (Grid.Curve.Reference is None) |
| `create_foundation` | 131 | the footing keeps the Z of the point given (column base or at_mm z) rather than the level |
| `create_mep_fitting` | 95 | whether NewElbowFitting/NewTeeFitting accept segments whose ends do not meet (trim/extend) |
| `create_mep_segment` | 134 | a pipe connector's radius gives the nominal diameter the pipe size table expects |
| `create_rebar` | 182 | closed stirrup (StirrupTie, 4 lines) accepted without hooks by the 2026 overload |
| `create_rebar` | 186 | CreateFromRebarShape fits the shape in the box origin + x_vec, y_vec |
| `create_revision` | 53 | an invalid RevisionNumberingSequenceId gives a revision without number. |
| `create_roof` | 76 | NewFootPrintRoof returns (roof, ModelCurveArray) in IronPython; GetProfiles is the fallback |
| `create_roof` | 94 | SlopeAngle takes the slope as rise over run (tangent), not an angle |
| `create_room` | 95 | the room topology gives the circuits of spaces too (space separators aside) |
| `create_room` | 120 | the phase NewRoom(Level, UV) gives the room, and whether ROOM_PHASE can be set |
| `create_sheet_set` | 48 | PrintRange Select before ViewSheetSetting, then SaveAs (new) or Save (replace) inside the transaction |
| `create_view` | 87 | BasisZ = BasisX x BasisY makes the section look to the left of from->to (cut plane at Z=0, depth towards -Z) |
| `create_view` | 95 | marker index of each direction (the view direction is checked after creation and the index corrected) |
| `create_wall` | 57 | changing the location line keeps the wall in place, so the curve is set again on the points |
| `duplicate_sheet` | 136 | ScheduleSheetInstance.Point is the point Create expects (the schedule's top left corner) |
| `find_mep_disconnects` | 82 | electrical connectors of circuited fixtures may report IsConnected False (circuits are logical) |
| `get_project_coordinates` | 50 | direction of ProjectLocation.GetTotalTransform; settled here on the base point's Position/SharedPosition. |
| `get_schedule_data` | 47 | AsValueString matches the schedule's cell formatting on usual length/text fields |
| `get_schedule_definition` | 21 | ScheduleField.GetFormula() returns the formula text (column headings) in 2026 |
| `hide_elements` | 65 | the temporary hide/isolate is set inside the transaction and survives (or not) a dry run |
| `import_cad` | 20 | ImportPlacement.Site is the 'project base point' placement in 2026 |
| `import_cad` | 40 | doc.Link / doc.Import return the tuple (ok, element id) in IronPython 3.4 |
| `list_rooms` | 27 | BuiltInFailures.RoomFailures.RoomsInSameRegionRooms is the 'multiple rooms in one region' warning |
| `measure_distance` | 133 | Curve.ComputeClosestPoints (2023+) out list returned as the call's value in IronPython |
| `place_family_instance` | 84 | a ceiling- or floor-hosted family placed by (point, symbol, host, structural type) |
| `place_family_instance` | 123 | a work-plane-based family without host placed by (point, symbol, level) lands on the level |
| `set_element_keynote` | 65 | an empty string clears the keynote (no 'unknown key' left behind) |
| `set_material_assets` | 140 | PropertySetElement.Duplicate(doc, name) then SetThermalAsset/SetStructuralAsset on the copy |
| `set_material_properties` | 11 | the built-in parameters that carry a material's Comments and Keywords (first one found is used) |
| `set_mep_system` | 117 | ElectricalSystem.AddToCircuit(ElementSet) returns False when an element does not fit |
| `set_project_base_point` | 64 | direction of ProjectLocation.GetTotalTransform; settled on the base point's Position/SharedPosition. |
| `set_project_base_point` | 98 | BasePoint.Clipped is writable from the API (2021+). |
| `set_project_base_point` | 104 | SetProjectPosition at the base point gives these E/W, N/S, elevation and angle on the point. |
| `set_structural_load` | 99 | the 2026 setters of ForceVector/MomentVector (point), ForceVector1/2 and MomentVector1/2 (line), |
| `transform_elements` | 108 | a copy in place (zero translation) then rotated, in one transaction |

## Points from gates 2 and 3 to check

| # | Point | Where |
|---|---|---|
| 1 | `RevitLinkType.Create` + `RevitLinkInstance.Create` in a transaction (SDK example); `Reload` / `Unload` outside a transaction | `LinkOp` |
| 2 | `IsolateElementsTemporary` in a transaction | `hide_elements` |
| 3 | Orientation of the section box (`BasisZ`) | `create_view` |
| 4 | Room count before creation and `max_created` | `create_room` |
| 5 | Rebar without hooks, closed stirrups | `create_rebar` |
| 6 | DWF, DWFx, DGN, FBX with the default options | `export.views` |
| 7 | Format of the shared parameter file (`DATATYPE` as ForgeTypeId) read back by Revit | `export_shared_parameters` |
| 8 | `ViewSheetSetting.Save` / `SaveAs` in a transaction | `create_sheet_set` |
| 9 | Heimdall approval threshold on a real mass creation (`tag_elements` on a large level) | server |

## Acceptance scenario (note D § 3): `tools/prototypes/model_recette.py`

Same skeleton as `family_recette.py`: optional `RIFT_PID`, active document of class `sandbox` required (otherwise exit code 2), Heimdall (`ModeState(mode=HEIMDALL, chosen_by="recette")`), two passes — **dry** (everything with `dry_run True`, nothing remains) then **`--keep`** (each step dry-run then kept with the same arguments, as Heimdall requires) —, a JSON output, exit code 0 if all `checks` are true. Variables: `RIFT_OTHER` = absolute path of a **second** SANDBOX copy (`.rvt`) for the link; temporary folder `rift-model-recette-<stamp>` created and removed by the acceptance script itself at the end (it only contains its own files). Every write step carries `expected_document = <title>`. Verification reads go through a typed read tool; `run_query` is only used for a measurement the tools do not return (marked *RQ*).

Reference geometry (all in mm, origin at the project base point): levels `RIFT L0` (0) and `RIFT L1` (3000); grids A (x = 0), B (x = 8000), 1 (y = 0), 2 (y = 5000); four 200 mm thick walls on the grid lines, height 3000; hence an interior of 7800 × 4800. Expected values are expressed as formulas, and the tolerance is **±0.5 mm** for a length, **±0.01 m²** for an area.

| # | Step | Tool (provisional) | Arguments | Measurable assertion (read back by) | Dry | After `--keep` |
|---|---|---|---|---|---|---|
| 0 | Baseline | `get_warnings_summary`, `list_levels`, `survey`-stats (`analyze_model_statistics`) | — | store `warnings_before`, `levels_before`, `counts_before` per category | — | — |
| 1 | Two levels | `create_level` ×2 | `{name: "RIFT L0", elevation_mm: 0}`, `{name: "RIFT L1", elevation_mm: 3000, create_plan: true}` | `list_levels` contains both names, `elevation_mm` = 0 and 3000; a floor plan `RIFT L1` exists (`list_views`); `changes.added >= 1` per call | `list_levels` identical to `levels_before` | 2 "Agent: create_level" entries; replaying `create_level {name: "RIFT L0"}` ⇒ `ValueError` whose message contains `RIFT L0` and `exists` |
| 2 | Four grids | `create_grid` ×4 | `{name, start_mm: [x0,y0], end_mm: [x1,y1]}`: A (0,-1000)→(0,6000), B (8000,…), 1 (-1000,0)→(9000,0), 2 (…,5000) | `find_elements {category: "Grids"}` returns 4 names A, B, 1, 2; *RQ*: `Curve.Length` of A = 7000 ±0.5 | 0 grids | 4 entries |
| 3 | Four walls | `create_wall` ×4 (or a `batch` of 4) | `{start_mm, end_mm, level: "RIFT L0", height_mm: 3000, type: <first basic type>, structural: false}` on the rectangle A1→B1→B2→A2 | result `length_mm` = 8000 / 5000 ±0.5; `get_element` of each wall: `Length` parameter = same; `find_elements {category: "Walls", view: "RIFT L0"}` total = 4 | `counts_before["Walls"]` unchanged | `batch` ⇒ 1 entry "Agent: batch: create_wall ×4"; 4 separate calls ⇒ 4 entries |
| 4 | One floor | `create_floor` | `{level: "RIFT L0", outline_mm: [[0,0],[8000,0],[8000,5000],[0,5000]], type: <first type>}` | `get_element_parameters`: `Area` = 40.00 m² ±0.01 (outline on grids); `changes.added >= 1` | 0 floors | 1 entry |
| 5 | One ceiling | `create_ceiling` | `{level: "RIFT L0", outline_mm: <same>, height_offset_mm: 2700, type: <first>}` | `Area` = 40.00 ±0.01; `Height Offset From Level` = 2700 | 0 ceilings | 1 entry; *to check in Revit*: `Ceiling.Create` (2022+) requires a ceiling type that is not "automatic compound" |
| 6 | Two doors | `place_instance` ×2 (point in a host) | `{family_type: <first door type>, at_mm: [2000,0,0], host: <wall 1>, level: "RIFT L0"}` and `[6000,0,0]` | `get_family_instances` of the type: total +2; `get_element`: `host_id` = wall 1; `Sill Height` = 0 | 0 doors | 2 entries |
| 7 | One window | `place_instance` | `{family_type: <first window type>, at_mm: [8000,2500,0], host: <wall 2>, sill_height_mm: 900}` | `Sill Height` = 900 ±0.5; host = wall 2 | 0 windows | 1 entry |
| 8 | Room separators | `create_room_separator` ×2 | `{view: "RIFT L0", start_mm: [4000,0], end_mm: [4000,5000]}` and `[4000,2500]→[8000,2500]` | `find_elements {category: "<Room Separation Lines>"}` total = 2 | 0 | 2 entries |
| 9 | Manual room | `create_room` | `{level: "RIFT L0", at_mm: [6000,1250], name: "RIFT manual", number: "R-3"}` | `list_rooms`: `Area` = (3900 × 2400)/10⁶ = 9.36 m² ±0.01; `name`, `number` read back | 0 rooms | 1 entry |
| 10 | Automatic rooms | `auto_create_rooms` | `{level: "RIFT L0", limit_listed: 50}` | result `created` = 2, `skipped_existing` = 1, `listed` = 2 ids; `list_rooms {level}` total = 3; areas 18.72 (3900 × 4800) and 9.36 | 0 | 1 entry |
| 11 | Room tags | `tag_all` | `{category: "Rooms", view: "RIFT L0", limit_listed: 50}` | `created` = 3; `find_untagged_elements {category: "Rooms", view}` = 0 | 0 tags | 1 entry |
| 12 | Door tags | `tag_elements` | `{element_ids: [door 1, door 2], view: "RIFT L0"}` | `created` = 2; `find_untagged_elements {category: "Doors"}` = 0; *RQ*: `TagText` of each tag not empty | 0 | 1 entry |
| 13 | Facade dimensions | `create_dimensions` ×2 | `{view: "RIFT L0", references: ["grid:A", "grid:B"], offset_mm: -1500}` and `["grid:1","grid:2"]` | result `value_mm` = 8000 and 5000 ±0.5; `find_elements {category: "Dimensions", view}` total = 2 | 0 dimensions | 2 entries |
| 14 | Text | `create_text_note` | `{view: "RIFT L0", at_mm: [4000,-2500], text: "RIFT recette <stamp>", type: <first type>}` | `get_view_elements {view, category: "Text Notes"}` contains an element whose `name`/`text` = the exact string | 0 | 1 entry |
| 15 | Plan, section, 3D | `create_view` ×3 | `{kind: "plan", level: "RIFT L1", name: "RIFT L1 plan"}`, `{kind: "section", from_mm: [-1000,2500], to_mm: [9000,2500], depth_mm: 3000, name: "RIFT section"}`, `{kind: "3d", name: "RIFT 3D"}` | `list_views` contains the 3 names with `view_type` = FloorPlan / Section / ThreeD | 0 views | 3 entries |
| 16 | Sheet + 2 views | `create_sheet`, `place_view_on_sheet` ×2 | `{number: "R-01", name: "RIFT recette"}`; `{sheet: "R-01", view: "RIFT L0", at_mm: [200,150]}`; `{view: "RIFT 3D", at_mm: [500,150]}` | `list_sheets`: `R-01` with `viewports` = 2 (both names) | 0 sheets | 3 entries |
| 17 | Schedule on sheet | `create_schedule`, `add_schedule_field` ×2, `place_schedule_on_sheet` | `{category: "Rooms", name: "RIFT rooms"}`; fields `Number`, `Area`; `{sheet: "R-01", schedule: "RIFT rooms", at_mm: [50,50]}` | `get_schedule_data`: 3 rows, `Area` column sum = 37.44 ±0.03; `list_sheets`: `schedules` = 1 on `R-01` | 0 | 4 entries |
| 18 | Revision assigned | `create_revision`, `assign_revision_to_sheet` | `{description: "RIFT rev <stamp>", date: "2026-11-05", issued_by: "RIFT"}`; `{sheet: "R-01", revision: <id>}` | `list_revisions` contains the description; `list_sheets`: `revisions` of `R-01` contains the id; `get_titleblock_parameters`: `Current Revision` not empty | 0 revisions | 2 entries |
| 19 | Phase | `list_phases`, `set_element_phase` | `{element_ids: [wall 4], phase_created: <first phase>}` | `get_element_parameters`: `PHASE_CREATED` `value` = phase id | unchanged | 1 entry (`destructiveHint`: overwrites) |
| 20 | Group | `create_group` | `{element_ids: [4 walls], name: "RIFT walls"}` | `get_group_members {group: "RIFT walls"}`: 4 ids = the walls; `list_groups` contains the name | 0 groups | 1 entry |
| 21 | Saved selection | `save_selection`, `list_saved_selections`, `load_selection` | `{name: "RIFT walls sel", element_ids: [4 walls]}`; `{name}` | `list_saved_selections` contains the name with `count` = 4; `load_selection` returns `selected` = 4 (`ask` read, outside undo) | 0 (`save_selection` is a write: `SelectionFilterElement`) | 1 entry |
| 22 | Duplicated material + appearance | `duplicate_material`, `set_material_appearance` | `{material: <first>, new_name: "RIFT mat <stamp>"}`; `{material: "RIFT mat …", color: "#D93611", transparency: 0}` | `get_material_properties`: `color` = [217,54,17]; `appearance_asset` not null and **distinct** from the source material's (duplicated, not shared) | 0 materials | 2 entries |
| 23 | Measurements | `measure_distance`, `get_element_bbox`, `get_element_centroid` | `{a: wall 1, b: wall 3}`; `{element: floor}`; `{element: floor}` | distance = 4800 ±0.5 (interior faces; *to check in Revit*: if the tool measures between location lines, 5000); floor bbox `size_mm` = [8000, 5000, type thickness] ±0.5; centroid = [4000, 2500, z] ±0.5 | — (reads) | — |
| 24 | Clash | `create_wall` ×2 then `clash_detection` | two walls on `RIFT L1` crossing in an X: (1000,1000)→(7000,4000) and (1000,4000)→(7000,1000); `{category_a: "Walls", category_b: "Walls", level: "RIFT L1", limit: 50}` | result `pairs` = exactly 1, both ids; `truncated` = false; the four L0 walls (joined at the corners) do not count as a clash | 0 walls; `clash_detection` on L1 returns 0 pairs | 2 entries |
| 25 | Exports | `export_dwf`, `export_fbx` | `{folder: <temp>, views: ["R-01"], name: "rift-recette"}`; `{folder, views: ["RIFT 3D"], name: "rift-recette"}` | file `rift-recette.dwf`/`.fbx` exists, `bytes > 0`, `files[0].written` = true; second call without `overwrite` ⇒ error naming the file; with `overwrite: true` in Heimdall ⇒ `CONFIRM_IN_CHAT` | no dry run (`ask` operation): in the dry pass, the acceptance script **skips** the exports and records `skipped: "dry pass"` | files written, then removed by the acceptance script |
| 26 | Link then unload | `link_revit_model`, `list_linked_models`, `get_link_elements`, `unload_link` | `{path: RIFT_OTHER, placement: "origin"}`; `{link: <name>, category: "Levels", limit: 10}`; `{link}` | `list_linked_models`: 1 link, `status` = Loaded, `path` = `RIFT_OTHER`; `get_link_elements` total ≥ 1; after `unload_link`: `status` = Unloaded, the instance still exists | 0 links | 2 entries; `unload_link` is a `write deletes` ⇒ approval answered yes by the acceptance script (`client.modes.confirm`) and recorded `agreed` |
| 27 | Column and beam | `create_structural_column`, `create_structural_beam` | `{at_mm: [0,0], base_level: "RIFT L0", top_level: "RIFT L1", type: <first>}`; `{start_mm: [0,0,3000], end_mm: [8000,0,3000], level: "RIFT L1", type: <first>}` | column bbox `size_mm[2]` = 3000 ±0.5; beam `length_mm` = 8000 ±0.5; `find_elements {category: "Structural Columns"}` +1 | 0 | 2 entries; **skipped with a reason** if the template loads no column/beam family |
| 28 | Duct and pipe | `create_duct`, `create_pipe` | `{start_mm: [0,6000,2500], end_mm: [8000,6000,2500], width_mm: 300, height_mm: 200, system_type: <first>, duct_type: <first>, level: "RIFT L0"}`; `{…, diameter_mm: 50, …}` | `length_mm` = 8000 / 5000 ±0.5; `get_element_parameters`: `Width` = 300, `Height` = 200; `Diameter` = 50 (or the type's nearest nominal diameter: `value` ≥ 50) | 0 | 2 entries; **skipped with a reason** on a template without MEP types (architecture template) |
| 29 | Analyses | `analyze_model_statistics`, `find_undimensioned_elements`, `find_empty_tags`, `wipe_empty_tags` | `{}`; `{view: "RIFT L0", category: "Walls"}`; `{view}`; `{view, limit_listed: 50}` | stats: `by_category["Walls"]` = `counts_before + 6` (keep); undimensioned = 4 walls (the dimensions are on the grids); `find_empty_tags` = 0; `wipe_empty_tags` dry: `deleted` = 0 and `changes.deleted` = 0 | identical to the baseline (stats: +0) | — |
| 30 | Pagination | `find_elements` | `{category: "Walls", limit: 2, offset: 0}` then `{…, offset: next_offset}` | page 1: 2 ids, `truncated` = true, `next_offset` = 2; page 2: ids disjoint from page 1; last page: `truncated` = false, `next_offset` = null; the union of the pages = `total` | — | — |
| 31 | Survey with budget | `survey` | `{element_ids: [<wall type>], budget_ms: 2000, max_per_group: 3}` | `coverage.complete` is a boolean; if `false`, `coverage.groups_truncated` not empty; each listed group ≤ 3 | — | — |
| 32 | Summary | `get_warnings_summary`, `get_change_records`, `analyze_model_statistics` | — | `warnings_after - warnings_before` = **0** (keep); dry: `counts_after == counts_before` for all categories, `list_levels`/`list_views`/`list_sheets`/`list_materials` identical; keep: `get_change_records` contains one entry per kept step with its `history_id` and a title `Agent: <tool>` | everything identical to the baseline | one record per step |

What the acceptance run **does not check** (to be stated in the report, as for families): the on-screen appearance, the undo stack (no API; the selftest `model_create_undo` gives an entry to check by hand), dialog boxes (a modal dialog makes the step fail with `TIMEOUT`, which is the intended behaviour).

### "Better than a BIM expert" acceptance criteria

| Criterion | Measure | Threshold |
|---|---|---|
| Time | total duration of the `--keep` pass (steps 1–32), timed by the acceptance script | ≤ 5 min on an empty template (an experienced drafter takes 45 to 60 min for the same model by hand); each read ≤ 3 s, each typed write ≤ 10 s (exports excluded), `clash_detection` ≤ 20 s |
| Accuracy | all lengths read back (walls, grids, dimensions, beam, duct, bbox, centroid, distance) | ±0.5 mm; areas ±0.01 m²; no value rounded "by eye": these are read-backs by tool |
| Zero Revit warnings | `get_warnings_summary` before/after | delta = 0; an unjoined wall, an unclosed room, an empty tag are failures |
| Zero dialogs | no step in `TIMEOUT` or in `SCRIPT_ERROR` linked to `FailuresProcessing` | 0 |
| Sterile dry run | step 32, dry pass | 0 more elements, files, links, materials, views, sheets |
| One undo entry per action | `get_change_records` | exactly one per kept step, titled `Agent: <tool>`; a `batch` = one |
| Clear refusals | replay 1, 16, 22 with the same name | `ValueError` whose message names the element and the conflict, no transaction left open behind (read-back unchanged) |
| Exact receipts | `changes.added` of each write | ≥ number of elements requested; `created` = actual number for mass creations; `listed` ≤ `limit_listed` |
| Non-regression | `rift-mcp selftest --write --keep` and `family_recette.py` | unchanged, all `ok` |
| Template portability | architecture template without MEP types or structural families | steps 27–28 are `skipped` with a reason, never `failed`; the other 30 pass |
