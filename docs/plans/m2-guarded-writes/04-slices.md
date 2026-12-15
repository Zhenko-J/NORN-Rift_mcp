# Slices: M2 — guarded writes

Drafted on 2026-10-13 (autopilot, to be validated). Each slice is vertical, executable and ends with a commit with its tests; acceptance in Revit is done on a `SANDBOX` copy.

## Slice 1 — a guarded change, dry run by default

**What becomes true.** Criteria 2 and 3 (refusal part): `run_modify` on a SANDBOX copy runs under a named group, comes back with its change receipt and leaves nothing (dry run) or a single undo entry (`dry_run: false`, `auto`); outside SANDBOX the request is refused before anything is compiled; the server refuses, without sending it, a script that the lint rejects.

**Content.** `WritePolicy`, `ChangeReceipt`, `IWriteGuard`/`IRunHost` extended, `modify` path of `RunQueryOp`, `RunArgs`; `WriteGuard` (groups, collection, blocks, ADR-010 failures), `RevitRunHost`, `ContextOp`; `RunJournal.AppendHistory`; server `lint.py`, `tools/run_modify.py`, `server.py`, `registry.py` (`M2`); PipeHost: fake write guard.

**Evidence.** Tests 1, 2 (a-d, g-i, k), 7, 8, 10 (dry run, committed). In Revit: criteria 1, 2, 3 (refusal), 4 (error, timeout, Revit failure).

## Slice 2 — Keep / Discard in Revit

**What becomes true.** Criterion 3 (`ask` part): on an unsaved document or an allowed reference document, or on an explicit `policy: ask` request, Revit shows the touched elements and asks Keep / Discard, Discard by default; dialogs opened by the script are overridden and logged.

**Content.** `AskDialog`, `IAskDialog`, `DialogBoxShowing` in `WriteGuard`, `RevitRunHost.Ask`.

**Evidence.** Tests 2 (e, f, j). In Revit: criterion 3 complete, benchmark scenario 5, card on `user_discarded`.

## Slice 3 — we know what the assistant did

**What becomes true.** Criterion 5: `get_change_records` lists the session's changes for the active document, `record_change` attaches the reason to them; the MCP prompt `change` guides the assistant (survey → dry run → keep → reason).

**Content.** `ToolOp`, `HistoryOp`, `RunJournal.ReadHistory/AttachReason`, server `tools/history.py`, `change` prompt.

**Evidence.** Tests 3, 4, 9. In Revit: criterion 5.

## Slice 4 — stopping, protocol, close-out

**What becomes true.** Criterion 4 (cancellation): `cancel_job` stops a running script and everything is rolled back; `docs/PROTOCOL.md` describes `mode: modify`, `job.cancel`, `history.*`; the catalogue, the README, the pamphlet and the permissions are regenerated; ADR-031 records the autopilot choices.

**Content.** `Job.Cancel`, `JobTable.TryCancel`, `JobOp`, server `tools/jobs.py`, PROTOCOL.md, ADR-031, CHANGELOG, SECURITY.md.

**Evidence.** Tests 5, 9, 10 (cancel). In Revit: criterion 4 (cancellation), acceptance of the five criteria recorded, M2 close-out.

## Out of scope

- Typed tools, `survey`, `batch`, `result_ref`: M3.
- C#, frozen commands, exports, document life cycle: M4.
- History window and ON/OFF switch in Revit: UI work (M5).
