# Status: M6 — RIFT in AutoCAD

Folder opened on 2026-10-29. Starting question: "could you connect RIFT to AutoCAD?". Feasibility answer given in session: yes, the core of RIFT (signed pipe, lease, log, jobs, script policy) does not depend on Revit; it needs a second entry point loaded in AutoCAD and a tool set specific to the drawing.

- Gate 1 — Product: APPROVED 2026-10-29 (option "one installation, two applications" chosen)
- Gate 2 — Architecture: APPROVED 2026-10-29 (the 8 points as proposed; no pause at this milestone)
- Gate 3 — Design: APPROVED 2026-10-29
- Gate 4 — Slice plan: APPROVED 2026-10-29 — slice 1 opened

## Slices
- [x] Slice 1 — tracer bullet: AutoCAD `get_context` through the real pipe, loader + isolated context, `list_targets` shows Revit and AutoCAD; evidence of "one undo entry" (2026-10-29, accepted in AutoCAD 2026 build 25.1.122; measurements in ADR-039 **Evidence**)
- [x] Slice 2 — `run_query` in AutoCAD under a host profile and read guard (2026-10-29, accepted: 8 checks out of 8 of `tools/prototypes/acad_query_check.py`)
- [ ] Slice 3 — typed reads: `acad_describe_drawing` and the 5 list tools
- [ ] Slice 4 — guarded writes: layers and units (`run_modify`, `acad_map_layers`…)
- [ ] Slice 5 — title blocks and simple creation
- [ ] Slice 6 — deletions confirmed in the chat
- [ ] Slice 7 — drawings and PDF
- [ ] Slice 8 — installation, busy state, full multi-application
- [ ] Slice 9 — acceptance, documentation, Revit acceptance

## Decisions carried to the log
(none for now — the repository's log is `docs/DECISIONS.md`, format ADR-NNN)

## For a fresh session
- Milestone number: M6. The folder was called `m5-autocad` until 2026-10-29; renumbered at the end of slice 1, M5 already being the README's "ribbon and in-Revit UI" milestone. Earlier commits still say "M5".
- Survey done on 2026-10-29: AutoCAD 2026 is installed on the development machine with its .NET API; `Rift.Core` does not reference Revit; in `Rift.Scripting`, only `CSharp/CSharpEngine.cs`, `CSharp/CSharpPolicy.cs` and `CSharp/CheckpointRewriter.cs` cite the Revit API; `Rift.Revit` and `Rift.Addin` are Revit-specific.
- Gate 1 decided on 2026-10-29: RIFT becomes multi-application (one installation, the assistant sees Revit and AutoCAD, same Heimdall/Loki modes).
- Gate 2 written on 2026-10-29: host profile in `Rift.Scripting`, new project `Rift.AutoCAD` + loader, `acad_*` tools, additive protocol 2.1; 8 points to decide and 3 uncertainties for the tracer bullet listed at the end of `02-architecture.md`.
- Gate 3 written on 2026-10-29: `HostProfile`, 20 `acad_*` tools (16 scripts + PDF export + 3 drawing operations), server-side `resolve_target`, 14 automated tests and 11 acceptance checks, the 6 least certain decisions at the end of `03-design.md`.
- Slice 1, deviations from the plan found while coding (2026-10-29):
  - no `A26` configuration: a single AutoCAD version, so `Rift.AutoCAD` and its loader build in every configuration of the solution (`Release R26` included) and are dropped into `addin/dist/acad-2026/RIFT.bundle`; CI checks their hashes;
  - `AutoCAD.NET` package **25.1.0** (net8.0): 25.1.1 targets net10.0 only and does not match the machine's AutoCAD 2026 (.NET 8, build 25.1.122);
  - the "document changed" refusal reuses the existing code `DOCUMENT_MISMATCH` instead of a new `DOCUMENT_CHANGED`;
  - `ExecuteInCommandContextAsync` returns an awaitable `DocumentCollection.ExecutionResult` (not a `Task`); jobs start from the main thread's `Dispatcher` captured at startup (priority `ApplicationIdle`), retried every 250 ms as long as AutoCAD is not idle;
  - the undo prototype is a `probe.*` operation of the add-in (refused outside a SANDBOX drawing, absent from the MCP tools) driven by `tools/prototypes/acad_undo_probe.py`; it will disappear or become a `selftest` check once ADR-039 is complete.
- Slice 1, acceptance results (2026-10-29) — to carry into the following slices:
  - the three uncertainties of gate 2 are lifted: a job that writes = one undo entry (named `EXECUTEFUNCTION`, not the title); a transaction is possible on a non-active drawing under `LockDocument`; isolated context and IronPython as expected;
  - **every job in command context leaves an undo entry and writes two `*Annuler*`** (French install): reads must declare `MayWrite = false` (`IOperationHandler`, `IToolHandler`); in slice 2, `run_query` (query mode) and the `# rift-tool: read` tools declare it;
  - `SendStringToExecute` is lost from the command context: sending a command is an application-context operation;
  - the Claude Code sandbox blocks writing to `%APPDATA%`: the development deployment runs outside the sandbox; `Copy-Item -Path` reads the brackets of the repository path as a pattern — `setup.ps1` must be checked on this point in slice 8;
  - a test drawing must carry the exact marker (`SANDBOX`…); a typo classifies it as "unmarked".
- Slice 2, acceptance results (2026-10-29) — to carry into the following slices:
  - AutoCAD's object events only fire when a transaction is committed: a guard that rolls back must read `TransactionManager.GetAllObjects()` (new, modified, erased) before rolling back; same method for the write guard's receipt (slice 4);
  - `TopTransaction` returns a new object on each call: never compare by reference; roll back through the owning object; a `Transaction` object of a finished transaction must never reach the finalizer (AutoCAD crash observed once);
  - a rolled-back write sets `DBMOD` to 1: criterion A2 is measured on reads only, and `WRITE_IN_QUERY` is authoritative for A3;
  - decision no. 4 of gate 3 decided: the AutoCAD list refuses `DocumentManager` instead of `Add`, and leaves out per-object events (`Modified`, `Erased`…), too common as names; the sentinel between two runs stops a handler left on an object;
  - AutoCAD scripts read through `db.TransactionManager.TopTransaction` (the guard's transaction); `tx` is not provided.
- Maintainer's rule: never remove an existing element without an explicit request. Hence: `acad_map_layers` never removes an emptied layer; removal goes through `acad_purge`, confirmed in the chat.
- Public repository: no organisation, client, project or template name, nor any machine path, in these documents.
