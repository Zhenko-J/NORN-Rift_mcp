# Architecture: M2 — guarded writes

Drafted on 2026-10-13 (autopilot, to be validated). It builds on the M1 code as it stands at commit `9d10ca4`.

## Existing code read

| File | Today (M1) | What M2 does with it |
|---|---|---|
| `Rift.Scripting/Runs/RunQueryOp.cs` | `op: run` in `mode: query`: timeout invariant, compile, log, read guard, rollback, result | becomes the only handler of `run` for both modes: the `modify` path shares compile, log, bounded outputs, `result_ref`; it differs by the guard (write), the policy, the final decision and the receipt |
| `Rift.Scripting/Runs/IRunHost.cs` (`IRunGuard`, `GuardReport`, `RunTarget`, `IRunHost`) | abstract read guard, faked in the tests | + `IWriteGuard` (named target group, Keep/Discard decision, receipt), `ChangeReceipt`, `IAskDialog`; `IRunHost.CreateWriteGuard(title)` and `IRunHost.Ask` |
| `Rift.Revit/Guard/ReadGuard.cs` | groups always rolled back, blocking events, `FailuresProcessing` | unchanged; `WriteGuard` is its write counterpart (same event skeleton) |
| `Rift.Core/Policy/DocumentClassifier.cs` | document class by file name | read by the write policy (`WritePolicy`, pure function) |
| `Rift.Core/Jobs/Job.cs`, `JobTable.cs`, `Protocol/Ops/JobOp.cs` | job table, `op: job` reads the state | `Job` carries a `CancellationTokenSource`; `op: job` with `cancel: true` cancels (queued → `CANCELLED` without execution; running → token cancelled, the script stops at the next trace) |
| `Rift.Core/Journal/RunJournal.cs` | one folder per run, index, purge | + history per document (`history/<key>.jsonl`): `run_modify` receipts, reason attached by `record_change` |
| `Rift.Scripting/Runs/AuditOp.cs` | every `op: tool` (presets) | becomes a tool handler behind `ToolOp`, which routes `audit.*` and `history.*` |
| `Rift.Revit/Ops/ContextOp.cs` | `policy {read_only: true, milestone: M1, run_modes: [query]}` | `read_only: false`, `M2`, `[query, modify]`, document class and the policy that would apply |
| `server/src/rift_mcp/tools/run_query.py` | compile then run in query | `run_modify.py`: lint (ADR-017) then compile then run in modify; `history.py`, `jobs.py` |
| `server/src/rift_mcp/registry.py` | `CURRENT_WAVE = "M1"` | `M2`; `run_modify`, `record_change`, `get_change_records`, `cancel_job` become `implemented`; `change` prompt implemented |

## What it touches

**Add-in** — `Rift.Scripting` (without Revit): `WritePolicy`, `ChangeReceipt`, `IWriteGuard`, `IAskDialog`, the `modify` path of `RunQueryOp`, `ToolOp`, `HistoryOp`. `Rift.Core`: `Job.Cancel`, `JobOp` (cancel), `RunJournal` (history), `ErrorCodes` (nothing new: `CANCELLED`, `SANDBOX_REQUIRED`, `EXPECTED_DOCUMENT_REQUIRED` exist). `Rift.Revit`: `WriteGuard`, `AskDialog`, `RevitRunHost` (write guard, dialog), `ContextOp`, `Host` (wiring, `history/`).

**Server** — `lint.py` (parso), `tools/run_modify.py`, `tools/history.py`, `tools/jobs.py`, `server.py` (four tools, `change` prompt), `registry.py`.

**Outside code** — `docs/PROTOCOL.md` (`run` in `mode: modify`, `job` with `cancel`, `tool: history.*`), ADR-031 (M2 decisions not covered), README/pamphlet regenerated, SECURITY.md (status), CHANGELOG.

**No Notion page, no reference file**: M2 only writes into SANDBOX copies (or, on the user's explicit decision in Revit, an unsaved or reference document).

## End-to-end flow (`run_modify`)

1. **Server.** `run_modify(script, title, expected_document, dry_run=True, policy="auto", allow_reference=False, lint=True, timeout_s)`: `expected_document` mandatory (otherwise `EXPECTED_DOCUMENT_REQUIRED` without sending anything); parso lint (errors → `LINT_ERROR` with the findings, nothing is sent; warnings returned with the result); `op: compile`; `op: run {mode: modify, dry_run, policy, allow_reference, title, inputs, timeout_s}` with `expected_document`.
2. **Add-in, before anything.** Timeout invariant; active document present and matching `expected_document` (`NO_DOCUMENT`, `DOCUMENT_MISMATCH`); **policy** (ADR-009, pure function): `sandbox` → requested policy (`auto` by default); `unsaved` → `ask` forced; `reference` → `ask` forced if `allow_reference`, otherwise `SANDBOX_REQUIRED`; `unmarked` → `SANDBOX_REQUIRED`. Every refusal is `refused`, before compilation.
3. **Run.** Compile; log; `WriteGuard.Arm(title)`: `TransactionGroup` **named `Agent: <title>`** on the target document, "read" groups (always rolled back) on the other open documents, events: `DocumentChanged` (collects added/modified/deleted by category on the target, counts the transactions; a write elsewhere is noted `other_documents`), save/save-as/close/sync/export pre-events cancelled and named, `FailuresProcessing` (ADR-010: warnings deleted, errors → silent rollback, `revit_failure`), `DialogBoxShowing` (ADR-009: the script's dialogs overridden `Cancel(2)`, logged; the `rift.ask` dialog is ours and goes through). The engine executes with the job's cancellation token.
4. **Decision.** After the script: transaction left open → rolled back, `open_transaction_left`; error / timeout / cancellation / Revit failure → **RollBack** (`rolled_back`, reason); otherwise `dry_run` → **RollBack** (`rolled_back`, `dry_run`); otherwise `auto` → **Assimilate** (`committed`, one undo entry); otherwise `ask` → selection of the touched elements, `TaskDialog rift.ask` Keep / Discard (Discard by default) → Assimilate or RollBack (`user_discarded`). The groups of the other documents are always rolled back.
5. **Receipt.** `changes {added, modified, deleted, transactions, by_category {category: {added, modified, deleted}}, samples [{id, category, name}] (≤ 20)}`, `history_id` (= `run_id`), `other_documents`, `dialogs`, `failures`, `policy_applied`, `dry_run`, `blocked`, `result`, `stdout`… A line is appended to `history/<document key>.jsonl` (key = SHA-256 of the path, title redacted) for every run in `modify`, dry run included.
6. **Next.** `record_change(reason, history_id?)` completes the last line (or the given one); `get_change_records(limit)` reads them for the active document; `cancel_job(job_id)` cancels a running job (`CANCELLED`, everything rolled back) or a queued one.

Threads unchanged: pipe, Revit API (run, Keep/Discard dialog, card), CPython server. The `ask` dialog is modal **inside the job**: the card is not shown on top of it (ADR-023); the pipe answers `accepted` and the client follows the job.

## Revit data and parameters

Read: `Document.PathName` (class), `DocumentChangedEventArgs.GetAddedElementIds/GetModifiedElementIds/GetDeletedElementIds` (receipt), `Element.Category.Name`, `Element.Name` (samples, sanitised ADR-020). Written: only what the assistant's script writes, under the `Agent: <title>` group; the selection (`Selection.SetElementIds`) during the `ask` dialog, then emptied again. Nothing is written into the model by RIFT itself.
