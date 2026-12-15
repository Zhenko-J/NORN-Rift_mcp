# Gate 3 — Design

Date: 2026-11-05. References: full arguments in `server/src/rift_mcp/tools/typed_m7.py` (taken from note A § 2 with the decisions of gate 2); descriptions in note A § 6.2; API in note B; guards in note C; conventions and acceptance in note D.

## 1. The M7 catalogue: 90 tools, 7 prompts

| Path | Count | Tools |
|---|---|---|
| Typed read `auto` | 36 | `list_rooms`, `get_room_boundaries`, `get_room_finishes`, `list_areas`, `find_empty_tags`, `find_undimensioned_elements`, `list_keynotes`, `get_element_geometry`, `measure_distance`, `find_elements_in_volume`, `find_overlapping_elements`, `find_clashes`, `cast_ray`, `list_worksets`, `list_phases`, `list_groups`, `list_assemblies`, `list_selection_sets`, `get_selection`, `list_revisions`, `get_project_coordinates`, `get_model_statistics`, `get_sheet_layout`, `list_export_setups`, `analyze_view_names`, `get_material_quantities`, `get_element_relationships`, `audit_families`, `list_links`, `list_rebar`, `list_structural_loads`, `get_structural_joins`, `list_mep_systems`, `get_mep_connectors`, `find_mep_disconnects`, `get_panel_schedule` |
| Typed write `never_auto` | 47 | `create_level`, `create_grid`, `create_wall`, `create_floor`, `create_ceiling`, `create_roof`, `place_family_instance`, `transform_elements`, `join_elements`, `hide_elements`, `change_element_type`, `create_group`, `set_element_phase`, `set_element_workset`, `create_room`, `create_room_separator`, `create_area`, `tag_elements`, `create_text_note`, `create_dimension`, `create_detail_lines`, `create_filled_region`, `set_element_keynote`, `save_selection_set`, `create_revision`, `set_sheet_revisions`, `set_project_info`, `set_project_base_point`, `create_view`, `create_callout`, `set_view_properties`, `duplicate_sheet`, `arrange_viewports`, `create_sheet_set`, `set_material_properties`, `set_material_assets`, `import_cad`, `acquire_shared_coordinates`, `create_column`, `create_beam`, `create_foundation`, `create_rebar`, `set_structural_load`, `create_mep_segment`, `create_mep_fitting`, `connect_mep_elements`, `set_mep_system` |
| Add-in operation | 4 | `export_views` (`export.views`, `ask`), `link_model` (`link.create`, `never_auto`), `reload_link` (`link.reload`, `never_auto`, Heimdall approval), `unload_link` (`link.unload`, `never_auto`, `destructive`, Heimdall approval) |
| Tool served by the server | 3 | `export_elements_csv` (`ask`: `find_elements` + `get_element_parameters`, CSV/JSON file), `export_shared_parameters` (`ask`: `list_shared_parameters`, `.txt` file in Revit format), `list_recent_documents` (`ask`: reads `Revit.ini`) |
| Prompts | 7 | `clash_review`, `data_roundtrip`, `naming_normalization`, `room_documentation`, `sheet_set`, `takeoff_report`, `view_cleanup` |

`OVERWRITING_WRITES` gains: `transform_elements`, `join_elements`, `hide_elements`, `change_element_type`, `set_element_phase`, `set_element_workset`, `set_element_keynote`, `save_selection_set`, `set_sheet_revisions`, `set_project_info`, `set_project_base_point`, `set_view_properties`, `arrange_viewports`, `create_sheet_set`, `set_material_properties`, `set_material_assets`, `acquire_shared_coordinates`, `set_structural_load`, `connect_mep_elements`, `set_mep_system`, `create_room` (renumbers with `all_enclosed`).

`EXCLUDED` gains: `rvt-mcp:revit_publish_coordinates_to_link`, `revit_project_point_onto_face`, `revit_export_gbxml`, `revit_detect_firm_profile`, `revit_resolve_history_identity`, `revit_analyze_usage_patterns` (reasons from note A § 7 point 10 and from note C). `pyrevit:place_family` leaves it.

Counterparts (`origin`): those of the table in note A § 1; a tool cites every counterpart merged into it. Extended existing tools cite the counterparts merged into them (`find_elements` ← `revit_get_link_elements`, etc.). Mechanical check: every tool of `rvtmcp_tools.json` is cited by a tool, a prompt or `EXCLUDED`; the reference list (names only, 233) is copied into `server/tests/data/rvtmcp_tool_names.txt` (public names of an Apache-2.0 project, no private data).

## 2. Signatures

### Server

```python
# registry.py
Wave = Literal["M1", "M2", "M3", "M4", "M6", "M7"]
CURRENT_WAVE: Wave = "M7"
def _shipped(wave: Wave) -> Status: ...           # "implemented" for M3 and M7
def _op_m7(name, toolset, description, op, *origin, risk="ask", destructive=False) -> ToolSpec: ...
COSTLY_READS: frozenset[str]                      # reads that require offset or budget_s
def validate(tools=TOOLS) -> None: ...            # + COSTLY_READS ⊆ tools whose ARGS have offset or budget_s

# tools/typed.py
ARGS.update(typed_m7.M7_ARGS)
COSTLY_LIMIT = 5000
def check_paths(name: str, inputs: dict[str, Any]) -> None: ...   # import_cad.path: absolute, .dwg/.dxf, exists, no \\?\ or URL
def check_budget(inputs: dict[str, Any], timeout_s: int) -> None: ...  # budget_s < timeout_s - 5, limit <= 5000, offset >= 0

# tools/files.py (new)
async def export_elements_csv(client, *, category, folder, name=None, view=None, rules=None,
                              parameters=None, format="csv", overwrite=False, ...) -> dict: ...
async def export_shared_parameters(client, *, folder, name=None, overwrite=False, ...) -> dict: ...
def list_recent_documents(limit: int = 20, ini_paths: list[Path] | None = None) -> dict: ...
def safe_output(folder: str, stem: str, ext: str, overwrite: bool) -> Path: ...  # same rules as ExportPaths

# mode.py
DOCUMENT_AGREEMENT |= {"link.reload", "link.unload"}
AGREEMENT_THRESHOLD = 1000
def large_change(result: dict[str, Any]) -> int | None: ...   # added + modified of the dry run, if > threshold
```

### Add-in

```python
# _common.py (added helpers; names do not collide with existing ones)
def pt(v, z=0.0) -> XYZ                 # [x, y] or [x, y, z] mm -> XYZ feet
def pt_mm(xyz) -> list                  # XYZ -> [x, y, z] mm rounded to 0.1
def pts(values) -> list                 # list of XYZ
def curve_loop(points, closed=True) -> CurveLoop
def lines(points, closed=False) -> list # successive Line.CreateBound, zero-length segments refused
def level(ref=None, z_mm=None) -> Level # by id/name, or the nearest below z
def phase(ref) -> Phase
def type_of(ref, family=None, category=None, cls=None) -> ElementType
def symbol(ref, family=None, category=None) -> FamilySymbol   # activated (Activate + Regenerate in the calling transaction)
def page(items, key=None) -> dict       # stable sort, offset/limit, pagination fields
class Budget(object): spent(), exhausted(), state()           # budget_s of costly reads
def clean_text(value, limit=2000) -> str
def ids_of(elements) -> list
def listed(ids, limit_listed=200) -> dict   # {count, ids, truncated}
```

```csharp
// LinkOp.cs (new): IToolHandler, Prefix "link.", Names link.create|reload|unload
// ExportOp.cs: + export.views (DWF, DWFx, DGN, FBX)
// ScriptPolicy.cs: public static readonly IReadOnlySet<string> OutsideUndoMembers
// DocumentOp.cs / LinkOp.cs: AGENT_CONFLICT refusal (ADR-019) before save, close, sync, link.*
```

## 3. Call stack (M7 typed tool)

`MCP call` → `typed.make_tool(name)` → `guarded(pid, call_typed)` → `check_paths` / `check_budget` → `client.call("tool", {name, inputs, dry_run…})` → `mode.before` (Heimdall: dry run required, approval on deletion, overwrite, threshold) → pipe → `TypedToolOp.Execute` → `RunFixed` (read) or `RunFixedModify` (write) → script `_common.py` + body → `result` → receipt → `mode.after` (retains the dry run and what it announces) → response.

## 4. Script conventions (tested without Revit)

Conventions C1 to C17 of note D, applied to **all** M7 scripts and to the older ones when they do not break them. Generic test `TypedToolConventionTests.cs`: one theory per convention, parameterised over the scripts. Retained: C5 (required arguments read before `with tx(`), C6 (read without selection or active view), C7 (creation in a loop → `limit_listed`), C8 (read with `limit` → `offset`, `truncated`, `next_offset`: via `page(`), C10 (no removed API), C12 (no bare exception), C13 (dictionary result, M7 scripts), C14 (lengths in mm), C15 (no opening or closing of a document), C16 (a single `with tx(`), and "no `System.IO` nor outside-undo member in a shipped script" (note C § 3.1). C11 (deletion ⇔ `write deletes`) is not applied as is: `mode.DELETES` counts five tools, three of which lack the header; this is reported, not changed (no removal that was not requested).

## 5. Test plan (assertions written before the code)

| # | Test | Assertion |
|---|---|---|
| T1 | `test_registry.py` | `validate()` passes; `CURRENT_WAVE == "M7"`; 196 tools; no `designed`; `COSTLY_READS` have `offset` or `budget_s` in `ARGS` |
| T2 | `test_m7.py::test_every_rvtmcp_tool_has_a_fate` | every name in `rvtmcp_tool_names.txt` is cited by a `ToolSpec.origin`, a `PromptSpec.origin` or `EXCLUDED` |
| T3 | `test_m7.py::test_every_typed_m7_tool_has_args_and_a_script` | for every M7 `ToolSpec` with `remote_op` `tool:<name>`: `ARGS[name]` exists and `addin/src/Rift.Scripting/Tools/<name>.py` exists, header consistent with `read_only` |
| T4 | `test_m7.py::test_writes_require_expected_document_and_reads_are_auto` | schema: M7 writes with `expected_document` required and `dry_run` true by default; reads `readOnlyHint` |
| T5 | `test_m7.py::test_pagination_bounds` | negative `offset` or `limit` > 5000 → `BAD_REQUEST` before sending; `budget_s >= timeout_s - 5` → `BAD_REQUEST` |
| T6 | `test_m7.py::test_import_cad_path_rules` | relative, `\\?\`, URL, `.rvt`, nonexistent → `BAD_REQUEST`; existing absolute `.dwg` → sent |
| T7 | `test_m7.py::test_large_change_asks_in_heimdall` | dry run `added: 1200` → keeping `CONFIRM_IN_CHAT` "1200"; `added: 10` → kept without a question; Loki: never |
| T8 | `test_m7.py::test_link_ops_ask_and_refuse_without_mode` | `reload_link`/`unload_link` → `CONFIRM_IN_CHAT` in Heimdall; Loki: passes |
| T9 | `test_m7.py::test_server_files` | `export_elements_csv` writes a CSV of the rows read (FakeAddin), refuses a relative folder and an existing file without `overwrite`; `export_shared_parameters` writes the header `# This is a Revit shared parameter file.` and the `PARAM` lines; `list_recent_documents` reads a fixture `Revit.ini` |
| T10 | `test_m7.py::test_prompts` | the 7 prompts are served and cite their tools |
| T11 | `TypedToolTests` | `Expected` and the writes derived from `tools.json` (no more frozen list); every script compiles, imports only what is permitted |
| T12 | `TypedToolConventionTests` | the conventions of § 4 |
| T13 | `ScriptPolicyTests` | `PublishCoordinates`, `RelinquishOwnership` refused in Heimdall to an assistant script, permitted in Loki |
| T14 | `LinkOp` / `DocumentOp` | `AGENT_CONFLICT` refusal tested on the pure decision function (no Revit) |
| T15 | `test_lint.py` | E015–E018, W007–W010 |

## 6. Decisions we are least sure about

1. **Links outside a transaction**: are `RevitLinkType.Create/Reload/Unload` refused by Revit under a run's group? Choice: operations outside the group (`LinkOp`); if Revit accepts them under a group, nothing is lost (only fewer guarantees on the undo side).
2. **`NewRooms2` and `max_created`**: the count is only known after creation; the script raises `ValueError` beyond it, which rolls back the group: the creation is paid for before the refusal. Acceptable (dry run).
3. **Section orientation** (`ViewSection.CreateSection`): the box is built from two points and a depth; sign of `BasisZ` *to check in Revit*.
4. **Rebar**: `Rebar.CreateFromCurves` (without hooks) first; hooks refused with the `run_modify` equivalent until acceptance has validated `BarTerminationsData`.
5. **Loads**: only the update of an existing load (`set_structural_load`); creation through `run_modify` (analytical references).
6. **Temporary isolation** (`hide_elements temporary`): does `View.IsolateElementsTemporary` require a transaction? The script calls it inside `with tx(`; if Revit refuses it, `temporary: false` remains available.
7. **Approval threshold** at 1,000 elements: arbitrary, adjustable in `config.json` on the server side.
8. **Budget without call interruption**: a long .NET call (`NewRooms2`, solid intersection) is not interrupted; the budget is checked between elements.
9. **DGN/DWF/FBX exports**: default options only (and `setup` for DGN); FBX requires a 3D view.
10. **Catalogue size**: 196 tools exposed by default; `--toolsets` available if the client suffers from context size.
