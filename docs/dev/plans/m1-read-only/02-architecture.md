# Architecture: M1 — read-only end to end

Draft of 2026-10-09, written after reading the M0 code. It only becomes gate 2 once gate 1 is approved.

## Existing code read

| File | What it does today (M0) | What M1 does with it |
|---|---|---|
| `addin/src/Rift.Addin/App.cs`, `RiftLoadContext.cs`, `StatusCommand.cs`, `ProbePythonCommand.cs` | bootstrap: isolated load context `rift`, loads `Rift.Revit` through reflection (`Start`, `Stop`, `Status`, `ProbePython`), "RIFT" panel of the "NORN" tab (Status, Probe Python) | unchanged except: `Status` also returns the connected client; a 3rd reflected member `SetActivityCard(bool)` for the card switch; the Probe Python button stays (diagnostics) |
| `addin/src/Rift.Revit/Host.cs` | log `addin-<pid>.log`, proof of the isolated context | becomes the assembly point: secret, discovery file, listener, dispatcher, card |
| `addin/src/Rift.Revit/ProbePython.cs` | prototype P-D4 (engine, trace, timeouts) | kept as is; its self-test "trace events > 0" is reused at startup (ADR-016) |
| `addin/src/Rift.Core/Transport/FrameHeader.cs` | serialisation/parsing of frame headers (tested) | reused by the listener |
| `addin/src/Rift.Core/Security/HmacSigner.cs` | mac, proof, constant-time comparison, secret, nonce (tested on the shared vectors) | reused by the listener |
| `addin/src/Rift.Core/Protocol/ErrorCodes.cs`, `ProtocolVersion.cs` | add-in error codes, `RIFT/1`, limits | completed (`TIMEOUT_UNAVAILABLE`, `JOB_NOT_FOUND`, `WRITE_IN_QUERY`) |
| `addin/src/Rift.Scripting/IScriptEngine.cs`, `Python/IronPythonEngine.cs`, `Python/PyResultConverter.cs` | IronPython 3.4.2 engine: `Compile`, `Run` with a deadline through tracing, `NarrowBareExcept`, DLR → JSON conversion | reused; addition of the `__import__` guard (ADR-016, "import clr works") and of the `DB`, `UI`, `System`, `eid` variables of the ADR-015 namespace |
| `addin/tests/Rift.Tests/*` | xUnit: HMAC vectors, headers, engine, architecture | extended (listener against a fake dispatcher, lease, nonces, discovery, preset collector) |
| `addin/tests/Rift.PipeHost/Program.cs` | stub | hosts the real `PipeListener` with a dummy dispatcher; exercised by the CPython client in CI |
| `server/src/rift_mcp/transport/{signing,frames,pipe}.py` | synchronous named pipe client, signed, checking the pid and the proof (P-D3) | reused as is, called from a worker thread |
| `server/src/rift_mcp/cli.py` | skeleton (`serve`, `install`, … "not implemented") | `serve` and `install claude` implemented; `schemas --check`/`permissions --check` become real |
| `docs/PROTOCOL.md`, `shared/schemas/test-vectors/hmac.json` | protocol 1.0 (frames, ops, envelopes, codes) | normative; `shared/schemas/transport-pipe.md` cited by ADR-001 does not exist yet → written at gate 3 |
| `install.ps1`, `.github/workflows/ci.yml` | per-user installation, CI build/test/stage | unchanged; CI adds the PipeHost ↔ CPython client test |

Useful finding: the parity chain (`p8_tableaux.py` → `p9_comparatif.py`, outside the repository) reads **only** `00_TOUT.json` (`document`, `generated`, `langue`, `data.<domaine>`) and compares CSV files per domain; the `_generated` keys are not compared. Parity is therefore decided on the keys and values of `data`, not on the timestamp.

## What it touches

**Add-in (`addin/`)** — new components, all in the isolated context:

- `Rift.Core` (without Revit, testable): `PipeListener` (ADR-001), `SecretStore` + `DiscoveryFile` (ADR-003), `NonceCache` (ADR-002), `Lease` (ADR-004), `JobTable` (ADR-008), `RequestRouter` (decoding of the envelope, choice of the op), `JsonCodec` (ADR-015), `Config` (`%LOCALAPPDATA%\rift\config.json`: `activity_card`, sandbox markers, agent patterns), `RunJournal` (ADR-005, redacted).
- `Rift.Revit` (Revit): `Dispatcher` (`IExternalEventHandler` + `ExternalEvent` created in `Host.Start`), `ReadGuard` (read subset of ADR-006/007: transaction groups always rolled back, write detection), `ContextTool` (`op: context`), `QueryRunner` (`op: run`, `mode: query` only), `AuditPresets` (six embedded Python scripts + in-memory collector), `ActivityCard` (non-modal WPF window), `StatusText`. `UseWPF` switches to `true` in `Rift.Revit.csproj`.
- `Rift.Scripting`: `__import__` guard, full namespace, `IResultCollector` (replaces the presets' file writing).
- `Rift.Tests`, `Rift.PipeHost`.

**Server (`server/`)**: `discovery.py` (instances, choice of the target, `psutil` check), `client.py` (lease, renewal, server codes), `tools/` (`get_context`, `run_query`, `audit_template`), `registry.py` (`ToolSpec` + `risk`, ADR-012), `server.py` (MCP stdio on the `mcp` SDK), `install.py` (`install claude`), `lint.py` (M2: only `compile` on the add-in side serves as truth in M1).

**Outside the code**: `docs/DECISIONS.md` (ADR-023 activity card, ADR-024 presets and parity, amendment of ADR-008 for the creation of events in `Host.Start`), `docs/PROTOCOL.md` (added codes, `op: tool` restricted to `audit.*` in M1), README (generated tool table), CHANGELOG.

**No Notion page, no shared parameters file, no template** is touched: M1 creates nothing in Revit.

## End-to-end flow

1. **Installation.** `pwsh install.ps1 -Years 2026` (Revit closed); `uv tool install rift-mcp` then `rift-mcp install claude`, which registers the server in Claude Code (`claude mcp add --scope user rift -- rift-mcp serve`) and shows what it did. Two commands, no file edited by hand (criterion 4).
2. **Revit startup.** `Host.Start`: loads `config.json`; creates the IronPython engine and runs the trace self-test (0 events → `TIMEOUT_UNAVAILABLE` for every `run`); generates the secret and writes `revit-<pid>.key` then `revit-<pid>.json` (purge of dead pids); creates `ExternalEvent` + handler (valid API context); starts the listening thread of the pipe `\\.\pipe\rift-revit-<pid>`; builds the card (hidden) on Revit's UI thread, owner = main window.
3. **First contact from the assistant.** The MCP server (launched by Claude Code) reads `%LOCALAPPDATA%\rift\instances\*.json`, checks pid + creation date (`psutil`), sends `health` (unsigned), then a signed `lease`. The add-in answers `lease_until_utc` or `LEASE_HELD {holder}`. When the lease is obtained, the card shows "Assistant connected: <client>"; `Status` shows the same holder and the time.
4. **`get_context`.** `op: context` → job queued → `ExternalEvent.Raise()` → `Execute` on the API thread: versions, active document (title, path, classification sandbox/reference/unsaved/unmarked), open documents, active view, selection, levels, policy (`read_only: true` in M1), coexistence (ADR-019) → signed response. The pipe thread waits for the job up to `timeout_s`; if `job.started` is not raised within 30 s → `REVIT_BUSY` with the reason (modal window).
5. **`run_query`.** The server sends `op: compile` (off the API thread; syntax error → line/message, nothing is executed), then `op: run {mode: query, timeout_s}`. In `Execute`: `ReadGuard` opens a `TransactionGroup` on each open modifiable document, subscribes to `DocumentChanged`, `DocumentSaving/SavingAs/Closing/Synchronizing`, `FileExporting`, `ViewExporting` (all cancelled); the engine executes with the cooperative deadline; in `finally`: unsubscription, then **unconditional RollBack** of all groups. Result `{outcome: ok | rolled_back(reason: write_in_query) | error | timeout, result, stdout, stderr, changes, blocked, timing}`. The card shows `run_query · succeeded` or `· refused WRITE_IN_QUERY` etc., same code as the response. The Undo stack stays empty (criterion 3).
6. **Audit (`audit_template`).** `op: tool {name: audit.p1 … audit.p6 | audit.all}`: same path as `run`, but the script is an embedded resource and `dump(name, obj)` feeds an in-memory collector instead of writing under `~/Documents`. `audit.all` chains p1→p5 then the merger (p6: `data` keys, placement of legends), in **a single** job to meet criterion 5, with `report_progress` per script. The server returns the six JSON documents; on request (`write_to`, `ask` tool), it writes them to `<folder>/<document title>/0N_*.json` + `00_TOUT.json` so that `p8`/`p9` run without change.
7. **Second client.** `lease` → `LEASE_HELD {holder: {name, pid, since}}`; the card shows it (criterion 2). Unsigned or badly signed request → `UNAUTHORIZED`, connection closed, nothing is queued.
8. **Shutdown.** `Host.Stop`: closes the listener, deletes `.json`/`.key`, closes the card.

Threads: *pipe* (listening, decoding, signature, waiting for the job), *Revit API = UI* (`Execute`, scripts, card), *CPython server* (asynchronous MCP loop; the synchronous pipe client runs through `anyio.to_thread` so as not to block stdio). A single request in flight (`maxNumberOfServerInstances = 1`); a single job executed at a time.

## Revit data and parameters

**Read (never created or modified)** — exactly the scope of p1-p6:

| Preset | Revit objects read | `data` keys produced |
|---|---|---|
| p1 | `View` (templates, legends), `OST_TitleBlocks` types (`SHEET_WIDTH/HEIGHT`), subcategories of `OST_Lines` (weight, colour, projection pattern), `LinePatternElement` | `gabarits_de_vue`, `legendes`, `cartouches`, `types_lignes`, `motifs_lignes` |
| p2 | `TextNoteType`, `DimensionType` (+ localised `params` and `params_bip`); `doc.Application.Language` | `types_note_textuelle`, `types_cotation` |
| p3 | `FilledRegionType`, `FillPatternElement` | `types_pochage`, `motifs_remplissage` |
| p4 | `ViewSchedule` (definition, fields, filters, sorting), `ScheduleSheetInstance` | `nomenclatures` |
| p5 | `ParameterBindings`, `SharedParameterElement`, `LabelUtils` | `parametres_de_projet`, `inventaire_parametres_partages`, `_resume` |
| p6 | `Viewport` (legends on sheets) | `00_TOUT.json`: `document`, `generated`, `langue`, `resume`, `data` |

`get_context` also reads: `Application.VersionNumber/VersionBuild`, open documents, active view, selection, `Level`. No shared parameter, no category, no GUID is created.

**Written outside Revit** (all under `%LOCALAPPDATA%\rift\`): `instances\revit-<pid>.json` and `.key` (ADR-003), `config.json`, `logs\addin-<pid>.log`, `runs\<utc>-<run_id>\` (ADR-005, redacted: script, request, response). On the server side: audit JSON files only on an explicit `write_to`.

**Porting of the presets from IronPython 2.7 to 3.4** (parity): the scripts are rewritten without changing the keys or the sorts. Pitfalls identified: `sorted(..., key=lambda x: x["name"])` raises `TypeError` in Python 3 if a name is `None` (Python 2 ordered `None` before strings) → key `str(x["name"])` everywhere, as p2/p3 already do; bare `except:` → rewritten as `except Exception` by the engine, which stays correct since the API's .NET exceptions arrive as `Exception`; `"%d,%d,%d" %` and `dict(...)` identical; `os.path.expanduser` unnecessary (collector). Localised values (`category`, `data_type`, `group`, `params`) depend on Revit's language, not on RIFT: parity is measured **on the same machine, same Revit, same document**.

## Dependencies and runtime

| Component | Version | Note |
|---|---|---|
| Revit | 2026.3 (build 26.3.0.37), .NET 8 | single reference of M1; Autodesk's (announced) migration of Revit 2026 to .NET 10 requires recompiling and re-testing loading through the `.addin` manifest as soon as it is installed on the machine; `net10.0-windows` is already planned by `Directory.Build.props` for 2027 |
| Revit API | `Nice3point.Revit.Api.RevitAPI/UI` 2026.3.0, reference only | unchanged |
| WPF | `PresentationFramework` of the shared framework `Microsoft.WindowsDesktop.App` 8 | new: `UseWPF=true` on `Rift.Revit`; resolved in the default context (outside `deps.json`); the card is built **in code, without XAML/BAML** to avoid resolving `pack://` resources by assembly name from an isolated context |
| IronPython | 3.4.2 + StdLib (subset) | unchanged; options `NoAdaptiveCompilation`, `FullFrames`, `Tracing` mandatory |
| .NET SDK | 8.0.400 (`global.json`), C# 12 | unchanged; the `BannedApiAnalyzers` analyser forbids `Process`, network, `Console` in the add-in |
| CPython | ≥ 3.13, `uv` | unchanged |
| `mcp` | ≥ 1.29, < 2 (stdio server, `FastMCP`) | first real use in M1 |
| `pydantic` ≥ 2.9, `psutil` ≥ 6, `anyio` ≥ 4 | — | `parso` stays declared but is only exercised in M2 (lint) |
| Claude Code CLI | `claude mcp add` | `install claude` invokes it; absent → message and file to copy, without automatic editing |
| Parity chain | `p8_tableaux.py`, `p9_comparatif.py`, `openpyxl` (outside the repository) | acceptance oracle, never copied into the repository |

## Points to decide at gate 2 (proposed, to be confirmed)

1. **Activity card in pure WPF code, created on the UI thread through the dispatcher** (no XAML; owner = `MainWindowHandle`; `ShowActivated=false`, `WS_EX_NOACTIVATE`, disappearance by a 6 s timer, update in place). A modal dialog blocks `Execute`, so the card "waits" without extra code. → ADR-023.
2. **Presets = embedded Python scripts executed by the engine with a collector** (not a rewrite in C#): it is the only way to guarantee key-for-key parity without reinterpreting each `try/except` of the original scripts; `audit.all` is a single job. → ADR-024.
3. **Synchronous pipe client in a thread** on the server side rather than `create_pipe_connection`: the P-D3 code exists and is tested; the asynchronous version is an M2+ gain with no effect on the criteria.
4. **`install claude` goes through the `claude` CLI** and never writes `~/.claude.json` itself.
5. **`job`/`accepted` implemented from M1** (minimal job table) because execution is already asynchronous by nature; `cancel` stays in M2.
6. **Codes added to the protocol**: `TIMEOUT_UNAVAILABLE` (trace self-test at 0), `WRITE_IN_QUERY` (rollback reason), `JOB_NOT_FOUND`.
