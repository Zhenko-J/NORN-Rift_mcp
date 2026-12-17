# Architecture: M6 — RIFT in AutoCAD

Written on 2026-10-29 after reading the code at commit `34a6960`. Gate 1 approved: one installation, two applications.

## Existing code read

| File | What it does today | What M6 does with it |
|---|---|---|
| `addin/src/Rift.Core/**` (transport, security, lease, jobs, log, router, discovery, policy) | core with no reference to Revit, tested outside Revit | **reused as is** by the AutoCAD side; a few names to make neutral (see "What is Revit-specific in the core") |
| `Rift.Core/Protocol/RequestRouter.cs` | decodes, authenticates, handles the lease, queues the job on the API thread through `IJobRunner`, returns `REVIT_BUSY` if the job does not start | reused; the busy code becomes a host parameter (`REVIT_BUSY` stays for Revit) |
| `Rift.Core/Discovery/DiscoveryFile.cs`, `InstanceInfo.cs` | `instances\revit-<pid>.json` + `.key`, field `revit_version` | parameterised prefix (`acad-<pid>`) and additive fields `host`, `host_version` |
| `Rift.Scripting/Runs/IRunHost.cs` | host contract of a script: target, added variables, converter, read guard, write guard (one undo entry), dialog | **the AutoCAD entry point**: an `AcadRunHost` implements it like `RevitRunHost` |
| `Rift.Scripting/Runs/RunQueryOp.cs` (747 lines) | the whole path of a `run`: policy, compilation, guard, timeout, receipt, dry run, log, Heimdall/Loki | reused without a fork; the few "Revit" phrases become the host's name |
| `Rift.Scripting/Python/*` (IronPython 3.4 engine, import guard, policy) | generic engine; `ImportGuard` only allows the `System` and `Autodesk` roots | reused; the `Autodesk` root already covers `Autodesk.AutoCAD.*` |
| `Rift.Scripting/ScriptPolicy.cs`, `Runs/BlockedCalls.cs` | refused names: deferred members + **Revit events**; blocked calls detected by an expression on `Autodesk.Revit.DB.Document.(Save|Close|…)` | extracted into a **host profile**; the Revit profile takes the current values unchanged, the AutoCAD profile has its own |
| `Rift.Scripting/CSharp/CSharpEngine.cs`, `CSharpPolicy.cs`, `CheckpointRewriter.cs` | Roslyn; `CSharpHostShape.Revit(...)` sets the `using`s, the parameters `doc, uidoc, uiapp, app` and the allowed namespaces; Revit transaction types are detected for checkpoints | `CSharpHostShape` already exists as an abstraction: add `CSharpHostShape.AutoCad(...)`; namespaces and transaction types move into the host profile |
| `Rift.Scripting/Tools/TypedToolCatalog.cs` + `Tools/*.py` (66 scripts) | typed tools = embedded Python scripts on the Revit API | catalogue parameterised by host; new AutoCAD scripts in a separate folder |
| `Rift.Scripting/Presets/*` | Revit template audits p1-p6 | not concerned (nothing for AutoCAD) |
| `Rift.Revit/Host.cs` (559 lines) | assembles config, secret, discovery, dispatcher, engine, log, router, listener, ribbon, card | **model** for `Rift.AutoCAD/AcadHost.cs`; nothing changes in it |
| `Rift.Revit/Dispatch/RevitDispatcher.cs`, `BusyProbe.cs` | a single `ExternalEvent` that runs jobs on the API thread; "modal window" probe | AutoCAD equivalent to write (`AcadDispatcher`) |
| `Rift.Revit/Guard/ReadGuard.cs`, `WriteGuard.cs` | transaction groups rolled back or assimilated, document events, receipt | AutoCAD equivalents to write on the drawing database's transactions |
| `Rift.Addin/App.cs`, `RiftLoadContext.cs` | Revit loader: isolated load context `rift`, loads `Rift.Revit` by reflection | same pattern for an AutoCAD loader; `RiftLoadContext` is copied unchanged (loader code, no dependency) |
| `Rift.Ui/*` | Revit WPF windows (status, activity card) | not used in AutoCAD (gate 1: no interface) |
| `server/src/rift_mcp/discovery.py` | reads `revit-*.json`, checks the pid, `choose_target` → `AMBIGUOUS_TARGET` as soon as there are two instances | also reads `acad-*.json`; `Instance.host`; target choice by host |
| `server/src/rift_mcp/registry.py` (`ToolSpec`) | 1,138 lines: each tool with wave, set, risk, remote op | `hosts` field added; AutoCAD tools declared separately |
| `server/src/rift_mcp/server.py`, `client.py`, `mode.py` | exposes the tools, holds the lease, Heimdall/Loki, confirmation in the chat | reused; routing by host and `WRONG_HOST` refusal |
| `setup.ps1`, `install.ps1` | drops the add-in into `%APPDATA%\Autodesk\Revit\Addins\<year>\` | AutoCAD step added, skipped if AutoCAD 2026 is absent |
| `addin/Directory.Build.props` | configurations `Release R26` → `net8.0-windows`, `RevitVersion` | AutoCAD configuration added (`Release A26`) |

**Findings the feasibility rests on.**
- AutoCAD 2026 (R25.1) runs on **.NET 8**, like Revit 2026 (`acdbmgd.runtimeconfig.json`: `net8.0`, `Microsoft.WindowsDesktop.App 8.0`). Same compilation target, same IronPython engine, same Roslyn.
- `Rift.Core` does not reference Revit. In `Rift.Scripting`, the coupling to Revit is limited to `ScriptPolicy.RevitEvents`, the `BlockedCalls` expression, `CSharpPolicy` (namespaces), `CSharpHostShape.Revit` and the transaction types of `CheckpointRewriter`. Everything else already goes through `IRunHost`.

### What is Revit-specific in the core

To make neutral **without changing anything for Revit** (criterion 6):

| Element | Today | M6 |
|---|---|---|
| `ErrorCodes.RevitBusy` | only busy code | unchanged for Revit; AutoCAD returns `ACAD_BUSY` (minor protocol addition) |
| `DiscoveryFile` | hard-coded `revit-` prefix | prefix passed to the constructor; Revit keeps `revit-` |
| `InstanceInfo.revit_version` | only version field | kept; `host` (`revit` or `autocad`) and `host_version` added; absent = `revit` |
| `PauseGate.Message`, phrases of `BakedStore`, `RunQueryOp` | "in Revit" | "in <host>"; Revit text identical |
| `Coexistence` | patterns of MCP add-ins for Revit, pyRevit | patterns per host; AutoCAD list empty at first, completed by `config.json` |

## What it touches

**Add-in (`addin/`)**

- **`Rift.Scripting`**: a `HostProfile` (refused names, blocked calls, C# namespaces, transaction types, display name) replaces the Revit constants; `HostProfile.Revit` takes their exact values. `CSharpHostShape.AutoCad`. `TypedToolCatalog` filtered by host. New scripts `Tools/AutoCad/*.py`.
- **`Rift.AutoCAD`** (new, AutoCAD references only):
  - `AcadHost`: same assembly as `Rift.Revit/Host.cs`, without ribbon or card; `RIFTSTATUS` command (text on the command line).
  - `AcadDispatcher` (`IJobRunner`): job queue run in **command context** (`DocumentCollection.ExecuteInCommandContextAsync`), so that a kept change is a command, hence one undo entry; busy probe (command in progress, modal box).
  - `AcadRunHost` (`IRunHost`): target = active document (path, title, SANDBOX/reference class via `DocumentClassifier`), added variables `DbS` (`DatabaseServices`), `Geo` (`Geometry`), `Acad` (`ApplicationServices`), `System`, `h` (handle → `ObjectId`), converter `AcadJson`.
  - `AcadReadGuard` (`IRunGuard`): top-level transaction **always rolled back** on each open database, listening to `ObjectAppended / ObjectModified / ObjectErased` to detect a write; forbidden saving, closing, plotting and commands detected and cancelled.
  - `AcadWriteGuard` (`IWriteGuard`): top-level transaction named within the RIFT command; receipt by layer and by object class; committed (kept) or rolled back (dry run, refusal, failure).
  - `AcadJson`: `ObjectId` → handle, `Point3d` → `[x, y, z]`, `Extents3d`, colours, units.
- **`Rift.AutoCAD.Bootstrap`** (new, the loader loaded by AutoCAD): `IExtensionApplication` that creates the isolated context and loads `Rift.AutoCAD` by reflection, like `Rift.Addin`.
- **AutoCAD bundle**: `RIFT.bundle\PackageContents.xml` (load at startup, `SeriesMin="R25.1" SeriesMax="R25.1"`, full `AutoCAD*` platform — LT has no .NET and will not load it).
- **`Rift.Tests`**: host profiles (the Revit profile returns exactly the old lists), multi-host discovery, filtered catalogue; **`Rift.PipeHost`** gains a fake AutoCAD host for the server's end-to-end test in CI.

**Server (`server/`)**

- `discovery.py`: reads `revit-*.json` and `acad-*.json`; `Instance.host`.
- `registry.py`: `ToolSpec.hosts` (default `("revit",)`, so nothing moves for Revit); AutoCAD tools prefixed **`acad_`** (`acad_describe_drawing`, `acad_list_layers`, `acad_map_layers`, `acad_set_block_attributes`, `acad_export_pdf`, `acad_purge`, …) — a name cannot designate two applications.
- Target choice: an `acad_*` tool goes to the only open AutoCAD, a Revit tool to the only Revit; the common tools (`get_context`, `run_query`, `run_modify`, `list_targets`, `switch_target`, `choose_mode`, `confirm_change`, `record_change`, jobs) go to the pinned target, or refuse `AMBIGUOUS_TARGET` if there are several. A tool sent to the wrong application is refused (`WRONG_HOST`) before anything is sent.
- `mode.py`: Heimdall/Loki unchanged, valid for both applications (one mode per assistant session).
- Permission rules and the generated tool table (`rift-mcp tools --check`) extended to the `acad_*` tools.

**Installation**: `setup.ps1` detects AutoCAD 2026 (registry `HKLM\SOFTWARE\Autodesk\AutoCAD\R25.1`) and drops the bundle into `%APPDATA%\Autodesk\ApplicationPlugins\RIFT.bundle\`; AutoCAD must be closed, like Revit. `rift-mcp doctor` reports each application separately.

**Outside code**: `docs/DECISIONS.md` (ADR-038 multi-application and host profile, ADR-039 guard and undo in AutoCAD), `docs/PROTOCOL.md` 2.1 (`host`, `host_version`, `ACAD_BUSY`, `WRONG_HOST` — all additive), README (roadmap, generated tool table), `agents/first-session.md` and `agents/install.md`, CHANGELOG.

## End-to-end flow

1. **Installation.** `pwsh -File setup.ps1` (Revit and AutoCAD closed) drops the Revit add-in and, if AutoCAD 2026 is present, the AutoCAD bundle. The server is unchanged on the assistant side.
2. **AutoCAD startup.** AutoCAD reads `PackageContents.xml`, loads the loader; `Initialize` creates the isolated context and calls `AcadHost.Start`: config, IronPython engine and trace self-test, secret, `instances\acad-<pid>.json` + `.key` (`host: "autocad"`), dispatcher, listener on `\\.\pipe\rift-acad-<pid>`. Revit, if running, has its own pipe and its own secret: the two are independent.
3. **First contact.** The server reads all instances, checks pid and creation date, sends `health` then `lease` to the targeted application. `list_targets` shows for example `revit 2026 · pid 1234 · Project.rvt` and `autocad 2026 · pid 5678 · Survey.dwg`.
4. **Read (`acad_describe_drawing`, `run_query`).** `op: tool` or `op: run mode: query` → job queued → run in command context on AutoCAD's thread → `AcadReadGuard` opens a transaction on each open drawing and listens for changes → script → **unconditional rollback** → signed answer with `target.document` (path of the DWG). An attempted write is rolled back and returned as `WRITE_IN_QUERY`, as in Revit.
5. **Change in Heimdall (`acad_map_layers`).** The server requires `expected_document`; the add-in compares it with the active document (otherwise `DOCUMENT_CHANGED` refusal). Dry run: `AcadWriteGuard` does the work in the transaction, builds the receipt (objects added, modified, deleted by layer and by class), **rolls back**. The assistant reads the receipt, calls again with `dry_run: false`: same work, transaction **committed** within the RIFT command → one "RIFT: <title>" entry in AutoCAD's undo stack.
6. **Deletion, purge, closing in Heimdall.** The server returns `CONFIRM_IN_CHAT`; the assistant asks in the chat; `confirm_change` with the token only on a yes. Nothing is asked in AutoCAD (ADR-037).
7. **PDF export (`acad_export_pdf`).** Outside the guard transaction (plotting does not modify the drawing): AutoCAD's plot engine, one PDF per layout, folder chosen by the user, paths checked by `ExportPaths` as for Revit.
8. **Busy.** If a command is in progress or a modal box is open, the job does not start: after the timeout, `ACAD_BUSY` with the reason (name of the command in progress). The assistant forces nothing.
9. **Shutdown.** `Terminate`: listener closed, `acad-<pid>.json` and `.key` deleted.

**Threads**: *pipe* (listening, signature, waiting for the job), *AutoCAD main* (scripts, guards, plotting), *CPython server* (unchanged). One request in flight per application; one job at a time per application.

## Data read and written

**Read in the drawing**: layer table (name, state, colour, linetype, lineweight, frozen/locked), block table (definitions, attributes, dynamic references), external references (`XrefGraph`: path, loaded/not found state, nesting), layouts (`Layout`, title block = block reference with attributes), objects of model space and paper spaces (class, layer, handle, extents), units (`INSUNITS`, `MEASUREMENT`), text and dimension styles, linetypes. The object count per layer counts model space and paper spaces, **not** the contents of block definitions (convention to confirm against AutoCAD in criterion 1).

**Written in the drawing** (Heimdall: dry run first): renaming and merging of layers according to a supplied table, layer properties, moving objects from one layer to another, block attribute values, creation of texts, lines and simple block insertions, purge (always confirmed in the chat), erasing objects (always confirmed).

**Written outside the drawing** (under `%LOCALAPPDATA%\rift\`): `instances\acad-<pid>.json` and `.key`, `logs\addin-acad-<pid>.log`, `runs\<utc>-<run_id>\` (redacted log, same format as Revit). PDFs only in the folder given to `acad_export_pdf`.

**Nothing in Revit, nothing in Notion, no template, no shared parameter file.**

## Dependencies and runtime

| Component | Version | Note |
|---|---|---|
| AutoCAD | 2026 (R25.1), .NET 8 | only targeted version; AutoCAD LT excluded (no .NET API); the vertical variants load the bundle and only see AutoCAD objects |
| AutoCAD API | official NuGet package `AutoCAD.NET` 25.1.x, reference only (`acdbmgd`, `acmgd`, `accoremgd`), `Private=false` | never copied into the repository or the delivery |
| .NET SDK | 8.0.400 (`global.json`), C# 12 | unchanged; `BannedApiAnalyzers` applies to `Rift.AutoCAD` |
| IronPython | 3.4.2 | unchanged; mandatory trace options (ADR-016); trace self-test redone at AutoCAD startup |
| Roslyn | current version of `Rift.Scripting` | compiles against the AutoCAD assemblies loaded by AutoCAD |
| Revit | 2026.3 | **unchanged**; Revit acceptance replayed at the end of M6 (criterion 6) |
| CPython, `mcp`, `pydantic`, `psutil`, `anyio` | unchanged | — |

## Points to decide at gate 2 (proposed, to confirm)

1. **Host profile in `Rift.Scripting` rather than a fork** of the execution path: `RunQueryOp`, the engines and the log stay single; Revit keeps its current values unchanged, checked by test. → ADR-038.
2. **Execution in command context** (`ExecuteInCommandContextAsync`) rather than on the `Idle` event: this is what should give **a single** undo entry per kept change (criterion 3). To prove in slice 1; fallback if it does not hold: `Idle` + document lock + `UNDO Begin/End` marks. → ADR-039.
3. **Read guard by rolled-back transaction + database events**. AutoCAD does not allow refusing a save through an event as Revit does: saving, closing, plotting and sending commands are **refused in the script policy** (forbidden names, like `BlockedCalls` for Revit), and the events only serve to detect and report. Weaker than in Revit, to be written in `SECURITY.md`. → ADR-039.
4. **AutoCAD tools prefixed `acad_`**, common tools without prefix, automatic routing when there is only one application of each kind, `WRONG_HOST` otherwise (criterion 4).
5. **One pipe and one secret per application** (`rift-acad-<pid>`, `acad-<pid>.key`): no change to framing or signature; the protocol moves to 2.1 by additions only.
6. **Targeted document = active document only** at this milestone: a request on another open drawing is refused (`DOCUMENT_CHANGED`) rather than acting in the background. Targeting a non-active drawing is deferred.
7. **No interface in AutoCAD**: neither ribbon nor activity card, only `RIFTSTATUS` on the command line. `Rift.Ui` is not loaded by AutoCAD.
8. **No pause** at this milestone (Revit's pause is a ribbon button); `RIFTSTATUS PAUSE` is an option if you want it.

## Uncertainties to lift in slice 1 (tracer bullet)

- Does a transaction committed in command context from an add-in really give **one** named undo entry?
- Can a top-level transaction stay open on a non-active drawing during the read guard, or should only the active drawing be guarded?
- Do IronPython and the isolated load context behave in AutoCAD as in Revit (resolution of `acdbmgd` in the default context, a single type identity)?
