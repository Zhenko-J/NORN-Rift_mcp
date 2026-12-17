# Design: M2 — guarded writes

Drafted on 2026-10-13 (autopilot, to be validated). Signatures, call stack, tests and uncertainties; no method bodies.

## Files

**N** = new, **M** = modified. Everything under `Rift.Core` and `Rift.Scripting` is tested without Revit.

### `addin/src/Rift.Scripting`

| File | Role |
|---|---|
| `Runs/WritePolicy.cs` N | `Decide(documentClass, requested, allowReference) → PolicyDecision(Applied: "auto"\|"ask", RefusalCode?)` — pure function of ADR-009 |
| `Runs/ChangeReceipt.cs` N | `ChangeReceipt(Added, Modified, Deleted, Transactions, ByCategory, Samples)`, `ToJson()`; `ChangeSample(Id, Category, Name)` |
| `Runs/IRunHost.cs` M | `IWriteGuard : IRunGuard { void Arm(string title); ChangeReceipt Changes { get; } bool FailureRolledBack { get; } GuardReport Disarm(leftovers, bool keep); }`; `IAskDialog { AskResult Ask(string title, ChangeReceipt changes); }`; `IRunHost.CreateWriteGuard()`, `IRunHost.Ask` (null = no dialog possible → `ask` refused `BAD_REQUEST`) |
| `Runs/RunQueryOp.cs` M | `Execute` accepts `mode: modify`; `RunModify(...)`: policy, compile, log, write guard, decision, receipt, history; shared `Finish`; `CANCELLED` when the token is cancelled |
| `Runs/RunArgs.cs` M | `Mode` accepts `query` and `modify`; `DryRun` (default `true`), `Policy` (`auto`\|`ask`, default `auto`), `AllowReference` (default `false`) |
| `Runs/ToolOp.cs` N | `op: tool`: routes `args.name` by prefix (`audit.` → `AuditOp`, `history.` → `HistoryOp`); `BAD_REQUEST` listing the names otherwise |
| `Runs/AuditOp.cs` M | becomes `IToolHandler` (`Prefix = "audit."`), with no other change |
| `Runs/HistoryOp.cs` N | `history.record {history_id?, reason}` and `history.list {limit}` on `RunJournal.History` of the active document |

### `addin/src/Rift.Core`

| File | Role |
|---|---|
| `Jobs/Job.cs` M | `CancellationTokenSource`; `Token`; `Cancel()`; `CancelRequested` |
| `Jobs/JobTable.cs` M | `TryCancel(job) → queued (finished CANCELLED) \| running (token cancelled) \| done` |
| `Protocol/Ops/JobOp.cs` M | `args.cancel: true` → `TryCancel`, answer `{job_id, state, cancel_requested}` |
| `Journal/RunJournal.cs` M | `AppendHistory(key, JsonObject line)`, `ReadHistory(key, limit)`, `AttachReason(key, historyId?, reason)`; `history/` folder next to `runs/`; redacted |

### `addin/src/Rift.Revit`

| File | Role |
|---|---|
| `Guard/WriteGuard.cs` N | `IWriteGuard`: named group on the target, read groups elsewhere, collection of ids by category, blocks, `FailuresProcessing` (ADR-010), `DialogBoxShowing` (ADR-009); `Disarm(keep)`: `Assimilate()` or `RollBack()` on the target, `RollBack()` elsewhere |
| `Guard/AskDialog.cs` N | `IAskDialog`: selection of the touched elements, `TaskDialog` `rift.ask` Keep/Discard (Discard by default), selection emptied again |
| `Ops/RevitRunHost.cs` M | `CreateWriteGuard()`, `Ask` |
| `Ops/ContextOp.cs` M | `policy {read_only: false, milestone: "M2", run_modes: [query, modify], document_class, write_policy}` |
| `Host.cs` M | `ToolOp(AuditOp, HistoryOp)`; `RunJournal` with `history/` |

### `server/src/rift_mcp`

| File | Role |
|---|---|
| `lint.py` N | `lint(script) → LintReport(errors, warnings)`: parso 3.6 (syntax), `async`/`await`, variable annotations, `OpenAndActivateDocument`, `clr`, processes/sockets/ctypes, `.IntegerValue`, `ElementId(<int>)`, modal dialogs, `doc.Save/Close/Sync`, `IFailuresPreprocessor` |
| `tools/run_modify.py` N | `RunModifyInput`; `run_modify(client, args)`: `EXPECTED_DOCUMENT_REQUIRED`, lint → `LINT_ERROR`, compile, run `modify`; returns `run`, `lint {warnings}` |
| `tools/history.py` N | `record_change`, `get_change_records` → `op: tool history.*` |
| `tools/jobs.py` N | `cancel_job(job_id)` → `op: job {cancel: true}` |
| `server.py` M | the four tools, `change` prompt |
| `registry.py` M | `CURRENT_WAVE = "M2"`, statuses |

## Call stack

**`run_modify`**: `server.run_modify` → `lint.lint` → `pipe.call(compile)` → `pipe.call(run {mode: modify})` → `RunQueryOp.Execute` → `RunArgs.Mode/DryRun/Policy` → `CheckExpectedDocument` (mandatory) → `WritePolicy.Decide(target.DocumentClass, …)` (refusal before compilation) → `engine.Compile` → `RunJournal.Begin` → `host.CreateWriteGuard()` → `guard.Arm(title)` → `engine.Run(…, job.Token)` → `guard.Changes` (snapshot before any rollback) → decision (`keep`): error/timeout/cancellation/`FailureRolledBack` → false; `dry_run` → false; `auto` → true; `ask` → `host.Ask.Ask(title, changes)` → `guard.Disarm(leftovers, keep)` → `Finish` (outcome `committed` \| `rolled_back` + `reason`, `changes`, `history_id`) → `RunJournal.AppendHistory` → `RunJournal.End` → card.

**`cancel_job`**: `server.cancel_job` → `pipe.call(job {job_id, cancel: true})` → `JobOp` → `JobTable.TryCancel` → running: `job.Cancel()` → `TraceDeadline` sees the token at the next trace → `KeyboardInterrupt` → `run.TimedOut` + token cancelled → outcome `cancelled`, `RollBack`.

## Tests

### xUnit (without Revit)
1. `WritePolicyTests`: the ten combinations (class × policy × `allow_reference`) of ADR-009.
2. `RunModifyOpTests` (real engine, fake write guard, fake host): (a) `expected_document` missing → `EXPECTED_DOCUMENT_REQUIRED`, nothing is compiled; (b) `unmarked` document → `SANDBOX_REQUIRED` refused before the guard; (c) dry run (default): a script that "modifies" the fake document → `rolled_back / dry_run`, receipt filled in, guard `keep = false`; (d) `dry_run: false`, `auto` → `committed`, `keep = true`, `history_id = run_id`, one history line written; (e) `ask` with a fake "Keep" dialog → `committed`; "Discard" → `rolled_back / user_discarded`; (f) `unsaved` + `auto` requested → `policy_applied: ask`; (g) script error → `SCRIPT_ERROR`, `keep = false`, `outcome: rolled_back` in the details; (h) timeout → `TIMEOUT`, rollback; (i) simulated Revit failure (`FailureRolledBack`) → `rolled_back / revit_failure` even without a dry run; (j) `ask` with no dialog possible (`host.Ask` null) → `BAD_REQUEST`; (k) transaction left open (leftover) → `rolled_back / open_transaction_left`.
3. `ToolOpTests`: routing `audit.*` / `history.*`, unknown name listing everything.
4. `HistoryTests`: `AppendHistory` + `ReadHistory` (order, limit, redaction), `AttachReason` on the last line and on a given line, `history.record` without history → `BAD_REQUEST`.
5. `JobCancelTests`: cancellation while queued → `CANCELLED` without execution; while running → token cancelled, the looping script stops, outcome `cancelled`; finished → no effect.
6. `RunQueryOpTests` unchanged (query mode does not move).

### pytest
7. `test_lint.py`: each rule on a minimal script; a clean script returns nothing; f-string accepted.
8. `test_run_modify.py`: `EXPECTED_DOCUMENT_REQUIRED` without sending; `LINT_ERROR` without sending; `lint: false` logged in the args; dry run by default; `committed` relayed with `changes`; `SANDBOX_REQUIRED` relayed as a refusal; `accepted` → `job`.
9. `test_history.py`, `test_jobs.py`: envelopes sent, answers relayed.
10. PipeHost integration: `run_modify` end to end with a fake write guard (dry run then `committed`), `cancel_job` on a looping script.

### Acceptance in Revit (SANDBOX copy, recorded in `00-status.md`)
11. Criteria 1-5 of gate 1; benchmark scenarios 4, 5, 6, 7; card on `committed`, `rolled_back`, `SANDBOX_REQUIRED`.

## Uncertainties

1. **`TransactionGroup.Assimilate()`** does merge all of the script's transactions into one undo entry named like the group — checked in the API documentation, to be confirmed in acceptance (criterion 1).
2. **`DialogBoxShowing` and `OverrideResult`**: the API does not say which buttons the dialog carries; `Cancel(2)` is tried first (ADR-009) and the real result is only known in acceptance. Autopilot default: a single attempt, logged.
3. **`DocumentChanged` during `Assimilate`/`RollBack`**: unsubscribe **before** (like the read guard), otherwise the rollback would count as a write.
4. **Cancellation token and trace**: `TraceDeadline` only looks at the token every 64 events: a script stuck in a long .NET call is only cancelled on return. Documented.
5. **History key** of an unsaved document: SHA-256 of the title (autopilot default), which mixes two unsaved documents with the same name — acceptable for a session history.
