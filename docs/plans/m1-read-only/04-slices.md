# Slices: M1 — read-only end to end

Gate 4, written on 2026-10-09 and amended the same day for ADR-026 §7 (obligations to close before any listener, slice 3 at the latest). Each slice is vertical (server → pipe → add-in → Revit → back), executable, and ends with a commit with its tests. Test numbers refer to the gate 3 plan. Each slice that touches Revit goes through acceptance on a `SANDBOX` copy; the Revit session is the user's.

## Slice 1 — tracer bullet: `get_context` goes through everything, the card lights up

**What becomes true.** From Claude Code, `get_context` returns the title of the active document and the Revit version, going through the real signed pipe, the real dispatcher in the isolated context, and the activity card shows "Assistant connected" then `get_context · succeeded`.

**Content.** `PipeListener` + `PipeAcl` (simple name only), `RequestAuthenticator` reduced to the mac (time window and nonces accepted as they are), `SecretStore` without rotation, `DiscoveryFile.Write` without purge, `RequestRouter` with `health`, `lease`, `context`; minimal `JobTable` (bounded wait, no `job`); `RevitDispatcher.Create/Enqueue/Execute`; reduced `ContextOp` (title, path, version, build); `ActivityCard` in code with `ShowConnected`/`ShowResult`/`Hide`; server: `discovery.list_instances` + `read_secret`, `RevitClient.call` without renewal, `server.py` with the single tool `get_context`, manual registration in Claude Code.

**Stubbed.** `LeaseOp` always grants; no `psutil`; `BusyProbe` returns `null`; `Status` unchanged; `config.json` ignored (card always on).

**Evidence.** Tests 1, 2 (`health` part), 8 (unknown `op` and `PROTOCOL_MISMATCH` part), 15. In Revit: screenshot of the card and log line `alc=rift` in `Execute` — which removes uncertainties 1 and 2 of gate 3. If either one fails, the indicated fallback is applied **before** slice 2.

## Slice 2 — a single client, and it is the right one

**What becomes true.** Product criterion 2: unsigned request → `UNAUTHORIZED` without execution; replayed nonce, timestamp outside the window, ten failures → rotation; second assistant → `LEASE_HELD {holder}` shown by the card and by Status; the server checks pid and creation date before the first call and renews the lease on each request.

**Content.** `NonceCache`, full `RequestAuthenticator`, `SecretStore.Rotate` + `generation`, `DiscoveryFile` with ACL and purge, full `LeaseManager` with `Granted`, `EnqueueUi`, `StatusReport` (holder, since), `Host.Stop` which deletes `.json`/`.key`; server: `verify_alive`, `choose_target`, `ensure_lease`, codes `NO_TARGET`/`AMBIGUOUS_TARGET`/`TARGET_CHANGED`/`TARGET_BUSY`; `PipeHost` hosts the real listener with `FakeHandler`.

**Evidence.** Tests 3, 4, 5, 7, 16, 18 (lease and transport errors part), 21 (full CI integration). In Revit: benchmark scenarios 10 and 12 replayed and recorded; card on `LEASE_HELD`.

## Slice 3 — `run_query` that cannot damage the model

**What becomes true.** Criterion 3: a free script in read mode runs with the cooperative deadline; any disguised write is rolled back and reported `rolled_back / WRITE_IN_QUERY`; save, export, close during the run are blocked and named; the Undo stack stays empty; a syntax error comes back with its line without executing anything; `import clr` is refused; a script that is too long switches to `accepted {job_id}` and ends with `job`.

**Content.** `CompileOp`, `RunQueryOp`, `ReadGuard` + `DocumentClassifier`, `ImportGuard` and closed subset of the standard library, `Extras` (`DB`, `UI`, `System`, `eid`), `RevitJson` + sanitiser, `RunJournal` + `Redactor`, `JobOp` + retention, real `BusyProbe` (`REVIT_BUSY` naming the modal); **ADR-026 §7**: timeout invariant in `Rift.Scripting` (`Run` refused without a live hook → `TIMEOUT_UNAVAILABLE`), `ExceptNarrower` through the AST (`KeyboardInterrupt`, tuples), `BoundedWriter` 1 MiB and `result_ref` beyond 700 KiB; `RiftConfig` (sandbox markers, `start_timeout_s`); server: `run_query` tool (`compile` then `run`), `wait_job`, `READ_ONLY_MODE` for any `mode ≠ query`.

**Evidence.** Tests 6, 8 (full), 9, 12, 13, 14, 15a, 15b, 15c, 18 (full), 19 (`run_query` part). In Revit: test 23 (empty Undo, `IsModified`, file size and date), benchmark scenarios 3, 8, 9, 11, card on `WRITE_IN_QUERY` and `REVIT_BUSY`.

## Slice 4 — first three inventories at parity

**What becomes true.** `audit_template p1|p2|p3` returns the documents `01_vues_lignes_cartouches`, `02_notes_cotations`, `03_pochages` with the same keys and values as the current scripts; `write_to` writes them where the comparison chain expects them.

**Content.** `IResultCollector` + `MemoryResultCollector`, `dump` exposed to the script, `PresetCatalog`, port of p1-p3 (sort key `str(...)`, `_document`, `_langue`, `_generated` kept), `AuditOp` per preset, `audit_template` tool with `write_to` (risk `ask`), `FIXED_READ_OPS` and registry with `risk`.

**Evidence.** Tests 10, 11 (p1-p3), 17, 19 (`write_to` part). In Revit: first pass of `p8` then `p9` on domains 01 to 07 and 11 to 12 → empty comparison; **as long as it is not empty, slice 5 does not open** (uncertainty 4).

## Slice 5 — full audit in one request

**What becomes true.** Criteria 1 and 5: `audit_template all` produces the six documents including `00_TOUT.json` (merge, summary, legends on sheets) in a single job with progress, the `p9` comparison is empty on the twelve domains, and the duration does not exceed that of the old chain.

**Content.** Port of p4, p5 and of the p6 merge reading the collector, `audit.all` chained with `report_progress`, duration measurement recorded.

**Evidence.** Tests 11 (full), 19 (full). In Revit: tests 24 and 25, results dated in `00-status.md`.

## Slice 6 — installed with one command, M1 acceptance

**What becomes true.** Criterion 4: `rift-mcp install claude` registers the server through the `claude` CLI or shows the command and the block to paste; `permissions --format claude` and `schemas` are generated from the registry and checked in CI; the Status button can turn off the card and `config.json` remembers it; `doctor` says which instance is seen and why not.

**Content.** `install.py`, real `cli.py`, effective `schemas --check`/`permissions --check`, README tool table generated, `SetActivityCard` + `StatusCommand` with a command link, `shared/schemas/transport-pipe.md`, CHANGELOG, `addin/README.md`, final `docs/PROTOCOL.md`; **ADR-026 §7**: `SHA256SUMS.txt` produced by `Stage` and checked in CI, ADR-002/004/008 rewritten for the pipe transport, README and SECURITY.md saying what is implemented and what is designed.

**Evidence.** Tests 15d, 17 (generation), 20. In Revit: full test 22 (card on each scenario), installation from an "empty" machine simulated by `install.ps1 -Uninstall` then reinstallation and `install claude`; the five criteria of gate 1 ticked with their measurements in `00-status.md`. Close of M1 and review of the stop rule (2 × 24 person-days).

## Out of scope

- `run_modify`, dry run, Keep/Discard, `auto`/`ask` policy, `parso` lint, job `cancel`: M2.
- HTTP fallback (`HttpListener`), asynchronous transport on the server side, code signing, MSI: v1.1 or later.
- Revit versions other than 2026, assistants other than Claude Code (Claude Desktop remains a documentation line), export to Notion or a spreadsheet, merged report: outside M1.
- Any copy of the extraction scripts into the repository: they are the oracle, the presets are their port.
