# Slice plan: M6 — RIFT in AutoCAD

Written on 2026-10-29 after gate 3 was approved. Each slice goes from the assistant to the drawing and ends with something that can be run. Test and check numbers: those of `03-design.md`.

**Before the first line of code**: ADR-038 (multi-application RIFT, host profile, `acad_*` tools, protocol 2.1) and ADR-039 (guard and undo in AutoCAD, limits) go into `docs/DECISIONS.md`, with the points decided at gates 2 and 3. The uncertainties are written there as such; slice 1 updates them.

**Rules common to all slices**
- Build `dotnet build addin/rift.sln -c "Release R26"` **and** `-c "Release A26"`; `dotnet test addin/tests/Rift.Tests`; `uv run --directory server pytest -q`; `rift-mcp tools --check`. Red = the slice is not finished.
- No existing Revit test is modified to make it pass; if one breaks, the code is wrong.
- Trials in AutoCAD on a DWG whose name carries `SANDBOX`, never on an original received drawing.
- Loading a new version of the add-in requires AutoCAD to be closed then reopened: **you close AutoCAD**, I ask you at the end of the build and wait; I never close AutoCAD or a drawing.
- At the end of a slice: box ticked in `00-status.md`, CHANGELOG, commit; list of changes.

## Slice 1 — tracer bullet: AutoCAD answers `get_context`

**Goal**: lift the three uncertainties of gate 2 before writing the rest.

- `Rift.AutoCAD.Bootstrap` (loader, copied `RiftLoadContext`, `PackageContents.xml`) and a minimal `Rift.AutoCAD`: `AcadHost.Start/Stop`, `AcadDispatcher` (`Idle` → command context), `AcadContextOp`, `RIFTSTATUS`.
- Core: prefixed `DiscoveryFile`, `InstanceInfo.host/host_version`, the router's `busyCode`. Tests 6, 7, 9, 10.
- Server: `Instance.host`, reading of `acad-*.json`, `resolve_target` (cases needed by `get_context` and `list_targets`), `ToolSpec.hosts`. Tests 11, 12 (partial). `Rift.PipeHost --host autocad` and test 14.
- `Release A26` configuration; development deployment of the bundle by a script `tools/dev-deploy-acad.ps1` (the `setup.ps1` step comes in slice 8).
- **Undo prototype** (`tools/prototypes/acad-undo/`, throwaway, not delivered): test command that, from `Idle` and `ExecuteInCommandContextAsync`, adds a line in a committed transaction; we look at the undo list. Same trial with a transaction open on a second, non-active drawing. Same trial with the `RIFTRUN` fallback.

**Done when**: AutoCAD open on a `SANDBOX` drawing, the assistant calls `list_targets` (Revit and AutoCAD listed if both are open) then `get_context` on AutoCAD and receives `host: "autocad"`, version 25.1 and the drawing's path; `RIFTSTATUS` shows the connected assistant; the log shows IronPython loaded in the isolated context with the trace self-test > 0. ADR-039 is updated with the prototype's result (main path or fallback chosen).

## Slice 2 — `run_query` in AutoCAD

- `HostProfile` (Revit and AutoCad); `ScriptPolicy`, `BlockedCalls`, `CSharpPolicy`, `CheckpointRewriter`, `RunQueryOp`, `CSharpEngine` read the profile. Tests 1 to 5.
- `AcadRunHost`, `AcadReadGuard`, `ObjectWatch`, `AcadJson`; `CSharpHostShape.AutoCad`.
- Check of the precision of short names (`Add`, `Open`, `Save`) — least certain decision no. 4; the list is qualified if needed before being frozen.

**Done when**: Python and C# `run_query` read the drawing (number of layers, list of objects); checks **A2** (read part), **A3** and **A4** pass; a disguised write is returned as `WRITE_IN_QUERY` with `DBMOD` at 0.

## Slice 3 — typed reads

- AutoCAD catalogue (`Load(asm, HostProfile)`, subfolder excluded for Revit, instance `PreludeLines`); `_common.py`.
- `acad_describe_drawing`, `acad_list_layers`, `acad_list_blocks`, `acad_list_xrefs`, `acad_list_layouts`, `acad_find_entities`; declarations in `registry.py`. Tests 8, 13 (read).

**Done when**: check **A7** on the three received DWGs (`SANDBOX` copies) — zero difference with the layer manager, `COUNT` and the external references manager; the counting convention (decision no. 6) is written in the tool's description.

## Slice 4 — guarded writes: layers and units

- `AcadWriteGuard`; `run_modify` to AutoCAD (Heimdall: dry run then keep; Loki: direct); `DOCUMENT_CHANGED`.
- `acad_map_layers`, `acad_set_layer_properties`, `acad_move_to_layer`, `acad_set_units`.
- Decision no. 2 decided on `INSUNITS`: undone by rolling back the transaction or restored by the tool.

**Done when**: checks **A1**, **A2** (write) and **A5** pass; the receipt gives the modified objects by layer; a layer mapping table applied to a `SANDBOX` DWG is undone with a single `U`.

## Slice 5 — title blocks and simple creation

- `acad_set_block_attributes`, `acad_add_text`, `acad_add_line`, `acad_insert_block`.

**Done when**: on a drawing with 10 layouts, the 10 title blocks are filled in from a list in one request, dry run then keep, and are undone with a single `U`; a missing tag is reported on the item concerned without blocking the others.

## Slice 6 — confirmed deletions

- `acad_erase_entities`, `acad_purge` (`write deletes`); existing `CONFIRM_IN_CHAT` and `confirm_change`; permission rules as `ask`. Test 13 (deletions).

**Done when**: in Heimdall, `acad_purge` as a dry run lists what would go; at `dry_run: false` RIFT returns `CONFIRM_IN_CHAT`, nothing is deleted without the token; with the token, a single `U` restores everything. In Loki, the deletion goes through directly, as for Revit.

## Slice 7 — drawings and PDF

- `AcadDocumentOp` (`acad_open_drawing`, `acad_save_drawing`, `acad_close_drawing` confirmed in Heimdall); `AcadPlotOp` (`acad_export_pdf`, `BACKGROUNDPLOT` restored to its value, `ExportPaths`).

**Done when**: check **A8** (10 PDFs, one per layout, in the chosen folder); a layout without a valid page setup is skipped and named in the answer; closing a drawing in Heimdall goes through the chat.

## Slice 8 — installation, busy state, full multi-application

- `setup.ps1`: detection of AutoCAD 2026, bundle dropped, AutoCAD closed required; `rift-mcp doctor` per application; `selftest --host autocad` (A1 to A6); `ACAD_BUSY` with the reason; full `WRONG_HOST` and `AMBIGUOUS_TARGET` (whole test 12); `Coexistence` per host.

**Done when**: on the machine, `pwsh -File setup.ps1` installs both sides; `doctor` shows them; checks **A6** and **A9** pass; `selftest --host autocad` is green.

## Slice 9 — acceptance and documentation

- `docs/PROTOCOL.md` 2.1, `SECURITY.md` (limit of the AutoCAD guard, system variables if they stay outside the transaction), README (M6 roadmap, generated tool table), `agents/install.md`, `agents/first-session.md`, CHANGELOG.
- Check **A10**: Revit `rift-mcp selftest` and the Revit acceptance replayed without difference, on a `SANDBOX` copy.
- Check **A11**: cleanup of the three DWGs timed by hand then with the assistant (criterion 2: less than 5 minutes instead of 30); you do the "by hand" part.

**Done when**: the 11 checks and the 14 tests are green, the six criteria of gate 1 are measured and their figures are written in `00-status.md`.

## What could change the plan

- If slice 1 shows that neither path gives a single undo entry, we stop: gate 1 (criterion 3) and ADR-039 go back to discussion before slice 2.
- If the short names cannot be refused precisely (slice 2), the AutoCAD policy goes through qualified names and gate 3 is amended.
