# Gate 4 — Slices

Common rules: tests first; then code; then `dotnet build addin/rift.sln -c "Release R26"`, `dotnet test addin/tests/Rift.Tests`, `uv run --directory server pytest -q`, `rift-mcp tools|schemas|permissions --write` then `--check`, `gen_pamphlet.py`, ruff, private terms check. Revit is closed: each slice says what remains to be checked in Revit (`05-acceptance.md`). `CHANGELOG.md` follows each slice. Nothing is pushed.

| # | Slice | What becomes true | Tests |
|---|---|---|---|
| 1 | **Tracer bullet**: M7 wave, registry and arguments, prelude, conventions, two end-to-end tools (`create_level`, `get_selection`); C# test lists derived from `tools.json`; ADR-042 before the code | `create_level` creates a level (dry run, receipt), `get_selection` reads the selection; the registry knows M7; coverage of the 233 rvt-mcp tools is checked (the other M7 tools appear slice by slice, the T2 check is only strict at slice 8) | T1, T3, T4, T11, T12 |
| 2 | **Model**: grids, walls, floors, ceilings, roofs, components, transform, join, hide, change type, group, phase, workset | the 13 other writes of domain 1 | T3, T4, T12 |
| 3 | **Rooms and annotation**: rooms, separators, areas, boundaries, finishes; tags, text, dimensions, lines, regions, keynotes, empty tags, undimensioned elements; Heimdall approval threshold | 16 tools + `mode.large_change` | T5, T7, T12 |
| 4 | **Measure and organise**: geometry, distance, volume, overlaps, clashes (budget), ray; worksets, phases, groups, assemblies, selections, revisions, project information, coordinates, statistics; `survey` with budget | 21 tools + extended `survey` | T5, T12 |
| 5 | **Document and materials**: views, legends, view properties, sheet duplication, layout, sets, setups, view names; materials; relationships, family audit; extensions of the existing tools (`offset`, GUID, `placeholder`, `category`, formulas, schedule ids) | 15 tools + extensions | T5, T12 |
| 6 | **Exchange**: `export_views`, `link_model`, `reload_link`, `unload_link` (`LinkOp`), `import_cad`, `acquire_shared_coordinates`, `list_links`, `export_elements_csv`, `export_shared_parameters`, `list_recent_documents`; coexistence extended to documents and links; `OutsideUndoMembers` policy; lint E015–E018, W007–W010 | 10 tools | T6, T8, T9, T13, T14, T15 |
| 7 | **Structure and MEP** | 15 tools | T12 |
| 8 | **Prompts and documentation**: 7 prompts, `--toolsets`, MCP instructions, README per toolset, PROTOCOL, SECURITY, first-session, CHANGELOG, pamphlet, `tools/prototypes/model_recette.py`, M7 selftest, `05-acceptance.md` | strict rvt-mcp coverage (T2); everything is generated and checked | T2, T10 |
