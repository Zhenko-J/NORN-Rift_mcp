# RIFT

**An MCP server for Autodesk Revit (and AutoCAD) that lets an AI assistant read, model, document and check the open model, behind guard rails that live in Revit itself.**

RIFT connects an MCP client (Claude Code, Claude Desktop, Cursor and other stdio clients) to a running Revit session, and to AutoCAD, through a local, signed channel. Reads are always rolled back. Writes run in a working mode (Loki by default: minimum guards; Heimdall when you want guard rails: dry run first, your agreement before deleting), must name the document they change, run as a dry run by default, and when kept become one named undo entry with a change receipt. 344 tools cover modelling, editing, annotation, views and sheets, schedules, settings, worksharing, MEP, structure, families, exports and checks. The guard rails are enforced by the Revit add-in and the server, not by a hook in your MCP client, so they hold whichever client connects.

In Revit, RIFT is the `RIFT` panel of a ribbon tab named `NORN` (created if missing; no other add-in needed).

The long version of this overview, with every highlight and the milestone table, is in [docs/OVERVIEW.md](docs/OVERVIEW.md).

## What it is, and what it is not

- **`server/`**: `rift-mcp`, a CPython 3.13 MCP server over stdio, launched by your client. It never listens on a network port.
- **`addin/`**: a standalone .NET Revit add-in serving a named pipe restricted to your Windows account, with an embedded IronPython 3.4 engine. No pyRevit, no other add-in. `Rift.AutoCAD` serves AutoCAD 2026 the same way.

RIFT is **not** a sandbox (scripts run inside Revit with your Windows rights; see [SECURITY.md](SECURITY.md)), not a hosted service (no account, no outgoing network calls, no LLM calls), not a way around Revit's API, not undo for everything (worksharing, printing, links and save-as sit outside Revit's undo), and not yet tested on every Revit year it builds for.

## Highlights

- **Reads that cannot keep a change.** Every read runs in a transaction group that is always rolled back; a write attempt is reported as `WRITE_IN_QUERY` and undone.
- **Guarded writes.** A working mode for every session (Loki by default, Heimdall on request, `MODE_REQUIRED` when you set `default_mode` to `ask`), `expected_document` names the target, dry run by default, one undo entry `Agent: <title>`, a receipt and a per-document history.
- **Families built, not dictated.** `create_family` builds a loadable family from any family template with the `rift_family` helpers, flexes every type, saves, loads and places it.
- **Eyes and API knowledge.** `capture_view` returns a view as an image, `get_dialog` / `answer_dialog` handle a blocking dialog, `describe_api` reads the API of the running Revit (2025–2027).
- **Snapshots, rules, several files.** `snapshot_model`, `compare_snapshots`, `revert_to_snapshot`, `check_rules`, and `for_each_document` to run one tool over files you named.
- **A signed, local pipe.** Owner-only ACL, HMAC-SHA256 per request with single-use nonces, one client lease at a time, and a working timeout.
- **AutoCAD too.** The `acad_*` tools read and change drawings under the same discipline.
- **A generated catalogue.** Tool table, MCP schemas, permission list and pamphlet come from one registry, checked in CI.

## Status

**Pre-alpha.** v1.0.0 (M1 to M5) was released on 2026-10-19 and accepted inside Revit 2026.3 on a SANDBOX copy; the working modes (ADR-037) were accepted on 2026-10-27. M7 had a first pass in Revit that is not finished, and **M8 (344 tools, AutoCAD writes) is code complete and tested outside Revit and AutoCAD, not yet played in Revit or AutoCAD**. Tested only on Revit 2026, AutoCAD 2026, Windows 11 and Claude Code. Read the [known limitations](docs/SAFETY.md#security-status-and-known-limitations) before you connect RIFT to a model you care about. Milestone details: [docs/OVERVIEW.md](docs/OVERVIEW.md#milestone-status); progress: [CHANGELOG.md](CHANGELOG.md).

## Requirements

| Component | Requirement |
|---|---|
| Operating system | Windows 11 (named pipes and Windows ACLs) |
| Revit | 2025, 2026 or 2027; only 2026 exercised inside Revit |
| AutoCAD (optional) | AutoCAD 2026, for the `acad_*` tools |
| Building the add-in | .NET SDK 8.0.400+ (Revit 2025, 2026); .NET SDK 10 (Revit 2027). Revit need not be installed. |
| Installing the add-in | PowerShell 7 (`pwsh`), Revit closed |
| Server | Python 3.13 and [uv](https://docs.astral.sh/uv/) |
| MCP client | Any stdio client; `rift-mcp install claude` automates Claude Code |

### Supported Revit years

| Revit | Runtime | Build configuration | Status |
|---|---|---|---|
| 2027 | .NET 10 | `Release R27` | Configured, built by CI; not yet exercised inside Revit |
| 2026 | .NET 8 | `Release R26` | Reference year: M1 to M5 accepted inside Revit 2026.3 |
| 2025 | .NET 8 | `Release R25` | Builds; not yet exercised inside Revit |
| 2024 and earlier | .NET Framework 4.8 | none | Not supported |

Details: [docs/REFERENCE.md](docs/REFERENCE.md#supported-revit-years-in-detail).

## Quick start

On Windows 11 with Revit 2026, PowerShell 7, the .NET SDK 8 and [uv](https://docs.astral.sh/uv/) installed, close Revit and run from a clone of this repository:

```powershell
pwsh -File setup.ps1
```

`setup.ps1` checks the requirements, builds and installs the add-in (checksums verified), sets up the server and registers it in Claude Code as `rift`. It stops at the first problem with what to do. `-CheckOnly` changes nothing; `-NoRegister` prints a configuration block for any other MCP client.

Then start Revit, answer **Always Load** once (the add-in is not code-signed yet), open the `NORN` tab, and ask your assistant: *"Use rift: get_context"*.

Two habits from the first minute: **know your working mode** (a session starts in Loki, minimum guards: say "Heimdall" in the chat or click the mode button of the RIFT panel when you want a dry run before every change and a question before deleting; `rift-mcp default-mode heimdall` makes it the default), and install the **permission rules** (`uv run --directory server rift-mcp permissions --format claude`) so reads run freely and every write asks first. The assistant works in the document shown in Revit; ask it for a SANDBOX copy if you want one. The **server on** button in the RIFT panel pauses RIFT at once.

| Guide | For |
|---|---|
| [INSTALL.md](INSTALL.md) | a person installing RIFT: requirements, one-command and manual installation, checks, permission rules, first session, update, uninstall, troubleshooting |
| [agents/install.md](agents/install.md) | an AI agent asked to install RIFT: the same steps with ground rules (never close Revit itself, ask before changing the user's environment) and a report to give |
| [agents/first-session.md](agents/first-session.md) | an AI agent about to use RIFT's tools in Revit |

## How it works

```text
 MCP client (Claude Code, Claude Desktop, Cursor, ...)
      |
      |  stdio, MCP (JSON-RPC)
      v
 rift-mcp  -- CPython 3.13, launched by the client, no network listener
      |       tool registry -> MCP tools, schemas, annotations, permission list
      |       lint of free code, discovery of Revit instances, lease, retries
      |
      |  named pipe \\.\pipe\rift-revit-<pid>
      |  ACL: current user only, network logons denied
      |  request: HMAC-SHA256 over timestamp, single-use nonce and body hash
      |  response: HMAC proof bound to the request
      v
 RIFT add-in, inside Revit.exe  -- .NET 8, isolated AssemblyLoadContext "rift"
      |       listener -> authenticator -> lease -> router -> job table
      |       ExternalEvent onto the Revit API thread
      |       working mode -> read guard | write guard
      |       IronPython 3.4 engine: import guard, cooperative timeout, bounded output
      |       run journal (redacted), change receipts, per-document history
      v
 Revit API  -- active document; transaction group rolled back, or kept as one undo entry
```

The add-in publishes a discovery record and a secret under `%LOCALAPPDATA%\rift\`; the server signs every request and holds a 60-second lease (`LEASE_HELD` for any other client). Each request becomes a job on the Revit API thread (`REVIT_BUSY` if a modal dialog blocks it). Step-by-step details: [docs/REFERENCE.md](docs/REFERENCE.md#how-it-works-in-detail); wire protocol: [docs/PROTOCOL.md](docs/PROTOCOL.md); decisions: [docs/DECISIONS.md](docs/DECISIONS.md).

## Tools

344 tools, 23 prompts and one resource, shown in Claude Code as `mcp__rift__<tool>`. Full generated catalogue with risk and origin: [docs/TOOLS.md](docs/TOOLS.md).

| Domain (toolsets) | Tools | What for |
|---|---|---|
| Session, context, targets, jobs | 12 | Working mode, agreements, toolsets on demand, Revit/AutoCAD instances, long calls |
| Free code, baked commands | 8 | `run_query`, `run_modify` (IronPython or C#), `describe_api`; reviewed scripts kept as commands |
| Safety and history | 10 | `survey`, `batch`, `result_ref`, change records, snapshots, compare, revert, user activity |
| Checks, audits, geometry | 13 | Warnings, untagged elements, model and template audits, rules, purge, clashes, distances |
| Elements, parameters, materials | 29 | Find, read and set elements and parameters; shared/project parameters; materials |
| Families | 12 | Load, create, edit, duplicate and replace families and types |
| Modelling, rooms | 48 | Levels, grids, walls, floors, roofs, stairs, openings, curtain grids, toposolids, rooms, areas |
| Views, sheets, templates, filters | 40 | Views, crops, callouts, sheets, viewports, view templates, filters, graphic overrides |
| Annotation | 19 | Tags, dimensions, text, keynotes, filled regions, revision clouds |
| Schedules | 15 | Create, read, format, sort, split and export schedules |
| Settings, organisation | 27 | Units, styles, patterns, phases, revisions, project info and location, standards transfer |
| Documents, worksharing, links, exports | 32 | Open, save, close, sync, print, worksets, links, PDF/DWG/IFC/NWC/image exports |
| In-Revit UI | 6 | Select, show, activate, capture a view, read and answer a dialog |
| MEP | 25 | Systems, segments, fittings, circuits, panel schedules, routing, sizes |
| Structure | 22 | Beams, columns, foundations, rebar, loads, analytical model |
| AutoCAD | 26 | `acad_*`: layers, blocks, entities, text, layouts, xrefs, drawings, PDF |

Prompts, resources, configuration and the CLI: [docs/REFERENCE.md](docs/REFERENCE.md).

## Safety model (short)

The guarantees are enforced inside Revit by the add-in, whatever the client; the server adds lint and checks; your client's permission prompts are a third layer.

- **Working mode.** A session starts in the `default_mode` of `config.json`: Loki unless you wrote `heimdall` or `ask` there (ADR-054). You switch in the chat or on the ribbon, for the current Revit session. With `ask`, reads work and every change answers `MODE_REQUIRED` until you choose.
  - **Heimdall** (almost full auto): dry run first, then the same call kept (`DRY_RUN_FIRST` otherwise); deleting, closing, syncing, worksharing, printing, answering a dialog or a change over several files need your agreement (`CONFIRM_IN_CHAT`); a script policy limits assistant scripts.
  - **Loki** (minimum guards): changes kept at once, nothing asked, scripts unrestricted. Only on a model you can restore.
- **Dry run by default**: a write reports what it would change and is rolled back unless `dry_run: false`.
- **Receipts**: every write, dry runs included, returns a receipt (added, modified, deleted by category) and a `history_id`; a kept change is one undo entry.
- **Other guards**: `AGENT_CONFLICT` while another assistant add-in is loaded; the **server on** ribbon button pauses RIFT (`PAUSED`); journals are redacted; model text is returned as untrusted data.
- **Not protected**: another program under your account, a hostile script (no sandbox), or another add-in in the same Revit.

Full model and known limitations: [docs/SAFETY.md](docs/SAFETY.md); threat model: [SECURITY.md](SECURITY.md).

## Roadmap

Next: play the M8 acceptance in Revit 2026 and AutoCAD 2026, then Revit 2025 and 2027. Later: code signing (ADR-022). Full roadmap: [docs/ROADMAP.md](docs/ROADMAP.md).

## Documentation

| Document | Content |
|---|---|
| [docs/OVERVIEW.md](docs/OVERVIEW.md) | Long overview, every highlight, milestone status |
| [docs/TOOLS.md](docs/TOOLS.md) | Full tool catalogue (generated), notes on specific tools |
| [docs/REFERENCE.md](docs/REFERENCE.md) | How it works in detail, Revit years, prompts and resources, configuration, CLI |
| [docs/SAFETY.md](docs/SAFETY.md) | Full safety model, security status and known limitations |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Error codes and fixes, logs for support |
| [docs/COMPARISON.md](docs/COMPARISON.md) | Benchmark against other Revit MCP servers |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Done, pending acceptance, next, later |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Rules, privacy, workflow, repository layout, build and test, CI |
| [SECURITY.md](SECURITY.md) | Threat model and vulnerability reporting |

## Reporting a vulnerability

Use GitHub's private vulnerability reporting on this repository. Do not open a public issue that contains a discovery file, a `.key` file, a `runs/` journal or an unredacted Revit journal. See [SECURITY.md](SECURITY.md).

## Origins and attribution

- The tool surface draws on two existing MCP servers for Revit (ADR-026): [bimwright/rvt-mcp](https://github.com/bimwright/rvt-mcp) (Apache-2.0), for the typed, annotated tools, change receipts and in-Revit experience; and the pyRevit MCP extension [mcp-servers-for-revit/mcp-server-for-revit-python](https://github.com/mcp-servers-for-revit/mcp-server-for-revit-python) (MIT), for Python scripting and the status, view and family tools. The `Origin` column of the [tool catalogue](docs/TOOLS.md) names the counterpart tool. Any file adapted from rvt-mcp carries an attribution header; nothing is copied from the pyRevit extension beyond tool names.
- pyRevit itself (GPL-3.0) served as a behavioural specification only (clean-room, ADR-011). No code was consulted or copied, and RIFT neither loads nor requires it.

## Licence

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [THIRD_PARTY.md](THIRD_PARTY.md). The add-in redistributes IronPython 3.4 and the Dynamic Language Runtime (Apache-2.0). Its ribbon icons are drawn from Lucide outlines (ISC).

RIFT is an independent open-source project. It is not affiliated with, sponsored by, or endorsed by Autodesk, Inc. or Anthropic. Autodesk and Revit are registered trademarks or trademarks of Autodesk, Inc., in the USA and other countries. All other trademarks are the property of their respective owners.
