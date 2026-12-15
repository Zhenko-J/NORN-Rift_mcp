# Status: M8 — beyond parity: see, know the API, every Revit year, the remaining gestures

Opened on 2026-11-12 at the maintainer's request, after the delivery of M7 (196 tools, every rvt-mcp tool covered, prompted or excluded in writing). Order: "all the batches and beyond". As for M7, the maintainer asked for the four gates and the slices to be chained **without intermediate validation**: each gate is written, summarised here, then the next one starts; he may reopen any gate, and a step back is noted here.

What is particular to M8: the slices are **domains** entrusted to about ten agents working **in parallel**, each in its own Git worktree cut from the foundation commit, then merged. The foundation (slice 0) makes adding an M8 tool purely additive: an agent creates files, it modifies none of the shared ones (`02-architecture.md`, `RECIPE.md`).

Revit and AutoCAD stay open and belong to the user during the work: no `rift-mcp` command that talks to Revit, no installation, nothing is closed. Checks outside Revit (`Release R26` build, xUnit, pytest, ruff, generated listings, private terms); what remains to be run in Revit goes into `acceptance/<domain>.md`, assembled into `05-acceptance.md`.

- Gate 1 — Product: written 2026-11-12 (`01-product.md`), chained without validation at the maintainer's request
- Gate 2 — Architecture: written 2026-11-12 (`02-architecture.md`: the fragments)
- Gate 3 — Design: written 2026-11-12 (`03-design.md`)
- Gate 4 — Slice plan: written 2026-11-12 (`04-slices.md`, foundation + 10 domains)

## Slices
- [x] 0 — Foundation (`core`): M8 wave in the registry, fragment mechanics on the server side (`fragment.py`, `m8/`, `spec.py`, `tools/served.py`) and on the add-in side (`[DiscoveredToolHandler]`, `ToolHandlerDiscovery`, `RevitToolServices`, `AcadToolServices`), first tool `list_scope_boxes`, generic tests (`test_m8.py`, `ToolHandlerDiscoveryTests`) and domain tests (`test_m8_core.py`), assembler `tools/assemble_m8.py`, ADR-043, `RECIPE.md`. Checked outside Revit on 2026-11-12: `Release R26` build without warnings; 1,853 xUnit tests, 1,851 passed, 2 known failures (§ "Observed"); 365 server tests passed, 1 skipped (no M8 operation yet); ruff; `rift-mcp tools|schemas|permissions --check` and pamphlet up to date; private terms: none. **Not run in Revit**.
- [x] 1 — `reliability` (merged on 2026-11-12, `22f2031`): `list_jobs`, `cancel_job` while waiting, rediscovery within the same call, pipe timeouts, bounded secret rotation, regular expression timeouts, `selftest --tools`. **Not run in Revit**.
- [x] 2 — `years` (merged, `8892032`): configurations `Release R25`/`R26`/`R27`, `ScriptApiYearsTests`, `setup.ps1 -Year`, CI matrix; `ArchitectureTests` repaired. 2025 and 2027 **not run in Revit**; `Release R27` does not build on this machine (.NET 10 SDK missing).
- [x] 3 — `see` (merged, `edf9be3`): `capture_view`, `get_dialog`, `answer_dialog`, prompt `visual_check`. **Not run in Revit**.
- [x] 4 — `know` (merged, `3f5f614`): `describe_api`, lint W040, `import_parameters`, `find_elements_by_key`, toolsets in session, `describe_tool`. **Not run in Revit**.
- [x] 5 — `modelling` (merged, `aa94081` + `676fd84`): 22 typed tools (stairs, railings, openings, curtain walls, toposolids, shapes, extrusion roof, model lines, reference planes, DirectShape, attached walls, profiles, sweeps, parts, assemblies), prompt `stairs`, lint W021. **Not run in Revit**.
- [x] 6 — `editing_annotation_views` (merged in phase 2, `cb7b0a0`): 25 typed tools (editing, annotation, views and sheets). **Not run in Revit**.
- [x] 7 — `settings_schedules_worksharing_documents` (merged, `f1abb3c`): 29 tools (schedules, settings and standards, worksharing, document files, printing), C# operations `WorksharingOp`, `DocumentFileOp`, `PrintOp`, lint E060/W061. **Not run in Revit**.
- [x] 8 — `mep_structure` (merged, `76ec551`): 31 typed tools, fix of `create_mep_segment`. **Not run in Revit**.
- [x] 9 — `autocad` (merged, `85f68b2`): 20 `acad_*` tools, AutoCAD write guard (ADR-044), lint E070–E074. **Not run in AutoCAD**.
- [x] 10 — `beyond` (merged, `ca028ff`): snapshots, comparison, `revert_to_snapshot`, `for_each_document`, `check_rules`, five prompts, `FleetOp`; `get_activity` added at integration. **Not run in Revit**.
- [ ] 11 — Integration (code finished; acceptance in Revit and AutoCAD still to do)
  - [x] Phase 1 (2026-11-12): merge of `reliability`, `years`, `know`, `see`, `modelling` in that order; listings regenerated; "For the integrator" notes applied (MCP instructions rewritten under 5,000 characters, `PROTOCOL.md` § M8, `SECURITY.md` with an M8 line in the status table, `agents/first-session.md`, `agents/install.md`, `AGENTS.md`, ADR-021, prompt `data_roundtrip`, `RECIPE.md`); `list_toolsets` and `describe_tool` as `auto`; dialog recorder armed at start-up; Heimdall question that names the button; `WarningsRemover` in `_common.py`; `selftest_args` of `modelling` and `know`; `test_m8_integration.py`; `05-acceptance.md` and `CHANGELOG.md` assembled (the assembler stops at the first heading or HTML comment of a domain file). Checked outside Revit: `Release R26` and `Release R25` builds without warnings; 2,594 xUnit tests passed (0 failures); 522 server tests passed; ruff; listings, pamphlet and acceptance file up to date; private terms: none. 230 tools (34 of wave M8), 13 prompts.
  - [x] Phase 2 (2026-11-13): merge of `editing_annotation_views`, `mep_structure`, `settings_schedules_worksharing_documents`, `autocad`, `beyond` in that order; "For the integrator" notes applied; `get_activity` added; shared texts, README, acceptance file and changelog updated. Details in § "Integration phase 2 — final state". Checked outside Revit and AutoCAD: `Release R26` and `Release R25` builds without warnings; 3,845 xUnit tests passed (0 failures); 812 server tests passed; ruff; listings, pamphlet and acceptance file up to date; private terms: none.
  - [ ] Acceptance in Revit of the whole wave (`05-acceptance.md`), then `rift-mcp selftest --tools` on a SANDBOX copy.

Each agent ticks its slice **in its domain file** (`changelog/<domain>.md`, `acceptance/<domain>.md`), not here: this file is updated by the integrator.

## Decisions carried to the log
- ADR-043 — M8: beyond parity, through fragments that only add files (2026-11-12), written before the foundation code. Corrects ADR-042 § 9 and gate 1 of M7 on one point: parametric stairs **can be created** through `StairsEditScope`; their exclusion was a choice, lifted in M8.

## Observed during the foundation, not changed
- (Resolved by `years`, merged in phase 1.) `dotnet build addin/rift.sln -c Release` (without a year) failed on `ElementId.IntegerValue` in `WriteGuard.cs`: the `Release` configuration targets a different Revit API than `Release R26`. The four cases of `ArchitectureTests.Host_assemblies_do_not_reference_the_other_host` read `bin\Release\` and fail as long as this configuration is not built. Belongs to the `years` domain.

## For a fresh session
- Read `RECIPE.md` then `02-architecture.md`; one domain = one fragment `server/src/rift_mcp/m8/<domain>.py`; the model is `m8/core.py`.
- Do not edit the shared files listed in § "What stays shared" of `02-architecture.md`.

## Integration phase 1 — to know for phase 2
- The five remaining branches start from `f3e7011`: they have neither `ScriptApiYearsTests` nor `test_m8_integration.py`. After each merge, run `dotnet test addin/tests/Rift.Tests`: a script that names an API missing from a year fails; fix with a guarded import + `# rift-years:` (see `create_rebar.py`), never by weakening the test.
- Conflict hot spots: `README.md` (generated table) and `docs/pamphlet/*` (take one side, regenerate); `server/tests/unit/test_registry.py` (changed by `see` and `modelling`); `server.py` (`INSTRUCTIONS`: about 500 characters of margin; `_know_toolsets.attach` must stay the last call of `build_server`); `selftest_tools.py` (`PROBE` extended: `level2`, `roof`, `curtain_wall`, `toposolid`); `_common.py` (`WarningsRemover` added at the end of the prelude); `mode.py` (`_agreement` receives `inputs`); `RequestRouter.cs` (`NeedsApiThreadFor`).
- Lint codes taken: W021 (`modelling`), W040 (`know`, W04x block reserved). `autocad` must set `AcadContextOp` to `policy.milestone: M8` (note from `reliability`).
- `capture_view` stays `ask` (read-only served tool; could become `auto` by the same rule as `list_toolsets`: the maintainer's decision, it makes a rolled-back transaction and writes a temporary file).
- The `DescribeApiTests`/`ApiIndexTests` tests read the 2026 version of the API package through the `RiftRevitApiVersion` property (adapted in phase 1 after the merge of `years`).

## Integration phase 2 — final state (2026-11-13)

### Merges
- `editing_annotation_views`: conflicts only in the generated listings (README between the markers, `docs/pamphlet/*`), regenerated. No script to fix for the years.
- `mep_structure`: listings regenerated. `ScriptApiYearsTests` flagged `edit_mep_zone.py` (`Document.NewZone` missing from the 2027 API): the method is read by its name (`getattr`), and `create` is cleanly refused where it is missing (a `# rift-years:` declaration would be flagged as pointless, the name no longer being a use).
- `settings_schedules_worksharing_documents`: conflict in `TypedToolTests.Only_two_writes_are_marked_as_deleting`, two equivalent versions; a single one kept (pre-M8 deletions frozen, those of M8 checked by the fragments in `test_m8.py`).
- `autocad`: listings regenerated.
- `beyond`: conflict in `test_registry.py` (list of prompts): kept the phase 1 version, filtered on the wave, stricter than the cut at the first 11.

### "For the integrator" notes applied
- AutoCAD routing: `operations.make_tool` passes the tool's hosts; `run_modify`, `record_change`, `get_change_records`, `cancel_job` and `list_jobs` (declared multi-host in its fragment) served by both hosts; tests in both directions (`test_m8_integration.py`). `expected_document` given as a plain file name: accepted if it is the file name or the document's title (`RunQueryOp.PathMatches`, xUnit tests). `AcadContextOp`: `milestone: M8`, `run_modes: [query, modify]`, `read_only: false`. ADR-044 added to `docs/DECISIONS.md` (with the routing and the drawing name).
- Public consent API in `mode.py`: `agree_to_files`, `preapprove`, `withdraw`, `pending_approvals`; `_beyond_agreement.py` no longer uses a private member; behaviour of the `beyond` tests unchanged.
- Shared texts: server instructions rewritten (4,458 characters out of 5,000, safety sentences kept and tested); `PROTOCOL.md` § M8 (one point per domain, no new code; `USER_DECLINED` added to the server's list); `SECURITY.md` (M8 line completed, threat model: worksharing and printing outside undo, files written, several files, snapshots on disk, AutoCAD writes, user activity); `agents/first-session.md`; prompt `getting_started`.
- `_common.py`: `safe` (30 scripts), `elements_of` (8), `connectors_of` (9, three equivalent variants), `is_open_end` (4), `ws_int` (4) moved; left in the scripts: `domain_of` (depends on a table specific to each script), `view_point` (six different variants), `geometry_line_ref`, `curve_of` (no identical copies).
- `selftest --tools`: arguments for the typed tools of `editing_annotation_views`, `mep_structure` and `settings_schedules_worksharing_documents`; probe extended (grid, text, dimension, tag, 3D view, line-based detail type, title block, pipe, duct and system, air terminal, electrical fixture and circuit, beam, truss type, rebar, analytical element). Left aside, with the reason in the table: `create_spot_dimension` (a point on a face depends on the model's geometry), `set_temporary_view_mode` (changes the state of the user's view), `edit_key_schedule` (key schedule and rows specific to the model), `transfer_standards` (a second open document). The `acad_*` tools are skipped by the Revit selftest; `snapshot_elements` has no required argument.

### "To do if it is sound"
- `get_activity`: **done**. The "RIFT job in progress" flag is `RevitDispatcher.InsideExecute` (the external event handler is RIFT's only path to the API thread); bounded in-memory log (`ActivityLog`: 500 entries, 50 ids and 20 categories each, Revit undo names truncated), ids, categories and counts only; `watch_activity` setting (true by default); privacy sentence in `SECURITY.md` and the README; tests `ActivityLogTests`, `test_m8_beyond.py`. Uncertain: a `ViewActivated` caused by `activate_view` could arrive after the end of `Execute` and be attributed to the user (point 3 of the `beyond` acceptance § 5).
- Extended receipts for a real `revert_change`: **not done**. The write guard can only read the old values before the script touches an element, hence without knowing which ones will be touched; a prior snapshot of everything a script can modify is unbounded. The safe rollback remains Revit's undo (one entry per change) and `revert_to_snapshot`.
- Extend `open_document` and `sync_with_central`: **not done**. Both tools have a contract accepted in Revit (M4); `open_document_with_options` and `worksharing_operation` already cover detach, audit, worksets, compact and relinquish by type. Extending them would make two paths for the same thing in a tool already accepted.
- Server-side path checks: **done** (`operations.OP_PATHS`, `check_write_path`) for `docfile.*`, `printing.submit`, `fleet.open` and the AutoCAD file operations; tests in `test_m8_integration.py`.

### Counts at HEAD
- 344 tools: M1 4, M2 4, M3 68, M4 24, M6 6, M7 90, M8 148 (core 1, reliability 1, see 3, know 7, modelling 22, editing_annotation_views 25, mep_structure 31, settings_schedules_worksharing_documents 29, autocad 20, beyond 9). 18 prompts, 1 resource. 110 `auto` tools, 39 `ask`, 195 `never_auto`.
- 3,845 xUnit tests, 812 server tests.

### Overlaps left to the maintainer
- `open_document` (M4) and `open_document_with_options` (opening options: detach, audit, worksets).
- `sync_with_central` (M4) and `worksharing_operation operation: sync` (compact, relinquish by type, comment).
- `open_document background` (ADR-041) and `open_background_document` (for `for_each_document`, only closes what it opened).
- `save_document save_as` and `save_document_as` (compact, backups, as central; asks in Heimdall).
- `get_worksharing_info` and `list_worksets` (the first adds the owner and the borrowing state of elements).

### Exclusions and refusals (with their reason)
- Revit 2027: `edit_mep_zone create` refused (no `Document.NewZone`); `edit_circuit set wire_type` refused by Revit (no `ElectricalSystem.WireType`). Revit 2025: load combination states `Accidental` and `Special` missing.
- AutoCAD: drawing audit (no API without the AUDIT command) and image of a view (no shared rendering).
- `capture_view` stays `ask` (the maintainer's decision: rolled-back transaction and temporary file).
- The refusals "Revit's API does not allow it" of each domain are in its log (`changelog/<domain>.md`).

### Not checked
- Nothing of M8 has been run in Revit or AutoCAD. `Release R27` does not build on this machine (.NET 10 SDK missing): the 2027 compilation is only checked by continuous integration and `ScriptApiYearsTests`.
- The real flow of `get_activity` events (attribution, cost on a large model) and the AutoCAD write guard (one `U` entry, watched drawings) remain to be measured.

### Next
- Run `05-acceptance.md` in the order of its "Where to start", then Revit 2025 and 2027.
- Decide the overlaps above.
- Update this file after the acceptance run.
