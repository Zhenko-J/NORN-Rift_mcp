# Roadmap

The direction is set by ADR-026: one server that combines a typed, annotated tool surface and an in-Revit experience (inspired by rvt-mcp) with Python scripting (inspired by the pyRevit MCP extension), on RIFT's own authenticated transport, document policy, guards and journal.

1. **Done and accepted in Revit 2026:** M1 to M5 (v1.0.0, 2026-10-19), every P1 item of the 2026-10-16 benchmark, the working modes of ADR-037 and family authoring (ADR-041). M6 tranches 1 and 2 accepted in AutoCAD 2026.
2. **Done as code, acceptance pending:**
   - M7, every rvt-mcp tool covered: first pass in Revit on 2026-11-05, three steps of `tools/prototypes/model_recette.py` still to pass;
   - M8, beyond parity (ADR-043, ADR-044): reliability (`cancel_job` while a call waits, rediscovery, pipe deadlines, rotation limit, regular-expression timeouts, `selftest --tools`), builds for Revit 2025 and 2027, see (`capture_view`, dialogs), know (`describe_api`, `import_parameters`, toolsets on demand), modelling, editing/annotation/views, settings/schedules/worksharing/documents, MEP and structure, AutoCAD writes, snapshots, rules, several files and the user's activity. It had two acceptance sessions in Revit 2026 on throw-away projects (2026-11-13 and 2026-12-06: `selftest --tools` passes 207 tools, some faults stay open); its AutoCAD writes are not yet played in AutoCAD. The acceptance list is `docs/dev/plans/m8-everything/05-acceptance.md`, ordered by risk.
3. **Next:**
   - play the M8 acceptance in Revit 2026 and AutoCAD 2026 on SANDBOX copies, then Revit 2025 and 2027;
   - add enums and parameter descriptions on the M1/M2 tools;
   - decide the overlaps M8 left on purpose (`open_document` and `open_document_with_options`, `sync_with_central` and `worksharing_operation`);
   - a real `revert_change` by history id needs old values in the receipts, which the write guard cannot read once a transaction has changed an element; `revert_to_snapshot` and Revit's undo cover it today.
4. **Later:** code signing (ADR-022), signed checksums published out of band, AutoCAD years other than 2026, and an image of an AutoCAD view.
