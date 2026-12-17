# Gate 2 — Architecture: the M7 wave on the existing mechanics

Date: 2026-11-05. Read before writing: `registry.py`, `tools/typed.py`, `tools/operations.py`, `mode.py`, `lint.py`, `server.py`; `TypedToolCatalog.cs`, `TypedToolOp.cs`, `_common.py`, `_family.py`, `ExportOp.cs`, `DocumentOp.cs`, `ContextOp.cs`, `ScriptPolicy.cs`, `ImportGuard.cs`, `Coexistence.cs`; `TypedToolTests.cs`, `test_typed.py`, `test_registry.py`, `test_family.py`; ADR-012, 019, 027, 030, 032, 036, 037, 041; the four expert notes.

## Principle

No new execution mechanics: M7 is **a wave of content** on the three paths that already exist.

| Path | What it carries in M7 | What changes in the path |
|---|---|---|
| Typed **read** tool (`# rift-tool: read`, `run_query` path, `auto`) | 36 reads: rooms, areas, geometry, organisation, sheets, materials, relationships, families, links, structure, MEP | Nothing. The `_common.py` prelude gains shared helpers (points in mm, pagination, budget, sanitised text). |
| Typed **write** tool (`# rift-tool: write`, `run_modify` path, `never_auto`) | 47 writes: element creation, rooms, annotation, organisation, views, sheets, materials, CAD import, coordinates, structure, MEP | Nothing in the add-in. Server side: Heimdall approval threshold on mass creations; path validation for `import_cad`. |
| M4 **operation** (`_op`, outside the script guards, `ask` or `never_auto`) | `export_views` (DWF, DWFx, DGN, FBX) in `ExportOp`; `link_model`, `reload_link`, `unload_link` in a new `LinkOp`; server side only: `export_elements_csv`, `export_shared_parameters`, `list_recent_documents` | One more C# handler (`LinkOp`); three tools served by the server with no new add-in op (they call typed reads then write or read a file on the machine). |
| MCP **prompt** (`PromptSpec`) | 7 guided procedures (rvt-mcp's `workflow_*`) | Nothing: prompt texts in `server.py`, entries in `PROMPTS`. |

Why links are operations and not scripts: `RevitLinkType.Create`, `Reload`, `Unload` require that no transaction or group be open (expert B, *to check in Revit*), are not undone by Revit, and read a file chosen by the assistant (expert C); they therefore join `save`/`close`/`sync`: `never_auto`, Heimdall approval, no dry run, `AGENT_CONFLICT` refusal if another agent is loaded. Why the DWF/DGN/FBX exports are operations: the script guards cancel `FileExporting` during a run (`WriteGuard`), as for PDF/DWG.

## What the feature touches

### Server (`server/src/rift_mcp/`)

| File | Change |
|---|---|
| `registry.py` | `Wave` gains `"M7"`, `CURRENT_WAVE = "M7"`, `WAVE_TITLES["M7"] = "everything a user does: model, rooms, annotation, geometry, organisation, sheets, links, structure, MEP"`; `_shipped` delivers M3 and M7; 90 `ToolSpec` (36 `_read`, 47 `_write`, 4 add-in operations, 3 tools served by the server); `FIXED_READ_OPS` + 36; `OVERWRITING_WRITES` + 21; `EXCLUDED` + 6; `PROMPTS` + 7; `COSTLY_READS` (new list: reads that require `limit`+`offset` or `budget_s`, checked by `validate`); `pyrevit:place_family` leaves `EXCLUDED` (origin of `place_family_instance`). |
| `tools/typed.py` | `ARGS` + 83 entries (module `typed_m7.py`), extensions of 9 existing tools (`find_elements`: `link`, `offset`; `get_view_elements`, `get_schedule_data`, `get_family_instances`, `find_untagged_elements`, `list_family_types`, `list_shared_parameters`: `offset` or `category`/`source`; `set_element_parameters`: `GUID:` key and `sheet`; `create_sheet`: `placeholder`; `get_schedule_definition`: calculated fields; `survey`: `groups`, `max_per_group`, `budget_s`); shared types `Point`, `Points`, `Connector`, `PAGE`; validation of paths read by Revit (`import_cad.path`); `COSTLY` cap on `limit` (5,000) and `budget_s < timeout_s - 5`. |
| `tools/operations.py` | `OPS` + `export_views`, `link_model`, `reload_link`, `unload_link`; `export_pdf`/`export_dwg` gain `sheet_set` and `number_like`. |
| `tools/files.py` (new) | `export_elements_csv`, `export_shared_parameters`, `list_recent_documents`: tools served on the server side (chained typed reads, file written to a chosen folder with `existed`/`overwrite`, reading of `Revit.ini`). Shared path rules (`paths.py`: absolute, outside the RIFT data folder, closed list of extensions). |
| `mode.py` | `DOCUMENT_AGREEMENT` + `link.reload`, `link.unload`, `link.create`; approval threshold `AGREEMENT_THRESHOLD = 1000` on `changes.added + changes.modified` of the retained dry run (same mechanics as `_overwrites`). |
| `lint.py` | E015 `PublishCoordinates`, E016 `Reload/Unload/LoadFrom` of a link, E017 exchanges with the central model, E018 `doc.Export/Import/Link` in a run; W007 mass creation without a cap, W008 `ReferenceIntersector` without a named 3D view, W009 `ParseFromStableRepresentation`, W010 asset edit scope without `finally`. |
| `server.py` | `INSTRUCTIONS`: an M7 paragraph (what is refused, pagination, budget, approval on mass creations) under 5,000 characters; 7 prompt texts; registration of the `files.py` tools; `--toolsets` option (filter by `ToolSpec.toolset`, default: all). |
| `selftest.py` | `paginated_read`, `model_create_undo`, `tag_and_dimension`, `coexistence_reported`. |
| `catalog.py` | README rendering per toolset (sub-tables) to stay readable at 196 tools. |

### Add-in (`addin/src/`)

| File | Change |
|---|---|
| `Rift.Scripting/Tools/_common.py` | Helpers: `pt(v)` (mm list → `XYZ` in feet, `[x, y]` accepted), `pt_mm(xyz)`, `pts(v)`, `curve_loop(points, closed)`, `level(ref)`, `phase(ref)`, `page(items, order_key)` (sort, `offset`/`limit` slicing, fields `total/offset/limit/returned/truncated/next_offset/order`), `Budget(seconds)` (`spent()`, `exhausted()`), `clean_text(s)` (control and format characters removed, 2,000 characters), `type_of(ref, family, category)`, `family_symbol(...)`, `active_or(view)`. |
| `Rift.Scripting/Tools/<83 scripts>.py` | One script per M7 typed tool. |
| `Rift.Scripting/ScriptPolicy.cs` | `OutsideUndoMembers` (`PublishCoordinates`, `LoadFrom`, `Reload`, `Unload`, `CheckoutElements`, `CheckoutWorksets`, `RelinquishOwnership`, `TransactWithCentral`, `EraseSchemaAndAllEntities`) refused to assistant scripts in Heimdall. |
| `Rift.Revit/Ops/ExportOp.cs` | `export.views`: DWF, DWFx, DGN, FBX. |
| `Rift.Revit/Ops/LinkOp.cs` (new) | `link.create`, `link.reload`, `link.unload`: outside any transaction, validated path, `AGENT_CONFLICT` if another agent is loaded, result `{link, state, path, instances}`. |
| `Rift.Revit/Ops/DocumentOp.cs` | `save`, `close`, `sync` refused with `AGENT_CONFLICT` when another agent is loaded without `coexist_with_other_agents` (ADR-019 extended). |
| `Rift.Tests/TypedToolTests.cs` | `Expected` and the list of writes derived from `docs/pamphlet/tools.json` (copied into the test output); `TypedToolConventionTests.cs` (new): generic conventions by regex (expert D, C1–C17). |

### Documentation

`docs/DECISIONS.md` (ADR-042), `README.md` (generated table), `docs/PROTOCOL.md` (`op: tool` links, `export.views`), `SECURITY.md` (effects outside undo, non-interruptible calls), `agents/first-session.md` (modelling: dry run, caps, approval), `CHANGELOG.md`, `docs/pamphlet/*` (generated), `tools/prototypes/model_recette.py`.

## End-to-end flow (example: "put a room in every space on the ground floor and tag them")

1. The client calls `create_room {level: "RDC", all_enclosed: true, expected_document: "…"}` (dry run by default).
2. Server: schema from `ARGS`, `expected_document`, Heimdall mode → `op: tool {name: create_room, inputs, dry_run: true}`; request fingerprint retained.
3. Add-in: `TypedToolOp` → `RunFixedModify` → `create_room.py` (prelude + body): `level()`, `NewRooms2`, counts the rooms created, refuses beyond `max_created` before the commit, `result = {created, ids[:limit_listed], truncated}`; the guard produces the receipt (`added: {Rooms: 12}`); group rolled back.
4. Server: `rolled_back / dry_run` response with receipt; if `added + modified > 1000`, keeping will ask for approval.
5. The client calls again with `dry_run: false`: same fingerprint → kept, one "Agent: create_room" entry, receipt, history.
6. `tag_elements {category: "Rooms", view: "RDC", expected_document}`: same cycle; `IndependentTag.Create` or `NewRoomTag` per room; `created`, `skipped_already_tagged`.
7. `list_rooms {level: "RDC", limit: 50}`: `auto` read, page 1 with `next_offset`.

## Dependencies and constraints

- Revit 2026 (`ElementId.Value`, `ForgeTypeId`, `Floor.Create` from `CurveLoop`, `IndependentTag.Create` 2022+, `BasePoint.SetPosition` 2022+, `Rebar.CreateFromCurves` with `BarTerminationsData`); IronPython 3.4 (`out` → tuple, `List[ElementId]`, enums by attribute); .NET 8; no new NuGet dependency.
- The `Autodesk.Revit.DB.Architecture/Mechanical/Plumbing/Electrical/Structure` namespaces already pass the `ImportGuard` (first segment `Autodesk`).
- A workshared document is required for worksets; an analytical model for loads; a 3D view for the ray cast; a keynote file for keynotes: each tool checks it and refuses with a `ValueError` giving the equivalent.
- Data written or read outside the model: folders chosen by the user (`ExportPaths` on the add-in side, `paths.py` on the server side), `Revit.ini` read on the server side, never the RIFT folders.
- Revit closed during the work: everything the experts marked *to check in Revit* is recorded in `05-acceptance.md` (to run) and in `tools/prototypes/model_recette.py`.

## Expert A's open questions, decided

| # | Decision |
|---|---|
| 1 | ADR-042 amends ADR-027 §4; `pyrevit:place_family` leaves `EXCLUDED`. |
| 2 | Everything exposed by default; `rift-mcp serve --toolsets a,b` filters by `ToolSpec.toolset` for anyone who wants to reduce the context. |
| 3 | `transform_elements` as one tool (`operation`). |
| 4 | `create_floor`, `create_ceiling`, `create_roof` kept separate. |
| 5 | RIFT carries everything (sheets, sets, exports); the suite's plugins remain human interfaces. |
| 6 | Split: `reload_link` and `unload_link` (operations, approval by name); `publish` excluded, `acquire_shared_coordinates` only. |
| 7 | Extensions in place (`list_family_types.family` optional, `survey.limit` alias). |
| 8 | `import_cad`: typed write with path validated on the server side (`.dwg`/`.dxf`, absolute, existing); Revit links: operations. |
| 9 | Budget checked by the script itself; the server refuses `budget_s >= timeout_s - 5`. |
| 10 | The five exclusions confirmed, listed in `EXCLUDED`. |
