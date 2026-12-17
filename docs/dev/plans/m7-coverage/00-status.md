# Status: M7 — everything a human does in Revit (full coverage of rvt-mcp)

Opened on 2026-11-05 at the maintainer's request, after the comparison made the same day: RIFT covers 106 tools against 233 for rvt-mcp, 154 have no typed equivalent. Request: "start the RIFT update on points 1 to 13, use a team of experts to get the best MCP, and also plan the equivalents of the 120 missing rvt-mcp tools". Revit closed during the work: acceptance limited to the build, the unit tests and an acceptance script to run later.

The maintainer asked for the four gates and the slices to run back to back without intermediate approval ("go ahead and do it for me"): each gate is written, summarised in `00-status.md`, then the next one starts; he can reopen any gate.

- Gate 1 — Product: written 2026-11-05 (`01-product.md`), chained without approval at the maintainer's request
- Gate 2 — Architecture: written 2026-11-05 (`02-architecture.md`, expert A's open questions decided)
- Gate 3 — Design: written 2026-11-05 (`03-design.md`)
- Gate 4 — Slice plan: written 2026-11-05 (`04-slices.md`, 8 slices)

The maintainer can reopen each gate; any step back is noted here.

## Expert team (2026-11-05)
Common brief: `experts/00-brief.md`. Notes: `experts/A-coverage-ergonomics.md`, `experts/B-revit-api.md`, `experts/C-security-guards.md`, `experts/D-tests-acceptance.md`.

## Slices
All coded and verified outside Revit on 2026-11-05; **none run in Revit** (Revit closed). Checks: `Release R26` build without errors; 1,833 xUnit tests (including `TypedToolConventionTests` on every M7 script, the `OutsideUndoMembers` policy, coexistence refusal); 337 server tests (including `test_m7.py`: coverage of the 233 rvt-mcp tools, arguments and script of each typed tool, bounds, paths, approval threshold, links, server files, prompts, lint, `--toolsets`); `rift-mcp tools|schemas|permissions --check` and pamphlet up to date; private terms: none.
- [x] 1 — Tracer bullet: M7 wave, registry (196 tools, 11 prompts), `typed_m7.py`, M7 prelude, `create_level`, `get_selection`, C# lists read from `tools.json`, conventions
- [x] 2 — Model (13 writes)
- [x] 3 — Rooms and annotation (16 tools), Heimdall approval threshold (1,000 elements)
- [x] 4 — Measure and organise (21 tools), `survey` with budget and coverage
- [x] 5 — Document, materials, element reading (14 tools), extensions of 10 existing tools
- [x] 6 — Exchange: `export_views`, `LinkOp` (`link_model`, `reload_link`, `unload_link`), `import_cad`, `acquire_shared_coordinates`, `list_links`, `files.py`; coexistence on save/close/sync/links; `OutsideUndoMembers`; lint E015–E018, W007–W010
- [x] 7 — Structure and MEP (16 tools)
- [x] 8 — 7 prompts, `--toolsets`, MCP instructions (4,565 characters), CHANGELOG, PROTOCOL, SECURITY, first-session, selftest (`paginated_read`, `model_create_dry_run`), `05-acceptance.md` (43 "to check in Revit" points from the scripts + 9 from the gates)

Gaps: the scripts were written by eight agents in parallel from the common brief, then checked by the convention and compilation tests (not reviewed line by line); `tools/prototypes/model_recette.py` is not written (the scenario is in `05-acceptance.md`); `acad_find_entities` and `get_change_records` did not receive `offset`.

Shape breaks: `survey` returns `{targets, coverage, …}` instead of a list; `list_shared_parameters` returns `{parameters, …}` instead of a list (no reader in the server).

Reported, not changed: `mode.DELETES` counts five tools, three of which lack a `write deletes` header; `create_project_parameter.py` writes a temporary file through `System.IO` (accepted in M3).

## Decisions recorded in the log
- ADR-042 — M7: everything a human does in Revit (2026-11-05), written before the code of slice 1.

## For a fresh session
- The 154 uncovered rvt-mcp tools are computed mechanically: `rvt-mcp:` counterparts cited by the registry's `ToolSpec`, `PromptSpec` and `EXCLUDED`, subtracted from the machine's `tools/list` list (inventory of 2026-10-13, kept outside the repository).
- Non-tool points to handle in the same wave: offset pagination, `survey` with budget and coverage, coexistence detection (ADR-019), `destructiveHint` on writes that overwrite.
- Outside the Revit API, to refuse with an equivalent (corrected by ADR-043: stairs are created through `StairsEditScope`, M8 takes them on): parametric stairs, design options, in-place families, masses, empty legend, native sheet duplication (rebuilt as creation + duplication of the views).
