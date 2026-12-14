# RIFT

**An MCP server for Autodesk Revit (and AutoCAD) that lets an AI assistant read, model, document and check the open model, behind guard rails that live in Revit itself.**

RIFT connects an MCP client (Claude Code, Claude Desktop, Cursor and other stdio clients) to a running Revit session, and to AutoCAD, through a local, signed channel. Reads run inside a transaction group that is always rolled back. Writes are refused until you choose a working mode in the chat (Heimdall or Loki), name the document they change, run as a dry run by default, and when kept they become a single named undo entry with a change receipt. 344 tools cover modelling, editing, annotation, views and sheets, schedules, settings, worksharing, MEP, structure, families, exports and checks; the assistant can also look at a view, read a blocking dialog, query the Revit API it runs on, snapshot and compare the model, and run one tool over several files. The guard rails are enforced by the Revit add-in and the server, not by a hook in your MCP client, so they hold whichever client connects.

Inside Revit, RIFT shows up as the `RIFT` panel of a ribbon tab named `NORN`. RIFT creates the tab when it is missing and needs no other add-in: the tab name only lets other plugins by the same author share it when they happen to be installed.

> **Status: pre-alpha.** Milestones M1 (read-only), M2 (guarded writes) and M3 (typed library) are implemented and were accepted inside Revit 2026.3 on a SANDBOX copy on 2026-10-16. The 2026-10-16 benchmark found open security issues in the read-only path. Read [Security status and known limitations](#security-status-and-known-limitations) before you connect RIFT to a model you care about. M4 (C#, baked commands, exports, document life cycle, several instances) and M5 (in-Revit windows) were accepted the same day; the working modes of ADR-037 were accepted on 2026-10-27. M7 (every rvt-mcp tool covered) had a first pass in Revit on 2026-11-05 that is not finished, and M8 (344 tools, AutoCAD writes) is code complete and tested outside Revit and AutoCAD: **M8 is not yet played in Revit or AutoCAD**. Tested only on Revit 2026, AutoCAD 2026, Windows 11 and Claude Code.

## Contents

- [What it is, and what it is not](#what-it-is-and-what-it-is-not)
- [Highlights](#highlights)
- [Status](#status)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [How it works](#how-it-works)
- [Tools](#tools)
- [Prompts and resources](#prompts-and-resources)
- [Safety model](#safety-model)
- [Security status and known limitations](#security-status-and-known-limitations)
- [Configuration](#configuration)
- [CLI reference](#cli-reference)
- [Troubleshooting](#troubleshooting)
- [Comparison with other Revit MCP servers](#comparison-with-other-revit-mcp-servers)
- [Roadmap](#roadmap)
- [Development](#development)
- [Reporting a vulnerability](#reporting-a-vulnerability)
- [Origins and attribution](#origins-and-attribution)
- [Licence](#licence)

## What it is, and what it is not

RIFT has two halves:

- **`server/`** contains `rift-mcp`, a CPython 3.13 MCP server over stdio. Your MCP client launches it. It never listens on a network port.
- **`addin/`** contains a standalone .NET Revit add-in (`IExternalApplication`). It runs inside Revit, serves a named pipe restricted to your Windows account, and runs scripts and typed tools in an embedded IronPython 3.4 engine. It depends on nothing but Revit: no pyRevit, no other add-in. A second add-in (`Rift.AutoCAD`) serves AutoCAD 2026 the same way.

RIFT **is** an assistant's hands in the model you have open: it reads; it models (levels, grids, walls, floors, roofs, stairs, railings, openings, curtain grids, toposolids, rooms, families and types); it edits, annotates and documents (tags, dimensions, text, revision clouds, views, crops, sheets, viewports, schedules of every kind); it sets project standards, worksets and worksharing, MEP systems and structure; it exports, prints and handles document files; it checks the model against rules, snapshots and compares it, and runs one tool over several files; in AutoCAD it reads and changes drawings under the same discipline. Every change is named, dry-run first, one undo entry, and comes with a receipt.

RIFT is **not**:

- **A sandbox.** Scripts run inside the Revit process with your Windows rights. The guard rails protect your *model* from an assistant's mistakes. They do not protect your *machine* from a hostile script. See [SECURITY.md](SECURITY.md).
- **A hosted service.** Nothing is deployed anywhere, there is no account to create, and RIFT makes no outgoing network calls and no LLM calls.
- **A way around Revit's API.** What Revit's API cannot do, RIFT does not do either: in-place families and masses, a new system family, ramps, design options, closing the document shown, spot slopes, repeating details, formula fields in schedules. The tools say so and point to the equivalent.
- **Undo for everything.** Worksharing operations, printing, reloading or unloading a link and saving under another name sit outside Revit's undo: they have no dry run, and Heimdall asks you before each. Exports and new files written where you said are not undone either.
- **Tested on every Revit year it builds for.** It builds for Revit 2025, 2026 and 2027 ([supported Revit years](#supported-revit-years)), but only Revit 2026 has been exercised inside Revit, and nothing of M8 yet.

## Highlights

- **Reads that cannot keep a change.** `run_query` and every read tool run inside a transaction group, on every open document, that is always rolled back. A script that commits a transaction is reported as `WRITE_IN_QUERY`, and the transaction is undone. Saves, closes and syncs attempted during a run are blocked and named; an export from a script is let through, except in a dry run (ADR-045). (This guarantee has two known escapes, listed under [known limitations](#security-status-and-known-limitations).)
- **Guarded writes.** `run_modify` and the typed write tools require `expected_document`, which names the document to change: the one shown in Revit, or any other open document (ADR-041). Until you choose a working mode in the chat (Heimdall or Loki, see [Safety model](#safety-model)), they are refused with `MODE_REQUIRED` before anything compiles; reads go on.
- **Families built, not dictated.** `create_family` starts from any installed family template, runs a short script inside the family document with the `rift_family` helpers (reference planes, labelled dimensions, parameters and formulas, types, boxes, extrusions, sweeps, revolutions, blends, subcategories, materials, visibility, symbolic and detail lines, nested families), flexes every type, saves the `.rfa` to the path you declared, loads it and places it. `edit_family` changes a loaded family or a library file and reloads it; `set_type_layers` builds wall, floor, roof and ceiling types. A dry run creates nothing lasting and writes no file: it reports the file it would write and whether it exists, and Heimdall asks before an overwrite. The family document is owned by the run and closed without saving when the run ends, whatever happened.
- **Dry run by default.** Every write runs, reports what it would change, and is rolled back unless you pass `dry_run: false`.
- **One undo entry.** A kept change is one entry named `Agent: <title>` in Revit's Undo list, so one Ctrl+Z reverts it. `batch` chains up to 50 typed writes into that single entry.
- **Change receipts and history.** Every write, dry runs included, returns a receipt (added, modified and deleted elements by category, with samples) and a `history_id`. `record_change` attaches the reason, and `get_change_records` reads the history back per document.
- **Keep or Discard in Revit, on request.** When a call explicitly asks `policy: "ask"`, RIFT selects the touched elements and asks in a Revit dialog, where Discard is the default. RIFT never asks for it on its own.
- **A pause in one click.** The large **server on** button of the ribbon pauses RIFT: every call is refused with `PAUSED` before anything runs, the client loses its lease and queued calls are cancelled. A second click resumes.
- **A signed, local pipe.** The pipe is `\\.\pipe\rift-revit-<pid>`, with an ACL for your account only and network logons denied. Every request is signed with HMAC-SHA256 (timestamp, single-use nonce), every answer carries a proof, the secret never travels, and one client holds a lease at a time.
- **A timeout that fires.** The cooperative timeout stops an infinite loop and leaves Revit responsive. If the timeout mechanism is not working, nothing runs (`TIMEOUT_UNAVAILABLE`). Bare `except:` clauses are narrowed, so a script cannot swallow the timeout.
- **Typed tools in millimetres and names.** 276 typed tools take element ids *or* names, refuse ambiguous names, and use millimetres for lengths; long lists come one page at a time and costly reads take a time budget. The 110 fixed reads run without confirmation in Claude Code with the generated permission list.
- **Eyes and memory of the API (M8).** `capture_view` returns a view, a sheet or a region as an image; `get_dialog` reads a dialog that blocks Revit and `answer_dialog` presses only the button you chose; `describe_api` reads the API of the Revit that runs (2025, 2026 or 2027), so a script names members that exist.
- **Snapshots, comparison and rules (M8).** `snapshot_model` writes the model (or a scope) to a JSON file, `compare_snapshots` says what changed between two snapshots or against the live model, `revert_to_snapshot` sets parameter values back in one dry-run-first batch, and `check_rules` checks rules given as data. `get_activity` tells the assistant what you did in Revit since its last look (ids and counts, in memory only).
- **Several files at once (M8).** `for_each_document` runs one tool over files you named, opened in the background and closed again; your open documents are left alone, writes are dry runs unless you ask to save, and Heimdall asks once for the whole list.
- **AutoCAD too (M6, M8).** The `acad_*` tools and `run_modify` read and change drawings in AutoCAD 2026: one transaction, one undo entry, a receipt by class and layer; erasing, purging, closing and external references ask in Heimdall.
- **Template audit presets.** `audit_template` returns six JSON documents in one job: view templates, legends and title blocks; line styles and patterns; text and dimension types; filled regions and fill patterns; schedules; parameters; and a merged summary. `audit_template_write` saves them to a folder you choose.
- **Untrusted output.** Model data comes back in typed fields, with control and bidirectional characters stripped. Every tool description tells the assistant that returned values are data, not instructions.
- **A generated catalogue.** The tool table, MCP schemas, Claude Code permission list and one-page pamphlet are all generated from one registry and checked in CI.

## Status

| Milestone | Scope | State |
|---|---|---|
| M1: read-only end to end | Signed pipe, lease, `get_context`, `run_query` under the read guard, six audit presets, `install claude`, `doctor`, generated listings, `SHA256SUMS.txt` checked at install | Implemented. Exercised in Revit 2026.3 on 2026-10-16 by `rift-mcp selftest --write` and the benchmark. Tranche 1 was accepted on 2026-10-13. |
| M2: guarded writes | `run_modify` (document policy, dry run, write guard, one undo entry, receipts), per-document history, `record_change`, `get_change_records`, `cancel_job`, `change` prompt, server-side lint | Implemented. Accepted 2026-10-16 on a SANDBOX copy: dry run, kept change, rollback on error and timeout, `DOCUMENT_MISMATCH`, history. Keep/Discard (`policy: "ask"`) accepted the same day after a fix (the dialog did not show in the first build). `cancel_job` cannot be reached from an MCP client yet. |
| M3: typed library, wave 1 | 50 typed tools, `survey`, `batch`, `result_ref`, `model_audit` and `pre_issue_check` prompts, `rift://session/context` resource | Implemented. Accepted 2026-10-16 with every domain exercised on a SANDBOX copy. Four defects found during acceptance were fixed in the same commit. |
| M4: free code wave 2 and operations | C# (Roslyn) under the same guard, baked commands, several Revit instances (`list_targets`/`switch_target`), exports, document life cycle, UI tools, `getting_started` prompt | Implemented and accepted in Revit 2026.3 on a SANDBOX copy on 2026-10-16 (every tool of the registry is implemented; NWC export needs the Navisworks exporter, sync was checked only on a document that is not workshared): C# scripts (`language: csharp`, ADR-035), baked commands with an inbox in Revit (ADR-034), `list_targets` / `switch_target`, exports to PDF, DWG, IFC, NWC, images and schedule CSV, `open_document`, `save_document`, `close_document`, `sync_with_central` (then confirmed by you in Revit; since ADR-037 nothing is shown in Revit and, in Heimdall, closing and synchronising are agreed in the chat), `launch_revit`, `select_elements`, `show_element`, `activate_view` and the `getting_started` prompt. |
| M5: ribbon and in-Revit UI | Pause button, tooltips, Status window, History window with receipts, tool catalogue | Tranche 1 accepted in Revit on 2026-10-16: the `server on` / `paused` toggle (ten calls refused with `PAUSED`, none executed), tooltips and long descriptions on every button, the activity card in the project's visual style. Tranches 2 to 6 implemented and accepted in Revit on 2026-10-16: **status**, **history** (every call of the session with its result, code, duration and change receipt), **tools** (the catalogue), **inbox** (baked commands) and **card** buttons, the session window (ADR-033, removed by ADR-037). Plan in [`docs/plans/ui-ribbon/`](docs/plans/ui-ribbon/). |
| v1.0.0 | M1–M3, installer, CI, self-test, benchmark | **Released 2026-10-19.** M1 to M5 accepted in Revit 2026.3; every P1 item of the 2026-10-16 benchmark closed, the last two (deferred code and file-system access from `run_query`) by ADR-036, accepted in Revit on 2026-10-19. |
| M6: RIFT in AutoCAD | AutoCAD 2026 add-in, its own signed pipe, `get_context`, `run_query` under a read guard, `acad_*` reads | Tranches 1 and 2 accepted in AutoCAD 2026 on 2026-10-29 (context, one undo entry per job, `run_query` checks). The `acad_*` reads are implemented, not yet accepted. Plan in `docs/plans/m6-autocad/`. |
| M7: everything a user does in Revit | 90 tools so that each of rvt-mcp's 233 tools has a counterpart, a prompt or a written exclusion; links, server-side files, bounded reads | Code complete; first pass in Revit on 2026-11-05 (21 of 24 steps), acceptance not finished. Plan in `docs/plans/m7-coverage/`. |
| M8: beyond parity | 148 tools in ten domains: reliability, every Revit year, see, know the API, modelling, editing/annotation/views, settings/schedules/worksharing/documents, MEP and structure, AutoCAD writes (ADR-044), snapshots, rules and several files | Code complete and tested outside Revit and AutoCAD on 2026-11-13; **not yet played in Revit or AutoCAD** (acceptance list: `docs/plans/m8-everything/05-recette.md`). |

Versions at HEAD: `rift-mcp` 1.0.0, add-in 1.0.0, wire protocol 2.1. Acceptance records (in French, the maintainer's working language) are in the `00-status.md` of each plan under `docs/plans/`. Progress is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

| Component | Requirement |
|---|---|
| Operating system | Windows 11 (Windows only: named pipes and Windows ACLs) |
| Revit | Autodesk Revit 2025, 2026 or 2027 (see [supported Revit years](#supported-revit-years)); only 2026 has been exercised inside Revit. |
| AutoCAD (optional) | AutoCAD 2026, for the `acad_*` tools (milestones M6 and M8). |
| Building the add-in | .NET SDK 8.0.400 or later for Revit 2025 and 2026; .NET SDK 10 for Revit 2027 (`addin/global.json` rolls forward to the newest SDK installed, which then builds every year). Revit does not need to be installed for the build. |
| Installing the add-in | PowerShell 7 (`pwsh`). Revit must be closed. |
| Server | Python 3.13 and [uv](https://docs.astral.sh/uv/) |
| MCP client | Any stdio MCP client. `rift-mcp install claude` automates the Claude Code setup; other clients get a config block to paste. |

### Supported Revit years

One build per year, each installed in its own `%APPDATA%\Autodesk\Revit\Addins\<year>\` folder with its own `SHA256SUMS.txt`. The list lives in `addin/Directory.Build.props` (`RiftRevitYears`); `setup.ps1`, the CI matrix and the tests read or check it.

| Revit | Runtime | Build configuration | Status |
|---|---|---|---|
| 2027 | .NET 10 | `Release R27` (.NET SDK 10) | Configured, built only by its CI job with the .NET 10 SDK (not on a machine without that SDK). The add-in's Revit code was compiled against the 2027 API and .NET 10 reference assemblies outside the SDK, without errors. Not yet exercised inside Revit. |
| 2026 | .NET 8 | `Release R26` | The reference year: M1 to M5 accepted inside Revit 2026.3, M7 partly; M8 not yet played. |
| 2025 | .NET 8 | `Release R25` | Builds; not yet exercised inside Revit. |
| 2024 and earlier | .NET Framework 4.8 | none | Not supported: the add-in isolates its dependencies in an `AssemblyLoadContext` (ADR-021), which .NET Framework does not have, and its code needs .NET 8. |

The C# code compiles per year with constants `REVIT2025`, `REVIT2026`, `REVIT2027` and `REVIT2025_OR_GREATER`… The IronPython tool scripts are shared by every year: `ScriptApiYearsTests` checks them against the Revit API names that differ between the years (generated from the reference assemblies by `tools/revit_api_years`), and a script that uses one handles it at run time and declares it with a `# rift-years:` line. The server needs nothing per year: it reads the Revit version from the add-in's discovery record (`rift-mcp doctor`, `list_targets`, `get_context`).

## Quick start

On Windows 11 with Revit 2026, PowerShell 7, the .NET SDK 8 and [uv](https://docs.astral.sh/uv/) installed, close Revit and run from a clone of this repository:

```powershell
pwsh -File setup.ps1
```

`setup.ps1` checks the requirements, builds and installs the add-in (checksums verified), sets up the server and registers it in Claude Code as `rift`. It stops at the first problem with what to do. `pwsh -File setup.ps1 -CheckOnly` checks without changing anything; `-NoRegister` prints a configuration block for any other MCP client instead.

Then start Revit, answer **Always Load** once (the add-in is not code-signed yet), open the `NORN` tab and the `RIFT` panel, and ask your assistant: *"Use rift: get_context"*.

| Guide | For |
|---|---|
| [INSTALL.md](INSTALL.md) | a person installing RIFT: requirements, one-command and manual installation, checks, permission rules, first session, update, uninstall, troubleshooting |
| [agents/install.md](agents/install.md) | an AI agent asked to install RIFT: the same steps with ground rules (never close Revit itself, ask before changing the user's environment) and a report to give |
| [agents/first-session.md](agents/first-session.md) | an AI agent about to use RIFT's tools in Revit |

Two habits matter from the first minute: **choose the working mode yourself** when the assistant asks (Heimdall unless you work on a model you can restore; the assistant must not pick it for you), and install the generated **permission rules** (`uv run --directory server rift-mcp permissions --format claude`) so that reads run freely and every write asks first. The assistant works in the document shown in Revit; ask it for a SANDBOX copy if you want one. The **server on** button in the RIFT panel pauses RIFT at once.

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

1. **Discovery.** At start-up, the add-in writes `%LOCALAPPDATA%\rift\instances\revit-<pid>.json` (pipe name, versions, generation). Next to it, `revit-<pid>.key` holds a 32-byte secret, with an owner-only ACL. The server trusts a record only if the pid is alive, its creation time matches, and the process serving the pipe is that pid.
2. **Authentication and lease.** Signatures are accepted within a ±120 s window, and each nonce can be used once. After ten failed attempts, the add-in rotates the secret. Only one client holds the 60-second lease; any other client gets `LEASE_HELD` and its request does not run.
3. **Execution.** Each request becomes a job on the Revit API thread. If Revit does not start the job within `start_timeout_s` (30 s by default), for example because a modal dialog is open, the answer is `REVIT_BUSY`. The job is cancelled and never runs later.
4. **Guards.** Reads go through the read guard. Writes go through the working mode (the Heimdall checks in the server, `MODE_REQUIRED` in the add-in), then the write guard (see [Safety model](#safety-model)). Typed tools are embedded IronPython scripts that take the same two paths (ADR-032).
5. **Answers.** Results are JSON, sanitised and capped at 1 MiB per frame. A result larger than 700 KiB stays in the run journal and comes back as a `result_ref` with a preview.
6. **Hosts.** AutoCAD's add-in writes `acad-<pid>.json` and serves `rift-acad-<pid>` the same way. Each tool names its hosts: `acad_*` tools go only to AutoCAD, Revit tools only to Revit (`WRONG_HOST` otherwise), and the session, code and history tools (`get_context`, `run_query`, `run_modify`, `record_change`, `get_change_records`, `cancel_job`, `list_jobs`) to either.
7. **Long calls.** The server holds the pipe at most 2 s per request and polls a long job, so `list_jobs` and `cancel_job` get through while a call waits; a call that failed before reaching the add-in rediscovers the instance and is sent once more.

Since M8 (ADR-043) a domain of tools is one server module, `server/src/rift_mcp/domains/<domain>.py`, that declares its tools, arguments, add-in operations, prompts, lint rules and selftest arguments; the registry, the MCP surface, the generated listings and the add-in (C# operations marked `[DiscoveredToolHandler]`, scripts under `Tools/`) find them without a shared list to edit.

In Revit, a non-modal **activity card** shows when a client connects and when each call ends. It shows the MCP tool name and the error code the client received, never script text or model data. You can turn it off from **status**. The **history** button lists every call of the session (tool, result, error code, duration and, for a write, what it added, modified or deleted). The RIFT panel has four buttons: **server on**, **status**, **mode** (switches Heimdall / Loki; the chat can switch it too, the last choice wins) and **history**; the tool catalogue opens from **status**. Baked commands are reviewed in the chat: the assistant shows you the script, and accepts it (`accept_baked_tool`) or rejects it only on your answer.

The wire protocol is documented in [docs/PROTOCOL.md](docs/PROTOCOL.md), with a normative pipe description in [shared/schemas/transport-pipe.md](shared/schemas/transport-pipe.md). The architecture decisions (ADR-001 to ADR-044) are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Tools

All 344 shipped tools appear in Claude Code as `mcp__rift__<tool>` (by wave: M1 4, M2 4, M3 68, M4 24, M6 6, M7 90, M8 148), with 23 prompts and one resource. Each tool takes an optional `pid` to pick a Revit or AutoCAD instance when several are running. Write tools take `expected_document` (required: the document's title, file name or full path), `dry_run` (default `true`), `policy` (`auto` or `ask`) and `allow_reference` (no effect since ADR-037, kept for older clients). With `serve --toolsets-on-demand` the server starts with the core toolsets and the assistant brings in the others (`list_toolsets`, `enable_toolsets`).

The table below is the core of M1 to M3; the complete, generated list follows it.

| Domain | Read (no confirmation with the generated permissions) | Write (guarded, dry run by default) |
|---|---|---|
| Context and code | `get_context`, `run_query`* | `run_modify` |
| Template audit | `audit_template`, `audit_template_write`* | |
| View templates | `list_view_templates`, `get_view_template` | `apply_view_template`, `duplicate_view_template`, `delete_view_template` |
| Filters and graphics | `list_view_filters` | `create_view_filter`, `apply_filter_to_view`, `set_filter_overrides`, `override_element_graphics`, `clear_element_overrides` |
| Parameters | `list_shared_parameters`, `list_project_parameters`, `list_category_parameters` | `create_shared_parameter`, `create_project_parameter`, `bind_shared_parameter` |
| Schedules | `list_schedules`, `get_schedule_data`, `get_schedule_definition` | `create_schedule`, `add_schedule_field` |
| Sheets | `list_sheets`, `list_titleblocks`, `get_titleblock_parameters` | `create_sheet`, `place_view_on_sheet`, `renumber_sheets` |
| Materials | `list_materials`, `get_material_properties` | `create_material`, `assign_material_to_element` |
| Families | `list_loaded_families`, `list_family_types`, `get_family_instances` | `duplicate_family_type`, `rename_family_type` |
| Elements | `list_levels`, `list_views`, `get_element`, `get_element_parameters`, `find_elements`, `get_view_elements` | `set_element_parameters`, `set_type_parameters`, `delete_elements` |
| Model checks | `get_warnings_summary`, `find_untagged_elements`, `audit_model` | `purge_unused` |
| Safety and history | `survey`, `result_ref`, `get_change_records` | `batch`, `record_change`*, `cancel_job`* |

\* asks for confirmation in the generated permission list: `run_query` runs free code, `audit_template_write` writes files, and `record_change` and `cancel_job` have side effects outside the model.

Notes on specific tools:

- `run_query` and `run_modify` take an IronPython 3.4 script that must assign its answer to `result`. The script sees `doc`, `uidoc`, `app`, `uiapp`, `DB`, `UI`, `System` (a narrow façade, ADR-036), `eid`, `inputs` and `report_progress`. `timeout_s` ranges from 1 to 3600 s (default 60 for queries, 120 for writes).
- `survey` reports what a change to the given ids would touch, grouped by relationship, before you make it.
- `batch` runs up to 50 typed write tools in order as one undo entry. The first failure rolls everything back.
- `result_ref` reads a large journaled result on this machine; Revit is not called.
- `create_shared_parameter` writes the shared parameter file, which no transaction can undo. In a dry run it therefore only describes what it would create.
- `purge_unused` relies on `Document.GetUnusedElements` (Revit 2024 and later).

The listing below is generated from the tool registry (`server/src/rift_mcp/registry.py`) by `rift-mcp tools --format md --write`, and CI fails when it is stale. The same data feeds the one-page catalogue [docs/pamphlet/index.html](docs/pamphlet/index.html), the input schemas ([docs/pamphlet/schemas.json](docs/pamphlet/schemas.json)) and the permission list ([docs/pamphlet/permissions.claude.json](docs/pamphlet/permissions.claude.json)).

<!-- tools:begin (generated by `rift-mcp tools --format md`, do not edit) -->

344 tools in the catalogue, 344 shipped. `designed` tools are planned and do not run yet. Risk follows ADR-012: `auto` fixed reads, `ask` bounded side effects, `never_auto` writes and the document life cycle. Origin names the counterpart in the pyRevit MCP extension or in rvt-mcp.

**M1 — read-only end to end**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `get_context` | context | `auto` | implemented | `pyrevit:get_revit_status`, `pyrevit:get_revit_model_info`, `pyrevit:get_current_view_info`, `rvt-mcp:revit_get_current_target`, `rvt-mcp:revit_get_current_view_info` |
| `run_query` | code | `ask` | implemented | `pyrevit:execute_revit_code`, `rvt-mcp:revit_send_code_to_revit` |
| `audit_template` | audit | `auto` | implemented | `rvt-mcp:revit_list_view_templates`, `rvt-mcp:revit_list_view_filters`, `rvt-mcp:revit_list_schedules`, `rvt-mcp:revit_list_titleblocks`, `rvt-mcp:revit_list_project_parameters`, `rvt-mcp:revit_list_shared_parameters` |
| `audit_template_write` | audit | `ask` | implemented | — |

**M2 — guarded writes**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `run_modify` | code | `never_auto` | implemented | `pyrevit:execute_revit_code`, `rvt-mcp:revit_send_code_to_revit` |
| `record_change` | history | `ask` | implemented | `rvt-mcp:revit_record_change` |
| `get_change_records` | history | `auto` | implemented | `rvt-mcp:revit_get_change_records` |
| `cancel_job` | jobs | `ask` | implemented | — |

**M3 — typed library, wave 1**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `list_view_templates` | view templates | `auto` | implemented | `rvt-mcp:revit_list_view_templates` |
| `get_view_template` | view templates | `auto` | implemented | `rvt-mcp:revit_list_view_templates` |
| `apply_view_template` | view templates | `never_auto` | implemented | `rvt-mcp:revit_apply_view_template` |
| `duplicate_view_template` | view templates | `never_auto` | implemented | `rvt-mcp:revit_duplicate_view_template` |
| `delete_view_template` | view templates | `never_auto` | implemented | `rvt-mcp:revit_delete_view_template` |
| `create_view_template_from_view` | view templates | `never_auto` | implemented | `rvt-mcp:revit_create_view_template_from_view` |
| `get_category_visibility` | view templates | `auto` | implemented | `rvt-mcp:revit_get_view_visibility` |
| `set_category_visibility` | view templates | `never_auto` | implemented | `rvt-mcp:revit_set_category_visibility` |
| `list_view_filters` | filters and graphics | `auto` | implemented | `rvt-mcp:revit_list_view_filters` |
| `create_view_filter` | filters and graphics | `never_auto` | implemented | `rvt-mcp:revit_create_view_filter` |
| `apply_filter_to_view` | filters and graphics | `never_auto` | implemented | `rvt-mcp:revit_apply_filter_to_view` |
| `remove_filter_from_view` | filters and graphics | `never_auto` | implemented | `rvt-mcp:revit_remove_filter_from_view` |
| `set_filter_overrides` | filters and graphics | `never_auto` | implemented | `rvt-mcp:revit_set_filter_overrides` |
| `override_element_graphics` | filters and graphics | `never_auto` | implemented | `rvt-mcp:revit_override_element_graphics`, `pyrevit:color_splash`, `rvt-mcp:revit_color_elements` |
| `clear_element_overrides` | filters and graphics | `never_auto` | implemented | `rvt-mcp:revit_clear_element_overrides`, `pyrevit:clear_colors` |
| `list_shared_parameters` | parameters | `auto` | implemented | `rvt-mcp:revit_list_shared_parameters` |
| `list_project_parameters` | parameters | `auto` | implemented | `rvt-mcp:revit_list_project_parameters`, `rvt-mcp:revit_list_project_parameter_bindings` |
| `list_category_parameters` | parameters | `auto` | implemented | `pyrevit:list_category_parameters` |
| `create_shared_parameter` | parameters | `never_auto` | implemented | `rvt-mcp:revit_create_shared_parameter` |
| `create_project_parameter` | parameters | `never_auto` | implemented | `rvt-mcp:revit_create_project_parameter` |
| `bind_shared_parameter` | parameters | `never_auto` | implemented | `rvt-mcp:revit_bind_shared_parameter` |
| `remove_parameter_binding` | parameters | `never_auto` | implemented | `rvt-mcp:revit_remove_parameter_binding` |
| `list_schedules` | schedules | `auto` | implemented | `rvt-mcp:revit_list_schedules` |
| `get_schedule_data` | schedules | `auto` | implemented | `rvt-mcp:revit_get_schedule_data`, `rvt-mcp:revit_find_schedule_elements` |
| `get_schedule_definition` | schedules | `auto` | implemented | `rvt-mcp:revit_get_schedule_definition`, `rvt-mcp:revit_get_schedule_formulas` |
| `create_schedule` | schedules | `never_auto` | implemented | `rvt-mcp:revit_create_schedule` |
| `add_schedule_field` | schedules | `never_auto` | implemented | `rvt-mcp:revit_add_schedule_field` |
| `get_schedulable_fields` | schedules | `auto` | implemented | `rvt-mcp:revit_get_schedulable_fields` |
| `set_schedule_sort_filter` | schedules | `never_auto` | implemented | `rvt-mcp:revit_apply_schedule_filter_sort` |
| `format_schedule_field` | schedules | `never_auto` | implemented | `rvt-mcp:revit_update_schedule_field` |
| `list_sheets` | sheets | `auto` | implemented | `rvt-mcp:revit_list_sheets` |
| `list_titleblocks` | sheets | `auto` | implemented | `rvt-mcp:revit_list_titleblocks` |
| `get_titleblock_parameters` | sheets | `auto` | implemented | `rvt-mcp:revit_get_titleblock_parameters` |
| `create_sheet` | sheets | `never_auto` | implemented | `rvt-mcp:revit_create_sheet`, `rvt-mcp:revit_create_placeholder_sheet` |
| `place_view_on_sheet` | sheets | `never_auto` | implemented | `rvt-mcp:revit_place_view_on_sheet`, `rvt-mcp:revit_place_schedule_on_sheet` |
| `renumber_sheets` | sheets | `never_auto` | implemented | `rvt-mcp:revit_renumber_sheets` |
| `list_materials` | materials | `auto` | implemented | `rvt-mcp:revit_list_materials` |
| `get_material_properties` | materials | `auto` | implemented | `rvt-mcp:revit_get_material_properties` |
| `create_material` | materials | `never_auto` | implemented | `rvt-mcp:revit_create_material`, `rvt-mcp:revit_duplicate_material` |
| `assign_material_to_element` | materials | `never_auto` | implemented | `rvt-mcp:revit_assign_material_to_element` |
| `list_loaded_families` | families | `auto` | implemented | `rvt-mcp:revit_list_loaded_families`, `pyrevit:list_families`, `pyrevit:list_family_categories` |
| `list_family_types` | families | `auto` | implemented | `rvt-mcp:revit_list_family_types_in_family`, `rvt-mcp:revit_get_available_family_types` |
| `get_family_instances` | families | `auto` | implemented | `rvt-mcp:revit_get_family_instances` |
| `duplicate_family_type` | families | `never_auto` | implemented | `rvt-mcp:revit_duplicate_family_type` |
| `rename_family_type` | families | `never_auto` | implemented | `rvt-mcp:revit_rename_family_type` |
| `list_family_templates` | families | `auto` | implemented | — |
| `create_family` | families | `never_auto` | implemented | — |
| `edit_family` | families | `never_auto` | implemented | `rvt-mcp:revit_export_family_to_path` |
| `set_type_layers` | families | `never_auto` | implemented | — |
| `load_family` | families | `never_auto` | implemented | `rvt-mcp:revit_load_family_from_path` |
| `replace_family_type` | families | `never_auto` | implemented | `rvt-mcp:revit_replace_family_type` |
| `unload_family` | families | `never_auto` | implemented | `rvt-mcp:revit_unload_family` |
| `list_levels` | elements | `auto` | implemented | `pyrevit:list_levels` |
| `list_views` | elements | `auto` | implemented | `pyrevit:list_revit_views` |
| `get_element` | elements | `auto` | implemented | `rvt-mcp:revit_get_element_details` |
| `get_element_parameters` | elements | `auto` | implemented | `rvt-mcp:revit_get_element_parameters`, `rvt-mcp:revit_get_type_parameters` |
| `find_elements` | elements | `auto` | implemented | `rvt-mcp:revit_ai_element_filter`, `rvt-mcp:revit_get_link_elements` |
| `get_view_elements` | elements | `auto` | implemented | `pyrevit:get_current_view_elements` |
| `set_element_parameters` | elements | `never_auto` | implemented | `rvt-mcp:revit_set_element_parameter_values`, `rvt-mcp:revit_set_parameter_value_by_guid`, `rvt-mcp:revit_set_titleblock_parameters` |
| `set_type_parameters` | elements | `never_auto` | implemented | `rvt-mcp:revit_set_type_parameter_values` |
| `delete_elements` | elements | `never_auto` | implemented | `rvt-mcp:revit_delete_element`, `rvt-mcp:revit_delete_saved_selection` |
| `get_warnings_summary` | lint | `auto` | implemented | `rvt-mcp:revit_get_model_warnings_summary` |
| `find_untagged_elements` | lint | `auto` | implemented | `rvt-mcp:revit_find_untagged_elements` |
| `audit_model` | lint | `auto` | implemented | `rvt-mcp:revit_workflow_model_audit` |
| `purge_unused` | lint | `never_auto` | implemented | `rvt-mcp:revit_purge_unused` |
| `survey` | safety | `auto` | implemented | `rvt-mcp:revit_survey_change_impact` |
| `batch` | safety | `never_auto` | implemented | `rvt-mcp:revit_batch_execute` |
| `result_ref` | safety | `auto` | implemented | — |

**M4 — free code wave 2 and operations**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `list_baked_tools` | baked commands | `auto` | implemented | `rvt-mcp:revit_list_baked_tools` |
| `propose_baked_tool` | baked commands | `ask` | implemented | — |
| `accept_baked_tool` | baked commands | `ask` | implemented | — |
| `reject_baked_tool` | baked commands | `ask` | implemented | — |
| `run_baked_tool` | baked commands | `never_auto` | implemented | `rvt-mcp:revit_run_baked_tool` |
| `list_targets` | targets | `auto` | implemented | `rvt-mcp:revit_list_available_targets`, `pyrevit:list_revit_installations` |
| `switch_target` | targets | `ask` | implemented | `rvt-mcp:revit_switch_target` |
| `choose_mode` | session | `ask` | implemented | — |
| `confirm_change` | session | `ask` | implemented | — |
| `export_logs` | session | `ask` | implemented | — |
| `export_pdf` | exports | `ask` | implemented | `rvt-mcp:revit_export_pdf`, `rvt-mcp:revit_batch_export_sheets` |
| `export_dwg` | exports | `ask` | implemented | `rvt-mcp:revit_export_dwg` |
| `export_ifc` | exports | `ask` | implemented | `rvt-mcp:revit_export_ifc` |
| `export_nwc` | exports | `ask` | implemented | `rvt-mcp:revit_export_nwc` |
| `export_image` | exports | `ask` | implemented | `rvt-mcp:revit_export_image`, `rvt-mcp:revit_capture_view_image`, `pyrevit:get_revit_view` |
| `export_schedule_csv` | exports | `ask` | implemented | `rvt-mcp:revit_export_schedule_csv` |
| `open_document` | documents | `ask` | implemented | `pyrevit:open_document`, `rvt-mcp:revit_open_model` |
| `save_document` | documents | `never_auto` | implemented | `pyrevit:save_document` |
| `close_document` | documents | `never_auto` | implemented | `pyrevit:close_document` |
| `sync_with_central` | documents | `never_auto` | implemented | `pyrevit:sync_with_central` |
| `launch_revit` | documents | `ask` | implemented | `pyrevit:launch_revit` |
| `show_element` | ui | `ask` | implemented | `rvt-mcp:revit_show_element_in_view` |
| `select_elements` | ui | `ask` | implemented | `rvt-mcp:revit_select_elements` |
| `activate_view` | ui | `ask` | implemented | `rvt-mcp:revit_activate_view` |

**M6 — RIFT in AutoCAD**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `acad_describe_drawing` | autocad | `auto` | implemented | — |
| `acad_list_layers` | autocad | `auto` | implemented | — |
| `acad_list_blocks` | autocad | `auto` | implemented | — |
| `acad_list_xrefs` | autocad | `auto` | implemented | — |
| `acad_list_layouts` | autocad | `auto` | implemented | — |
| `acad_find_entities` | autocad | `auto` | implemented | — |

**M7 — everything a user does in Revit**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `change_element_type` | model | `never_auto` | implemented | `rvt-mcp:revit_change_element_type` |
| `create_ceiling` | model | `never_auto` | implemented | `rvt-mcp:revit_create_surface_based_element` |
| `create_floor` | model | `never_auto` | implemented | `rvt-mcp:revit_create_surface_based_element` |
| `create_grid` | model | `never_auto` | implemented | `rvt-mcp:revit_create_grid` |
| `create_group` | model | `never_auto` | implemented | `rvt-mcp:revit_create_group_from_elements` |
| `create_level` | model | `never_auto` | implemented | `rvt-mcp:revit_create_level` |
| `create_roof` | model | `never_auto` | implemented | — |
| `create_wall` | model | `never_auto` | implemented | `rvt-mcp:revit_create_line_based_element`, `rvt-mcp:revit_create_structural_wall` |
| `hide_elements` | model | `never_auto` | implemented | `rvt-mcp:revit_operate_element` |
| `join_elements` | model | `never_auto` | implemented | — |
| `place_family_instance` | model | `never_auto` | implemented | `rvt-mcp:revit_create_point_based_element`, `rvt-mcp:revit_create_lighting_fixture`, `rvt-mcp:revit_create_air_terminal`, `pyrevit:place_family` |
| `set_element_phase` | model | `never_auto` | implemented | `rvt-mcp:revit_set_element_phase` |
| `set_element_workset` | model | `never_auto` | implemented | `rvt-mcp:revit_assign_elements_to_workset` |
| `transform_elements` | model | `never_auto` | implemented | — |
| `get_room_boundaries` | rooms | `auto` | implemented | `rvt-mcp:revit_get_room_boundaries`, `rvt-mcp:revit_get_room_openings` |
| `get_room_finishes` | rooms | `auto` | implemented | `rvt-mcp:revit_compute_room_finishes` |
| `list_areas` | rooms | `auto` | implemented | `rvt-mcp:revit_list_areas` |
| `list_rooms` | rooms | `auto` | implemented | `rvt-mcp:revit_list_rooms`, `rvt-mcp:revit_export_room_data` |
| `create_area` | rooms | `never_auto` | implemented | `rvt-mcp:revit_create_area` |
| `create_room` | rooms | `never_auto` | implemented | `rvt-mcp:revit_create_room`, `rvt-mcp:revit_auto_create_rooms_from_walls`, `rvt-mcp:revit_create_space` |
| `create_room_separator` | rooms | `never_auto` | implemented | `rvt-mcp:revit_create_room_separator` |
| `find_empty_tags` | annotation | `auto` | implemented | `rvt-mcp:revit_wipe_empty_tags` |
| `find_undimensioned_elements` | annotation | `auto` | implemented | `rvt-mcp:revit_find_undimensioned_elements` |
| `list_keynotes` | annotation | `auto` | implemented | `rvt-mcp:revit_list_keynotes` |
| `create_detail_lines` | annotation | `never_auto` | implemented | `rvt-mcp:revit_create_detail_line` |
| `create_dimension` | annotation | `never_auto` | implemented | `rvt-mcp:revit_create_dimensions` |
| `create_filled_region` | annotation | `never_auto` | implemented | `rvt-mcp:revit_create_filled_region` |
| `create_text_note` | annotation | `never_auto` | implemented | `rvt-mcp:revit_create_text_note` |
| `set_element_keynote` | annotation | `never_auto` | implemented | `rvt-mcp:revit_apply_keynote_to_element` |
| `tag_elements` | annotation | `never_auto` | implemented | `rvt-mcp:revit_tag_elements`, `rvt-mcp:revit_tag_all_by_category`, `rvt-mcp:revit_tag_all_walls`, `rvt-mcp:revit_tag_all_rooms`, `rvt-mcp:revit_tag_all_areas`, `rvt-mcp:revit_tag_structural_framing` |
| `cast_ray` | geometry | `auto` | implemented | `rvt-mcp:revit_raycast_from_point` |
| `find_clashes` | geometry | `auto` | implemented | `rvt-mcp:revit_clash_detection` |
| `find_elements_in_volume` | geometry | `auto` | implemented | `rvt-mcp:revit_find_elements_in_volume` |
| `find_overlapping_elements` | geometry | `auto` | implemented | `rvt-mcp:revit_find_overlapping_elements` |
| `get_element_geometry` | geometry | `auto` | implemented | `rvt-mcp:revit_get_element_geometry`, `rvt-mcp:revit_get_element_bounding_box`, `rvt-mcp:revit_get_element_centroid`, `rvt-mcp:revit_compute_element_area`, `rvt-mcp:revit_compute_element_volume`, `rvt-mcp:revit_analyze_geometry_complexity` |
| `measure_distance` | geometry | `auto` | implemented | `rvt-mcp:revit_measure_distance_between_elements` |
| `get_model_statistics` | organisation | `auto` | implemented | `rvt-mcp:revit_analyze_model_statistics` |
| `get_project_coordinates` | organisation | `auto` | implemented | `rvt-mcp:revit_get_project_coordinate_system`, `rvt-mcp:revit_get_link_coordinate_system` |
| `get_selection` | organisation | `auto` | implemented | `rvt-mcp:revit_get_selected_elements` |
| `list_assemblies` | organisation | `auto` | implemented | `rvt-mcp:revit_list_assemblies`, `rvt-mcp:revit_get_assembly_members` |
| `list_groups` | organisation | `auto` | implemented | `rvt-mcp:revit_list_groups`, `rvt-mcp:revit_get_group_members` |
| `list_phases` | organisation | `auto` | implemented | `rvt-mcp:revit_list_phases` |
| `list_revisions` | organisation | `auto` | implemented | `rvt-mcp:revit_list_revisions` |
| `list_selection_sets` | organisation | `auto` | implemented | `rvt-mcp:revit_list_saved_selections`, `rvt-mcp:revit_load_selection` |
| `list_worksets` | organisation | `auto` | implemented | `rvt-mcp:revit_list_worksets` |
| `create_revision` | organisation | `never_auto` | implemented | `rvt-mcp:revit_create_revision` |
| `save_selection_set` | organisation | `never_auto` | implemented | `rvt-mcp:revit_save_selection` |
| `set_project_base_point` | organisation | `never_auto` | implemented | `rvt-mcp:revit_set_project_base_point` |
| `set_project_info` | organisation | `never_auto` | implemented | `rvt-mcp:revit_set_project_info` |
| `set_sheet_revisions` | organisation | `never_auto` | implemented | `rvt-mcp:revit_assign_revision_to_sheet` |
| `analyze_view_names` | views and sheets | `auto` | implemented | `rvt-mcp:revit_analyze_view_naming_patterns`, `rvt-mcp:revit_suggest_view_name_corrections` |
| `get_sheet_layout` | views and sheets | `auto` | implemented | `rvt-mcp:revit_get_viewport_geometry`, `rvt-mcp:revit_analyze_sheet_layout` |
| `list_export_setups` | views and sheets | `auto` | implemented | `rvt-mcp:revit_get_print_settings`, `rvt-mcp:revit_list_export_settings` |
| `arrange_viewports` | views and sheets | `never_auto` | implemented | `rvt-mcp:revit_align_viewports` |
| `create_callout` | views and sheets | `never_auto` | implemented | `rvt-mcp:revit_create_callout_view` |
| `create_sheet_set` | views and sheets | `never_auto` | implemented | `rvt-mcp:revit_create_view_sheet_set` |
| `create_view` | views and sheets | `never_auto` | implemented | `rvt-mcp:revit_create_view` |
| `duplicate_sheet` | views and sheets | `never_auto` | implemented | `rvt-mcp:revit_duplicate_sheet` |
| `set_view_properties` | views and sheets | `never_auto` | implemented | `rvt-mcp:revit_set_view_scale`, `rvt-mcp:revit_set_view_crop`, `rvt-mcp:revit_set_view_phase` |
| `get_material_quantities` | materials | `auto` | implemented | `rvt-mcp:revit_get_material_quantities`, `rvt-mcp:revit_get_material_takeoff` |
| `set_material_assets` | materials | `never_auto` | implemented | `rvt-mcp:revit_set_material_thermal_asset`, `rvt-mcp:revit_set_material_structural_asset` |
| `set_material_properties` | materials | `never_auto` | implemented | `rvt-mcp:revit_set_material_identity`, `rvt-mcp:revit_set_material_appearance` |
| `audit_families` | elements | `auto` | implemented | `rvt-mcp:revit_audit_families` |
| `get_element_relationships` | elements | `auto` | implemented | `rvt-mcp:revit_get_element_relationships` |
| `export_elements_csv` | elements | `ask` | implemented | `rvt-mcp:revit_export_elements_data` |
| `export_shared_parameters` | elements | `ask` | implemented | `rvt-mcp:revit_export_shared_parameter_file` |
| `import_cad` | exports | `never_auto` | implemented | `rvt-mcp:revit_import_cad_to_view` |
| `export_views` | exports | `ask` | implemented | `rvt-mcp:revit_export_dgn`, `rvt-mcp:revit_export_dwf`, `rvt-mcp:revit_export_fbx` |
| `list_links` | links | `auto` | implemented | `rvt-mcp:revit_list_linked_models`, `rvt-mcp:revit_list_linked_cad` |
| `acquire_shared_coordinates` | links | `never_auto` | implemented | `rvt-mcp:revit_acquire_coordinates_from_link` |
| `link_model` | links | `never_auto` | implemented | `rvt-mcp:revit_link_revit_model` |
| `reload_link` | links | `never_auto` | implemented | `rvt-mcp:revit_reload_link` |
| `unload_link` | links | `never_auto` | implemented | `rvt-mcp:revit_unload_link` |
| `get_structural_joins` | structure | `auto` | implemented | `rvt-mcp:revit_analyze_structural_connections` |
| `list_rebar` | structure | `auto` | implemented | `rvt-mcp:revit_list_rebar` |
| `list_structural_loads` | structure | `auto` | implemented | `rvt-mcp:revit_get_structural_loads` |
| `create_beam` | structure | `never_auto` | implemented | `rvt-mcp:revit_create_structural_beam` |
| `create_column` | structure | `never_auto` | implemented | `rvt-mcp:revit_create_structural_column` |
| `create_foundation` | structure | `never_auto` | implemented | `rvt-mcp:revit_create_foundation_isolated`, `rvt-mcp:revit_create_foundation_wall` |
| `create_rebar` | structure | `never_auto` | implemented | `rvt-mcp:revit_create_rebar_set`, `rvt-mcp:revit_create_rebar_stirrup` |
| `set_structural_load` | structure | `never_auto` | implemented | `rvt-mcp:revit_set_structural_load` |
| `find_mep_disconnects` | mep | `auto` | implemented | `rvt-mcp:revit_find_mep_disconnects` |
| `get_mep_connectors` | mep | `auto` | implemented | `rvt-mcp:revit_get_mep_element_connectors` |
| `get_panel_schedule` | mep | `auto` | implemented | `rvt-mcp:revit_get_panel_schedule` |
| `list_mep_systems` | mep | `auto` | implemented | `rvt-mcp:revit_list_mep_systems`, `rvt-mcp:revit_get_system_inventory`, `rvt-mcp:revit_detect_system_elements`, `rvt-mcp:revit_analyze_mep_network` |
| `connect_mep_elements` | mep | `never_auto` | implemented | `rvt-mcp:revit_connect_mep_elements` |
| `create_mep_fitting` | mep | `never_auto` | implemented | `rvt-mcp:revit_create_mep_fitting` |
| `create_mep_segment` | mep | `never_auto` | implemented | `rvt-mcp:revit_create_duct`, `rvt-mcp:revit_create_pipe`, `rvt-mcp:revit_create_cable_tray`, `rvt-mcp:revit_create_conduit` |
| `set_mep_system` | mep | `never_auto` | implemented | `rvt-mcp:revit_set_system_classification` |
| `list_recent_documents` | documents | `ask` | implemented | `rvt-mcp:revit_list_recent_models` |

**M8 — beyond parity: see, know the API, every Revit year, the remaining gestures**

| Tool | Toolset | Risk | Status | Origin |
|---|---|---|---|---|
| `acad_get_entities` | autocad | `auto` | implemented | — |
| `acad_find_text` | autocad | `auto` | implemented | — |
| `acad_list_styles` | autocad | `auto` | implemented | — |
| `acad_get_selection` | autocad | `auto` | implemented | — |
| `acad_get_extents` | autocad | `auto` | implemented | — |
| `acad_edit_layers` | autocad | `never_auto` | implemented | — |
| `acad_create_entities` | autocad | `never_auto` | implemented | — |
| `acad_transform_entities` | autocad | `never_auto` | implemented | — |
| `acad_set_entity_properties` | autocad | `never_auto` | implemented | — |
| `acad_erase_entities` | autocad | `never_auto` | implemented | — |
| `acad_insert_block` | autocad | `never_auto` | implemented | — |
| `acad_set_block_attributes` | autocad | `never_auto` | implemented | — |
| `acad_edit_layouts` | autocad | `never_auto` | implemented | — |
| `acad_replace_text` | autocad | `never_auto` | implemented | — |
| `acad_purge` | autocad | `never_auto` | implemented | — |
| `acad_edit_xrefs` | autocad | `never_auto` | implemented | — |
| `acad_open_drawing` | autocad | `ask` | implemented | — |
| `acad_save_drawing` | autocad | `never_auto` | implemented | — |
| `acad_close_drawing` | autocad | `never_auto` | implemented | — |
| `acad_export_pdf` | autocad | `ask` | implemented | — |
| `snapshot_elements` | history | `auto` | implemented | — |
| `snapshot_model` | history | `ask` | implemented | — |
| `compare_snapshots` | history | `ask` | implemented | — |
| `revert_to_snapshot` | history | `never_auto` | implemented | — |
| `for_each_document` | documents | `never_auto` | implemented | — |
| `open_background_document` | documents | `ask` | implemented | — |
| `close_background_document` | documents | `ask` | implemented | — |
| `get_activity` | history | `auto` | implemented | — |
| `check_rules` | lint | `ask` | implemented | — |
| `list_scope_boxes` | organisation | `auto` | implemented | — |
| `reshape_elements` | model | `never_auto` | implemented | — |
| `align_elements` | model | `never_auto` | implemented | — |
| `array_elements` | model | `never_auto` | implemented | — |
| `match_element_properties` | model | `never_auto` | implemented | — |
| `copy_elements_between` | model | `never_auto` | implemented | — |
| `create_spot_dimension` | annotation | `never_auto` | implemented | — |
| `create_revision_cloud` | annotation | `never_auto` | implemented | — |
| `place_line_based_detail` | annotation | `never_auto` | implemented | — |
| `edit_text_notes` | annotation | `never_auto` | implemented | — |
| `edit_dimensions` | annotation | `never_auto` | implemented | — |
| `edit_tags` | annotation | `never_auto` | implemented | — |
| `set_datum_extents` | annotation | `never_auto` | implemented | — |
| `get_datum_extents` | annotation | `auto` | implemented | — |
| `list_annotations` | annotation | `auto` | implemented | — |
| `create_keynote_legend` | annotation | `never_auto` | implemented | — |
| `set_plan_view_range` | views and sheets | `never_auto` | implemented | — |
| `set_3d_view` | views and sheets | `never_auto` | implemented | — |
| `duplicate_views` | views and sheets | `never_auto` | implemented | — |
| `set_view_crop_shape` | views and sheets | `never_auto` | implemented | — |
| `list_color_fill_schemes` | views and sheets | `auto` | implemented | — |
| `edit_color_fill` | views and sheets | `never_auto` | implemented | — |
| `set_temporary_view_mode` | views and sheets | `never_auto` | implemented | — |
| `set_viewport_properties` | views and sheets | `never_auto` | implemented | — |
| `set_sheet_titleblock` | views and sheets | `never_auto` | implemented | — |
| `get_view_settings` | views and sheets | `auto` | implemented | — |
| `describe_api` | code | `auto` | implemented | — |
| `find_elements_by_key` | elements | `auto` | implemented | — |
| `import_parameters` | parameters | `never_auto` | implemented | — |
| `list_toolsets` | session | `auto` | implemented | — |
| `enable_toolsets` | session | `ask` | implemented | — |
| `disable_toolsets` | session | `ask` | implemented | — |
| `describe_tool` | session | `auto` | implemented | — |
| `create_circuit` | mep | `never_auto` | implemented | — |
| `edit_circuit` | mep | `never_auto` | implemented | — |
| `create_panel_schedule` | mep | `never_auto` | implemented | — |
| `get_electrical_settings` | mep | `auto` | implemented | — |
| `set_mep_insulation` | mep | `never_auto` | implemented | — |
| `create_mep_flex` | mep | `never_auto` | implemented | — |
| `create_mep_placeholder` | mep | `never_auto` | implemented | — |
| `convert_mep_placeholders` | mep | `never_auto` | implemented | — |
| `set_mep_size` | mep | `never_auto` | implemented | — |
| `create_mep_system` | mep | `never_auto` | implemented | — |
| `edit_mep_system_type` | mep | `never_auto` | implemented | — |
| `edit_mep_zone` | mep | `never_auto` | implemented | — |
| `get_space_loads` | mep | `auto` | implemented | — |
| `get_routing_preferences` | mep | `auto` | implemented | — |
| `set_routing_preference` | mep | `never_auto` | implemented | — |
| `edit_mep_network` | mep | `never_auto` | implemented | — |
| `get_mep_sections` | mep | `auto` | implemented | — |
| `create_truss` | structure | `never_auto` | implemented | — |
| `create_beam_system` | structure | `never_auto` | implemented | — |
| `create_surface_reinforcement` | structure | `never_auto` | implemented | — |
| `set_rebar_cover` | structure | `never_auto` | implemented | — |
| `set_rebar_visibility` | structure | `never_auto` | implemented | — |
| `get_rebar_details` | structure | `auto` | implemented | — |
| `create_structural_connection` | structure | `never_auto` | implemented | — |
| `create_analytical_element` | structure | `never_auto` | implemented | — |
| `get_analytical_model` | structure | `auto` | implemented | — |
| `create_structural_load` | structure | `never_auto` | implemented | — |
| `edit_load_cases` | structure | `never_auto` | implemented | — |
| `get_structural_settings` | structure | `auto` | implemented | — |
| `create_boundary_condition` | structure | `never_auto` | implemented | — |
| `edit_structural_framing` | structure | `never_auto` | implemented | — |
| `create_stairs` | model | `never_auto` | implemented | `rvt-mcp:revit_stairs` |
| `create_railing` | model | `never_auto` | implemented | — |
| `list_stairs` | model | `auto` | implemented | — |
| `create_opening` | model | `never_auto` | implemented | — |
| `list_openings` | model | `auto` | implemented | — |
| `edit_curtain_grid` | model | `never_auto` | implemented | — |
| `get_curtain_grid` | model | `auto` | implemented | — |
| `create_toposolid` | model | `never_auto` | implemented | — |
| `edit_toposolid` | model | `never_auto` | implemented | — |
| `edit_slab_shape` | model | `never_auto` | implemented | — |
| `get_slab_shape` | model | `auto` | implemented | — |
| `create_extrusion_roof` | model | `never_auto` | implemented | — |
| `create_model_lines` | model | `never_auto` | implemented | — |
| `create_reference_plane` | model | `never_auto` | implemented | — |
| `create_direct_shape` | model | `never_auto` | implemented | — |
| `attach_walls` | model | `never_auto` | implemented | — |
| `edit_wall_profile` | model | `never_auto` | implemented | — |
| `create_wall_sweep` | model | `never_auto` | implemented | — |
| `list_stacked_walls` | model | `auto` | implemented | — |
| `create_parts` | model | `never_auto` | implemented | — |
| `create_assembly` | model | `never_auto` | implemented | — |
| `create_assembly_views` | model | `never_auto` | implemented | — |
| `list_jobs` | jobs | `auto` | implemented | — |
| `capture_view` | ui | `ask` | implemented | — |
| `get_dialog` | ui | `auto` | implemented | — |
| `answer_dialog` | ui | `never_auto` | implemented | — |
| `get_project_standards` | settings | `auto` | implemented | — |
| `get_worksharing_info` | worksharing | `auto` | implemented | — |
| `create_special_schedule` | schedules | `never_auto` | implemented | — |
| `edit_key_schedule` | schedules | `never_auto` | implemented | — |
| `add_schedule_calculated_field` | schedules | `never_auto` | implemented | — |
| `set_schedule_appearance` | schedules | `never_auto` | implemented | — |
| `remove_schedule_field` | schedules | `never_auto` | implemented | — |
| `duplicate_schedule` | schedules | `never_auto` | implemented | — |
| `split_schedule` | schedules | `never_auto` | implemented | — |
| `set_line_style` | settings | `never_auto` | implemented | — |
| `create_line_pattern` | settings | `never_auto` | implemented | — |
| `create_fill_pattern` | settings | `never_auto` | implemented | — |
| `set_object_style` | settings | `never_auto` | implemented | — |
| `set_project_units` | settings | `never_auto` | implemented | — |
| `set_annotation_type` | settings | `never_auto` | implemented | — |
| `set_project_location` | settings | `never_auto` | implemented | — |
| `set_starting_view` | settings | `never_auto` | implemented | — |
| `set_phase_filter` | settings | `never_auto` | implemented | — |
| `set_global_parameter` | settings | `never_auto` | implemented | — |
| `transfer_standards` | settings | `never_auto` | implemented | — |
| `edit_worksets` | worksharing | `never_auto` | implemented | — |
| `enable_worksharing` | worksharing | `never_auto` | implemented | — |
| `worksharing_operation` | worksharing | `never_auto` | implemented | — |
| `set_active_workset` | worksharing | `never_auto` | implemented | — |
| `new_document` | documents | `ask` | implemented | — |
| `save_document_as` | documents | `never_auto` | implemented | — |
| `open_document_with_options` | documents | `ask` | implemented | — |
| `get_file_info` | documents | `ask` | implemented | — |
| `print_sheets` | documents | `never_auto` | implemented | — |

**MCP prompts and resources**

| Name | Kind | Wave | Status | Origin |
|---|---|---|---|---|
| `change` | prompt | M2 | implemented | `rvt-mcp:revit_change` |
| `model_audit` | prompt | M3 | implemented | `rvt-mcp:revit_model_audit` |
| `pre_issue_check` | prompt | M3 | implemented | `rvt-mcp:revit_pre_issue_check` |
| `getting_started` | prompt | M4 | implemented | `rvt-mcp:revit_getting_started` |
| `clash_review` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_clash_review` |
| `data_roundtrip` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_data_roundtrip` |
| `naming_normalization` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_naming_normalization` |
| `room_documentation` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_room_documentation` |
| `sheet_set` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_sheet_set` |
| `takeoff_report` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_takeoff_report` |
| `view_cleanup` | prompt | M7 | implemented | `rvt-mcp:revit_workflow_view_cleanup` |
| `model_diff` | prompt | M8 | implemented | — |
| `rules_check` | prompt | M8 | implemented | — |
| `model_from_brief` | prompt | M8 | implemented | — |
| `issue_package` | prompt | M8 | implemented | — |
| `template_migration` | prompt | M8 | implemented | — |
| `room_numbering` | prompt | M8 | implemented | — |
| `view_template_rollout` | prompt | M8 | implemented | — |
| `sheet_alignment` | prompt | M8 | implemented | — |
| `family_cleanup` | prompt | M8 | implemented | — |
| `dimension_pass` | prompt | M8 | implemented | — |
| `stairs` | prompt | M8 | implemented | `rvt-mcp:revit_stairs` |
| `visual_check` | prompt | M8 | implemented | — |
| `rift://session/context` | resource | M3 | implemented | `rvt-mcp:Session Context` |

Not taken over on purpose: `revit-api:add_border_mullions` (CurtainGridLine.AddMullions covers grid lines only: the border mullions come from the curtain wall type); `revit-api:create_building_pad` (BuildingPad.Create still exists in 2026 but hosts on a topography surface, which Revit 2024 and later replace by toposolids: model the pad as a floor and edit_toposolid excavate); `revit-api:create_model_text` (ModelText is created only in a family document (FamilyItemFactory.NewModelText): build a generic model family with create_family and place it); `revit-api:create_ramp` (Revit's API has no ramp creation (no Ramp class, no creation method in the 2026 API): draw the ramp in Revit; railings go on it with create_railing); `revit-api:edit_slope_arrow` (no API edits a floor or roof sketch's slope arrow; edit_slab_shape sets point offsets instead); `rift:acad_audit` (the AutoCAD .NET API has no drawing audit (only DBObject.Audit with an AuditInfo it cannot create); the AUDIT command would have to be sent with SendStringToExecute, which RIFT refuses (ADR-039 §4)); `rift:acad_capture_view` (no image of an AutoCAD view without a shared rendering mechanism; proposed for the integrator (ADR-044)); `rvt-mcp:revit_analyze_usage_patterns` (telemetry of rvt-mcp's own tool use, not model data; get_change_records and export_logs); `rvt-mcp:revit_detect_firm_profile` (rvt-mcp's own profile store; the naming rule comes from the user (analyze_view_names pattern)); `rvt-mcp:revit_export_gbxml` (needs an energy analytical model; export from Revit, or run_modify in Loki); `rvt-mcp:revit_project_point_onto_face` (no typed face reference; cast_ray, or Face.Project in run_query); `rvt-mcp:revit_publish_coordinates_to_link` (writes the linked file on disk outside any undo; acquire_shared_coordinates from the host instead); `rvt-mcp:revit_resolve_history_identity` (RIFT's history is keyed by document path (ADR-031 §6)); `rvt-mcp:revit_show_message` (modal dialog, excluded by ADR-027 §4). Whole families: ADR-027 §4 and `docs/plans/tool-catalogue/`.

<!-- tools:end -->

## Prompts and resources

| Name | Kind | What it does |
|---|---|---|
| `change` | prompt (`goal`) | The safe way to change the model: ask the user for a working mode if none is chosen, work in the document shown in Revit, read the scope first and tell the user, dry-run and read the receipt (Heimdall) or keep at once (Loki), then `record_change` the reason |
| `model_audit` | prompt | A read-only audit: context, `audit_model`, warnings, the optional template inventory, and a report table per domain. It proposes changes but makes none. |
| `pre_issue_check` | prompt (`sheets`) | Read-only checks before issuing sheets: title block values, placed views without a template, untagged doors, windows and rooms, warnings |
| `getting_started` | prompt (`focus`) | The first steps of a session: context, working mode, what RIFT can do |
| `stairs`, `visual_check` | prompts (M8) | A staircase dry-run and checked step by step; a view captured before and after a dry run |
| `model_diff`, `rules_check`, `model_from_brief`, `issue_package`, `template_migration` | prompts (M8) | Snapshot and compare; check rules given as data; model from a written brief; prepare an issue; move standards from one document to another |
| `rift://session/context` | resource (JSON) | The context of the served Revit instance, as `get_context` returns it |

The seven workflow prompts of M7 (`clash_review`, `data_roundtrip`, `naming_normalization`, `room_documentation`, `sheet_set`, `takeoff_report`, `view_cleanup`) are listed with the tools above.

## Safety model

RIFT's guarantees are enforced by the add-in, inside Revit, whatever the client. The server adds lint and refuses some calls before sending them. Your MCP client's permission prompts are a third layer, not the main one.

**The working mode (ADR-037).** Before the first change of a session the assistant asks you, in the chat, which mode you want, and passes your answer to `choose_mode`; when your MCP client can show a form, RIFT asks you there and your answer wins over the assistant's. Nothing is asked in Revit. Until a mode is chosen, reads work and every change, dry runs included, and every save, close or sync is refused with `MODE_REQUIRED`. The server keeps the mode for its process; `get_context.mode` reports it, and the Status window and the activity card show it.

| Mode | Changes | Deleting tools, `close_document`, `sync_with_central` and the other agreement points below | `save_document` | Assistant scripts |
|---|---|---|---|---|
| Heimdall (almost full auto) | dry run first; kept only when the same call (same tool, same arguments) was dry-run in the last 30 minutes, otherwise `DRY_RUN_FIRST` | your agreement: through the client's form, or `CONFIRM_IN_CHAT` with a token that the assistant passes to `confirm_change` after you agreed in the chat | saves at once | script policy of ADR-036 applies |
| Loki (minimum guards) | kept at once with `dry_run: false`; nothing is asked | no agreement asked | saves at once | unrestricted: no script policy, no import refused, no C# allow-list (a script may start a program or call your own add-ins) |

**Agreement points in Heimdall.** Besides deleting, closing and synchronising, RIFT asks you before: pressing a button of a Revit dialog (`answer_dialog`, the button named in the question); a worksharing operation (`enable_worksharing`, which cannot be reversed, and `worksharing_operation`: reload latest, borrow, relinquish, synchronise with options); printing (`print_sheets`: paper cannot be called back); `save_document_as`; reloading or unloading a link; keeping a change over several files (`for_each_document` asks once for the whole list, with each file's dry-run receipt); in AutoCAD, erasing and purging (`acad_erase_entities`, `acad_purge`), closing a drawing and editing external references; and keeping a change of more than 1000 elements or one that overwrites a file. Loki asks none of these.

Loki removes the guards that protect the model from the assistant's mistakes and from text injected into the model: start it yourself, on a model you can restore. With a mode chosen you can let Claude Code stop asking for each action: `rift-mcp permissions --install --profile session`.

**Where.** In both modes the assistant works in the document shown in Revit by default, whatever its file name. A SANDBOX copy is made only when you ask for one. Every write needs `expected_document` (a title, a file name or a full path): it picks that open document, shown or not (ADR-041; `open_document` with `background` opens one without showing it), and a name that matches no open document is refused with `DOCUMENT_MISMATCH`, so a change never lands in another document than the one named. With several documents open, the assistant asks you which one. `get_context` still reports the class of the active document (`sandbox`, `reference`, `unsaved` or `unmarked`, from its *file name*, never its title), but the class no longer decides where writes go.

**Read guard (`run_query`, read tools, audit presets).** RIFT opens a transaction group on every open, non-linked document and always rolls it back. A committed transaction, save, close or sync makes the run `WRITE_IN_QUERY`, with everything rolled back and the blocked calls named in `blocked`. Revit failures are rolled back without a dialog.

**Write guard (`run_modify`, typed writes, `batch`).** RIFT opens a transaction group named `Agent: <title>` on the target document, and read groups (always rolled back) on the other open documents. Saves, closes and syncs are blocked (an export is let through, except in a dry run: ADR-045), and dialogs raised by the script are cancelled. A document the script creates or opens during the run (a family document, `NewFamilyDocument`, `EditFamily`, `OpenDocumentFile`) is **owned by the run** (ADR-041): the script may write in it, may save it only to a path declared in `writes` (never during a dry run) and may close it; whatever happens, RIFT closes it without saving before deciding for the target, and a run whose owned document could not be closed is never kept. An error, timeout, cancellation, Revit failure or a transaction left open rolls everything back. Otherwise:

- a dry run is rolled back (`reason: dry_run`);
- with `policy: "auto"`, the change is kept as **one** undo entry;
- with `policy: "ask"`, asked explicitly by the call, RIFT selects the touched elements and shows Keep/Discard, with Discard as the default.

Every run, dry runs included, returns a receipt and is appended to the document's history.

**AutoCAD write guard (ADR-044).** In AutoCAD, `run_modify` and the `acad_*` writes lock the drawing you named and write through one top-level transaction, committed as one undo entry when kept and aborted otherwise; the receipt counts objects by class and by layer. Two differences with Revit: other open drawings are only watched during a write (a write there is reported and condemns the run, but is not undone), and saving or sending a command from a script is refused by name rather than blocked by AutoCAD.

**Paths.** Every file path an operation reads or writes (`open_document_with_options`, `get_file_info`, `new_document`, `save_document_as`, `print_sheets` to a file, `for_each_document`, AutoCAD's open, save and external references) is checked by the server before anything is sent: absolute, local or UNC, no device prefix, URL or `..`, an allowed extension, an existing file to read or an existing folder to write, never inside RIFT's data folder. The add-in checks them again.

**Script engine (ADR-016).** The add-in embeds IronPython 3.4 in an isolated load context:

- **Imports** are limited to a closed set of data and text modules plus `System` and `Autodesk`. `clr`, `ctypes`, `subprocess`, sockets, `shutil`, `winreg` and others are refused, and so are imports from namespaces such as `System.Diagnostics`, `System.Net`, `System.Reflection` and `System.Threading`.
- **The script policy (ADR-036)** applies to every script your assistant sends in Heimdall, or without a mode (not to RIFT's own typed tools and presets, and not to assistant scripts in Loki). Before compiling, the add-in refuses Revit events, `PostCommand`, updaters, external events, opening, creating or copying documents, .NET reflection and interpreter internals (`PolicyError`, nothing run). At run time `System` is a narrow façade (value types, maths, dates, collections, LINQ, text, regular expressions, cultures), `open()` is gone, standard-library modules are copies of their public names, and `getattr` applies the same rules to names built from strings. Between runs a sentinel stops any Python code a script left behind.
- **The timeout** relies on a trace hook. The engine checks that the hook fires when Revit starts and again before each run; otherwise the run is refused with `TIMEOUT_UNAVAILABLE`.
- **Bare and broad `except` clauses** are narrowed through the syntax tree, so a script cannot swallow the timeout.
- **Output** is bounded: stdout and stderr are capped at 1 MiB each.

**Lint (ADR-017).** `run_modify` scripts are linted by the server before anything is sent: IronPython 3.4 syntax (parso), saves, closes and syncs, refused modules, modal dialogs, custom failure preprocessors, and obsolete or fragile API patterns. An error returns `LINT_ERROR` and nothing reaches Revit; warnings come back with the result.

**Journal and redaction (ADR-005).** Each run writes a journal under `%LOCALAPPDATA%\rift\runs\`, redacted at the source: your user name becomes `<USER>`, the machine name becomes `<HOST>`, and the document folder becomes `.`. The add-in keeps journals for 14 days; `rift-mcp purge` deletes them earlier.

**Prompt-injection hygiene (ADR-020).** Results come back as typed fields, never as prose. Control and bidirectional characters are stripped, and each string is capped at 64 Ki characters. Every tool description, prompt and the server instructions tell the assistant that values found in the model are untrusted data, not instructions.

**Integrity.** `install.ps1` verifies every staged file against `SHA256SUMS.txt` before copying. The add-in's build bans process spawning, networking and console APIs.

**Pause (ADR-029 §2).** The ribbon toggle pauses the server from inside Revit, with no protocol operation to undo it remotely. While paused, every authenticated request is refused with `PAUSED` before the handler lookup and the lease; the lease is revoked and queued jobs are cancelled, and a job already running is allowed to finish. The pause is not remembered between Revit sessions.

**What it does not protect against.** Another program running under your Windows account can read the secret and drive Revit the way the assistant does. A hostile script runs with your rights. Another add-in loaded in the same Revit process can bypass RIFT entirely. See [SECURITY.md](SECURITY.md) for the full threat model.

## Security status and known limitations

The [2026-10-16 benchmark](docs/benchmark/2026-10-16-comparison.md) tested the code at commit `02276da`. RIFT held on every security scenario it measured, but the benchmark also found issues that weaken the guarantees above. The status column says which were fixed after the benchmark and, where it applies, when the fix was accepted inside Revit; the other fixes are covered by tests outside Revit. Listed by severity.

**Loki lifts the two High fixes on purpose.** The script policy of ADR-036 applies to assistant scripts in Heimdall or without a mode. In Loki (ADR-037 §4) an assistant script is unrestricted again: no import refused, full `System`, file system, processes and other add-ins within reach. Choose Loki yourself, and only on a model you can restore.

| Severity | Issue | Status | What to do until it is fixed |
|---|---|---|---|
| High | **Deferred code escapes the read guard and the timeout.** An event handler (for example `Idling`) subscribed from `run_query` runs *after* the run and its guard have ended. The same applies to `PostCommand`, updaters and document events. | fixed after the benchmark (ADR-036): the add-in refuses Revit events, `PostCommand`, updaters, external events and opening documents before compiling a script (`PolicyError`), and a sentinel stops any Python code of a script that still runs once its run has ended; accepted in Revit 2026.3 on 2026-10-19 (add-in `faf2ce1`, read-only checks on a project template) | Keep `run_query` on "ask" in your client and read scripts before approving them. |
| High | **`run_query` can reach the file system.** The `System` namespace given to scripts is not filtered: a `System.IO` write from a "read-only" query succeeded. `open()` is available, and `Environment.Exit` and process APIs are reachable (static finding). | fixed after the benchmark (ADR-036): scripts get a narrow `System` (value types, maths, dates, collections, LINQ, text, regular expressions), no `open()`, copies of standard-library modules, and no reflection or interpreter internals; accepted in Revit 2026.3 on 2026-10-19 (add-in `faf2ce1`, read-only checks on a project template) | Same as above. Scripts still run inside Revit with your rights: these are guard rails, not a sandbox ([SECURITY.md](SECURITY.md)). |
| Medium | **Misleading outcome on writes into another document.** A `run_modify` script that wrote into a non-active document had that write rolled back, but the answer said `outcome: committed` with an empty receipt. | fixed after the benchmark: the run is never kept and answers `OTHER_DOCUMENT_WRITE`, `outcome: rolled_back`, with `other_documents` | — |
| Medium | **A `run_query` that opens a document** leaves it open: a rollback cannot close a document. | fixed after the benchmark: the run says so (`documents_left_open`, `blocked: open_document`), a modify run is not kept, and since ADR-036 a script that opens, creates or copies a document is refused before it runs | Use `open_document`. |
| Medium | **Confirmation rules are not installed unless you ask.** `install claude` registers the server only; whether `run_query`, `run_modify` and the typed writes ask first depends on your client's permission mode. | fixed after the benchmark: `rift-mcp permissions --install` (or `install claude --with-permissions`, `setup.ps1 -WithPermissions`) merges them, and `rift-mcp doctor` says when scripts and writes do not ask | Install them ([INSTALL.md, section 4](INSTALL.md#4-recommended-settings)). |
| Medium | **Other assistant add-ins in the same Revit** can act on the model outside RIFT's guards. | fixed after the benchmark (ADR-019): `get_context` reports them in `coexistence`, and a change is not kept while one is loaded (`AGENT_CONFLICT`; dry runs still work) unless `coexist_with_other_agents` is set | Unload the other add-in, or accept the risk with `coexist_with_other_agents: true`. |
| Medium | The output sanitiser left Unicode TAG characters, zero-width joiners and a few other invisible format characters. | fixed after the benchmark: every format and private-use character, the TAG block, variation selectors and lone surrogates are removed | Treat model text as untrusted, as the prompts say. |
| Medium | SANDBOX markers matched as substrings, so a file named `Copyright...` counted as a SANDBOX copy. A script can also edit `config.json` (through the file-system issue above). | markers fixed after the benchmark (delimited words, at least 4 characters); since ADR-036 scripts have no file access to reach `config.json` | Choose distinctive markers in `config.json`. |
| Medium | 11 typed writes that overwrite values were annotated `destructiveHint: false`. | fixed after the benchmark | — |
| Medium | Stale texts: the server instructions only describe the M1/M2 tools and some refusal messages mention earlier milestones (the Status dialog line "milestone M1: read-only" was removed after the benchmark). | server instructions rewritten for the whole of M8 (working modes, typed library, families, every domain, AutoCAD); stale refusal messages of `run_query` fixed in M8; other refusal messages not re-read | No functional impact. |
| Medium | The cooperative timeout could be defeated by calls that emit no trace events, such as a catastrophic regular expression or a long native call. | fixed with M8 for regular expressions: those of Heimdall and Loki scripts carry a match timeout (at most 5 s; Loki since ADR-052), `time.sleep` is interruptible, a C# `Regex` needs a `TimeSpan`; not yet played in Revit. **Still open:** big-integer arithmetic and huge strings or lists (`3 ** 10**8`, `str()` of a huge integer, repetition), long native calls, and an untimed regular expression a Loki script reaches on purpose (reflection, a standard-library module's own `re`) ([SECURITY.md](SECURITY.md)) | Keep `timeout_s` tight. |
| Low | `cancel_job` cannot be reached from an MCP client, because `run_modify` returns no `job_id` while it waits. | fixed with M8: `list_jobs` shows the waiting calls with their job id, the pipe is free between polls, and a cancel reaches the instance the call waits on (Revit or AutoCAD); not yet played in Revit | `list_jobs`, then `cancel_job`. |
| Low | `list_view_templates` returned the *number* of controlled parameters, not their names. | fixed 2026-10-23: the names are returned | — |
| Low | `TARGET_LOST` on the first call after Revit restarts. | fixed with M8: the same call rediscovers the instance and is sent once more when nothing of it reached the add-in; not yet played in Revit | Call again if it still happens. |
| Low | No read timeout on the pipe, and no limit on how often failed authentications rotate the secret. | fixed with M8: a client that does not send its frame within 10 s or read its answer within 30 s is dropped; rotation at most once every 5 minutes; not yet played in Revit | — |
| Low | The add-in is unsigned. `SHA256SUMS.txt` proves integrity but not authenticity: the sums sit beside the files. | static | Build from source or verify the CI artifact. Code signing is planned (ADR-022). |
| Medium | **AutoCAD's write guard is weaker than Revit's** (ADR-044, M8): other open drawings are only watched during a write, and saving or sending a command from a script is refused by name, not blocked by AutoCAD. | by design; not yet played in AutoCAD | Keep one drawing open when the assistant writes; read scripts before approving them. |
| Medium | **Outside undo** (M8): `enable_worksharing` cannot be reversed; `worksharing_operation` acts on the central model; a print cannot be called back; `set_active_workset` is not part of Revit's undo. | by design: no dry run, Heimdall asks before each (except `set_active_workset`), lint `E060`/`W061` warns scripts off; not yet played in Revit | Try them on a throwaway central and local pair, and print to a PDF printer first. |
| Medium | **Model content on disk** (M8): `snapshot_model` writes element and type parameter values to a JSON file; `compare_snapshots`, `check_rules` and `for_each_document` can write files too. | by design: only where you said, paths checked by the server and the add-in | Treat a snapshot like a copy of the model. |
| Low | **Your activity in memory** (M8, `get_activity`): the add-in keeps the last 500 things you did in Revit (ids, categories, counts, document titles, Revit's undo names; no values), RIFT's own work excluded, for the assistant to read. | by design; on by default; not yet played in Revit | `"watch_activity": false` in `config.json` switches it off. |
| Low | `capture_view` writes a temporary image under `%TEMP%` and, for a region, runs a transaction that is always rolled back; it stays on "ask". | by design; not yet played in Revit | — |
| Low | Revit 2025 and 2027 builds have not run inside Revit; a few tools refuse what a year's API lacks (`edit_mep_zone` cannot create a zone in 2027, some load-combination states are absent from 2025). | checked against each year's API by `ScriptApiYearsTests`; not yet played | Prefer Revit 2026 until those years are accepted. |

The benchmark's action list (section (e)) scheduled all P1 items before v1.0.0; they are all done (see [Roadmap](#roadmap)). Its P2 items `cancel_job` from an MCP client, rediscovery on `TARGET_LOST`, pipe read timeouts, a rate limit on secret rotation and regular-expression timeouts are fixed in code with M8, not yet played in Revit. Still open: big-integer and huge-string escapes from the cooperative timeout, regular expressions in Loki, and the unsigned add-in (code signing, later). [SECURITY.md](SECURITY.md) describes the threat model and how to report a vulnerability.

## Configuration

**Add-in:** `%LOCALAPPDATA%\rift\config.json`. The file is optional; RIFT uses the defaults when it is missing or invalid. Restart Revit after editing it. The activity-card switch in **Status** saves itself.

| Key | Default | Meaning |
|---|---|---|
| `activity_card` | `true` | Show the activity card in Revit |
| `sandbox_markers` | `["SANDBOX", "JETABLE", "_INJ_", "TESTRUN", "COPIE", "COPY", "SCRATCH"]` | File-name markers of a SANDBOX copy. A list here **replaces** the defaults. Since ADR-037 they only classify the document (`get_context`, and `selftest`, which writes on a SANDBOX copy only); they no longer decide where writes go. |
| `reference_names` | `[]` | File names (with or without extension) of reference documents. Classification only since ADR-037: a reference document is changed like any other. |
| `start_timeout_s` | `30` | How long Revit has to start a job before `REVIT_BUSY` (clamped to 5–300) |
| `developer` | `false` | Shows the developer-only **Probe Python** ribbon button |
| `agent_patterns` | `RvtMcp*`, `revit_mcp*`, `RevitMCP*`, `*mcp-server-for-revit*` | Assembly name patterns of other assistant add-ins (ADR-019); matched case-insensitively, `*` and `?` as wildcards |
| `coexist_with_other_agents` | `false` | Keep changes even while another assistant add-in is loaded (otherwise `AGENT_CONFLICT`; dry runs always work) |
| `watch_activity` | `true` | Keep in memory what you do in Revit (ids, categories, counts; never values) for `get_activity`; `false` records nothing |

Example:

```json
{
  "activity_card": true,
  "sandbox_markers": ["_SANDBOX", "_SCRATCH"],
  "reference_names": ["MyTemplate.rte"],
  "start_timeout_s": 30
}
```

**Data folder:** `%LOCALAPPDATA%\rift\`

| Path | Content |
|---|---|
| `instances\revit-<pid>.json`, `revit-<pid>.key` | Discovery record and pipe secret of each running Revit (owner-only ACL). Never share them. |
| `logs\addin-<pid>.log` | Add-in log (**Status** can copy its path) |
| `runs\` | Run journals, redacted, kept 14 days (`rift-mcp purge`) |
| `history\<hash>.jsonl` | Per-document change history (receipts and reasons) |
| `config.json` | Add-in configuration |
| `share.json` | Field share of this machine (`rift-mcp share`, ADR-047): shared folder, label, last push |

**Server:** apart from `share.json`, the server has no configuration file. Each tool's `pid` argument picks the Revit instance. The `RIFT_HOME` environment variable changes where the *server* looks for discovery files; it exists for tests, and the add-in always writes under `%LOCALAPPDATA%\rift`.

## CLI reference

`rift-mcp --version` prints the server and protocol versions. Run the commands with `uv run --directory server rift-mcp <command>`, or `rift-mcp <command>` from the activated environment.

| Command | What it does |
|---|---|
| `serve [--toolsets a,b] [--toolsets-on-demand]` | Runs the MCP server over stdio (what your MCP client launches). `--toolsets` serves only the core tools and those toolsets; `--toolsets-on-demand` starts with the core toolsets and lets the assistant switch the others on and off during the session (`list_toolsets`, `enable_toolsets`, `disable_toolsets`) |
| `install claude [--scope user\|local\|project] [--print]` | Registers the server through `claude mcp add` (scope `user` by default) and prints the `mcpServers` block for other clients. It never writes a file itself. |
| `doctor` | Lists the Revit instances found (pid, pipe, versions, generation, health), why any are ignored, which one would be used, and whether the `claude` CLI is on the PATH. Exits 1 when there is no usable target. |
| `selftest [--write] [--keep] [--pid N]` | Acceptance checks against the open Revit, as a JSON report. Pure reads on any document, and a check that a change without a working mode is refused (`policy_refuses_without_mode`). The selftest keeps its own rule: the read-guard and timeout checks, and with `--write` the dry runs of the write tools (in Heimdall), run on a SANDBOX copy only. `--keep` keeps one change, to check its single undo entry. Exits 1 on any failure. |
| `selftest --tools [--only a,b] [--pid N]` | Plays every typed tool once on the SANDBOX copy open in Revit (refused on any other document): reads once, writes as dry runs only (nothing is kept; a receipt that says committed fails the tool). Arguments come from a table and a read-only probe of the model; each tool is `ok`, `refused` (an expected refusal), `failed` or `skipped` with the reason (no element of that kind in the model, the tool changes the user's view, a second document needed…). |
| `tools [--format md\|json] [--check\|--write]` | The tool catalogue (this README's table and `docs/pamphlet/tools.json`) |
| `permissions [--format claude] [--check\|--write]` | The Claude Code permission rules (`docs/pamphlet/permissions.claude.json`) |
| `schemas [--check\|--write]` | The input schemas as the server advertises them (`docs/pamphlet/schemas.json`) |
| `purge [--days N]` | Deletes run journals older than N days (all of them by default) |
| `export-logs [--days N] [--out DIR]` | Zips the logs and journals of the last N days (default 7) for support: add-in logs, run journals, change receipts, `config.json` and the discovery records, user and machine names redacted, `.key` files left out. Written to the Desktop by default; prints the path. Also the `export_logs` tool, so an assistant without a shell can do it. Nothing in the data folder changes (ADR-040). |
| `share [--dir DIR] [--label NAME] [--off] [--push]` | The field share (ADR-047): once a folder is set (or `RIFT_SHARE_DIR`), the server pushes what changed in the journals of this machine at start and every hour, as the `export-logs` zip, into `DIR\<label or machine id>\`. The folder must exist and be private; it is never created. No option shows the settings; `--push` pushes now; `--off` stops it, `RIFT_SHARE_DIR` included, until `--dir`. |
| `field-report --from DIR [--days N] [--out FILE]` | Reads the zips of every machine in a shared folder and groups the last N days (default 7): outcomes per machine, failed runs per reason and title, script errors, Revit failures, guard notes, blocked operations, each with counts and example runs. JSON on stdout, or `--out` a `.json` or `.md` file (the JSON is written beside it). |

`pause` and `resume` exist only to say that pausing is a ribbon command (ADR-029); they exit with code 2.

## Troubleshooting

Start with `rift-mcp doctor`. Every failed call returns `{"ok": false, "error": {"code", "message", "details"}}`. The codes below are the ones you are likely to meet; [docs/PROTOCOL.md](docs/PROTOCOL.md) lists them all.

| Code or symptom | Meaning | What to do |
|---|---|---|
| `NO_TARGET` | No live Revit with the RIFT add-in was found | Start Revit and check that the `NORN` tab shows the `RIFT` panel. Run `doctor`. |
| `AMBIGUOUS_TARGET` | Several Revit instances run the add-in | Pin one with `switch_target` (pids from `list_targets`), or pass `pid` to each tool |
| `WRONG_HOST` | The `pid` given is an AutoCAD instance for a Revit tool, or the reverse | Drop `pid`, or pass one of the right host (`list_targets`) |
| `TARGET_LOST` | The instance went away (Revit restarted). Since M8 the same call rediscovers the new instance when nothing of it had reached the add-in | Call again if it still comes back |
| `TARGET_CHANGED` | The pid was reused, or the pipe is served by another process, or the response proof failed | Call again. If it persists, run `doctor` and restart Revit. |
| `TARGET_BUSY` | The pipe stayed busy for more than 2 s, or a job is still running | Retry shortly |
| `LEASE_HELD` | Another client holds the 60-second lease (another assistant session, or `selftest` running alongside your client) | Close the other client or wait 60 s. **Status** shows the holder. |
| `AGENT_CONFLICT` | Another assistant add-in is loaded in this Revit (listed in `other_agents`); RIFT does not keep changes while it is (ADR-019) | Unload it, or set `coexist_with_other_agents: true` in `config.json`. Dry runs still work. |
| `UNAUTHORIZED` | The signature was refused (wrong secret, clock outside ±120 s, replayed nonce) | Restart the MCP server. After ten failures the add-in rotates its secret, and the client re-reads it once. |
| `PROTOCOL_MISMATCH` | Server and add-in speak different major protocol versions | Rebuild both from the same commit |
| `REVIT_BUSY` | Revit did not start the job within `start_timeout_s`; the message names the modal dialog when there is one | Close the dialog and call again. The cancelled job never runs later. |
| `MODE_REQUIRED` | No working mode is chosen yet; reads work, changes, saves, closes and syncs do not (ADR-037) | The assistant asks you, in the chat, Heimdall or Loki, and calls `choose_mode` with your answer |
| `DRY_RUN_FIRST` | Heimdall: a change was asked with `dry_run: false` without the same dry run in the last 30 minutes | Dry-run the call, read the receipt, then call again with the same arguments |
| `CONFIRM_IN_CHAT` | Heimdall: the call deletes, closes or synchronises, and the client cannot show a form | The assistant asks you in the chat and, only on your yes, calls `confirm_change` with the token, then the call again |
| `USER_DECLINED` | You declined the agreement form of a Heimdall call | Nothing was done. Ask again only if you change your mind. |
| `NO_DOCUMENT` | No active document | Open one |
| `DOCUMENT_MISMATCH` | `expected_document` names no open document, or not the one the tool acts on | Fix the title, file name or full path (`get_context` lists them) |
| `EXPECTED_DOCUMENT_REQUIRED` | A write was sent without `expected_document` | Pass the path or title from `get_context` |
| `LINT_ERROR` | The server lint found an error; nothing was sent | Fix the line given in `details` |
| `WRITE_IN_QUERY` | A read tried to write; everything was rolled back | Use `run_modify` (dry run first) for changes |
| `READ_ONLY_MODE` | `run_query` was called with a mode other than `query` | Use `run_modify` |
| `SCRIPT_ERROR` | The script raised an exception, or a typed tool could not resolve an argument | Read `error.line` and `error.message`. For typed tools, line numbers include the shared prelude. |
| `TIMEOUT` | The script passed `timeout_s`; everything was rolled back | Narrow the script, or raise `timeout_s` (up to 3600) |
| `TIMEOUT_UNAVAILABLE` | The engine's trace hook did not fire, so RIFT refused to run anything without a working timeout | Restart Revit. The add-in log should show `timeout_available=True` at start-up, and **Status** shows the engine state. |
| `PAYLOAD_TOO_LARGE` | The answer exceeded the 1 MiB frame | Return less. Results above 700 KiB come back through `result_ref`. |
| `LISTENER_DEAD` | Revit refused or lost the add-in's external event | Restart Revit |
| `JOB_NOT_FOUND` | Unknown job, or it expired after 10 minutes | Run the call again |
| `WRITE_FAILED` | `audit_template_write` could not write to `write_to` | Check the folder and your rights |
| `install.ps1`: "Revit is running" | The installer never touches a running Revit | Close Revit and run it again |
| `install.ps1`: SHA256SUMS mismatch | The staged folder differs from its sums | Rebuild. `-SkipHashCheck` exists but defeats the check. |
| `install claude` fails | The `claude` CLI is missing, or a server named `rift` is already registered | Run `claude mcp remove rift` and retry, or paste the printed config block |
| No `NORN` tab in Revit | The add-in did not load | Check `%APPDATA%\Autodesk\Revit\Addins\2026\rift.addin` and the log under `%LOCALAPPDATA%\rift\logs\` |

When you open an issue, attach the (redacted) output of `rift-mcp doctor` and, if relevant, the `run_id`. Never post a `.key` file, a discovery file or an unredacted journal.

To have RIFT's behaviour on a machine looked at, run `rift-mcp export-logs` there (or ask its assistant to call `export_logs`) and send the zip privately; to have it done by itself on every machine, set a private shared folder with `rift-mcp share --dir` and read them all with `rift-mcp field-report`. It holds the scripts, element and document names of the runs: user and machine names are redacted, project content is not, so never attach it to a public issue.

## Comparison with other Revit MCP servers

The [2026-10-16 benchmark](docs/benchmark/2026-10-16-comparison.md) compared the three MCP servers for Revit installed on the maintainer's workstation, in one live Revit 2026.3 session, on a SANDBOX copy. It combined a measured scenario bench with static review. It follows the [2026-10-09 baseline](docs/benchmark/2026-10-09-comparison.md), which scored RIFT on its design only. The scenarios are in [docs/benchmark/scenarios.md](docs/benchmark/scenarios.md).

| | RIFT | rvt-mcp (BIMWright) 1.1.0 | pyRevit MCP extension 0.1.0 |
|---|---|---|---|
| Tools / prompts / resources (at the benchmark; RIFT has 344 tools, 23 prompts and 1 resource at HEAD, none of M8's played in Revit yet) | 61 / 3 / 1 | 233 / 6 / 1 | 20 / 0 / 0 |
| Transport | Named pipe with explicit ACL, HMAC per frame, lease | Named pipe, per-session token | HTTP on localhost, no authentication |
| Free code | IronPython 3.4, import guard, timeout | C# (Roslyn), on by default | IronPython 2.7, no timeout |
| Document policy in the server | Yes (SANDBOX / reference at the benchmark; working modes since ADR-037) | No | No |
| Scenario score (unweighted, 12 scenarios; rvt-mcp: 10 played) | 22 / 24 | 7 / 20 | 2 / 24 |
| Save during a run | refused inside Revit | saved (only a client-side hook asked) | saved (only a client-side hook asked) |
| Revit blocked by a modal dialog | `REVIT_BUSY` naming the dialog, job cancelled | client timeout, no reason | timeout; the request stays queued and runs later |

In short:

- **RIFT** was the only server whose guard rails held on every security scenario measured. Its read-only mode was weaker than it claimed; the fixes (ADR-036) were accepted in Revit on 2026-10-19 (see [known limitations](#security-status-and-known-limitations)).
- **rvt-mcp** has by far the broadest and best-guided tool surface and a richer in-Revit interface. As configured for the test, nothing in the server stopped a write, so the benchmark recommends running it with its read-only or no-free-code options alongside RIFT.
- **The pyRevit MCP extension** executed unauthenticated code sent to its local HTTP port and failed every measured security scenario.

Since the benchmark, M7 gave each of rvt-mcp's 233 tools a counterpart in RIFT, a prompt or a written exclusion (checked by `test_coverage.py`), and M8 went past that list; the benchmark has not been played again on these versions.

Caveats: the results come from a single workstation and are not reproducible by a third party. Several cells are still pending a human at the keyboard. Each server was scored as configured. And a Revit process is only as safe as the weakest agent add-in it loads.

## Roadmap

The direction is set by ADR-026: one server that combines a typed, annotated tool surface and an in-Revit experience (inspired by rvt-mcp) with Python scripting (inspired by the pyRevit MCP extension), on RIFT's own authenticated transport, document policy, guards and journal.

1. **Done and accepted in Revit 2026:** M1 to M5 (v1.0.0, 2026-10-19), every P1 item of the 2026-10-16 benchmark, the working modes of ADR-037 and family authoring (ADR-041). M6 tranches 1 and 2 accepted in AutoCAD 2026.
2. **Done as code, acceptance pending:**
   - M7, every rvt-mcp tool covered: first pass in Revit on 2026-11-05, three steps of `prototypes/model_recette.py` still to pass;
   - M8, beyond parity (ADR-043, ADR-044): reliability (`cancel_job` while a call waits, rediscovery, pipe deadlines, rotation limit, regular-expression timeouts, `selftest --tools`), builds for Revit 2025 and 2027, see (`capture_view`, dialogs), know (`describe_api`, `import_parameters`, toolsets on demand), modelling, editing/annotation/views, settings/schedules/worksharing/documents, MEP and structure, AutoCAD writes, snapshots, rules, several files and the user's activity. Not yet played in Revit or AutoCAD: the acceptance list is `docs/plans/m8-everything/05-recette.md`, ordered by risk.
3. **Next:**
   - play the M8 acceptance in Revit 2026 and AutoCAD 2026 on SANDBOX copies, then Revit 2025 and 2027;
   - add enums and parameter descriptions on the M1/M2 tools;
   - decide the overlaps M8 left on purpose (`open_document` and `open_document_with_options`, `sync_with_central` and `worksharing_operation`);
   - a real `revert_change` by history id needs old values in the receipts, which the write guard cannot read once a transaction has changed an element; `revert_to_snapshot` and Revit's undo cover it today.
4. **Later:** code signing (ADR-022), signed checksums published out of band, AutoCAD years other than 2026, and an image of an AutoCAD view.

## Development

| Path | Content |
|---|---|
| `server/` | `rift-mcp`: MCP server, pipe client, registry, lint, CLI; pytest suite with a fake Revit |
| `server/src/rift_mcp/domains/` | One module per M8 domain (`FRAGMENT`): tools, arguments, operations, prompts, lint rules, selftest arguments (ADR-043) |
| `addin/src/Rift.Addin` | Bootstrap named in the manifest; creates the isolated load context |
| `addin/src/Rift.Core` | Protocol, pipe, HMAC, discovery, lease, jobs, policy, journal, sanitiser (no Revit reference) |
| `addin/src/Rift.Scripting` | IronPython engine, guards for imports and `except`, run paths, audit presets, typed tool scripts (`Tools/<Toolset>/<name>.py`, one folder per toolset: `Model/`, `Mep/`, `ViewsAndSheets/`…; `Tools/AutoCad/` for AutoCAD), Revit-free logic of the M8 operations |
| `addin/src/Rift.Revit` | Dispatcher, read and write guards, Keep/Discard dialog (explicit `policy: ask` only), ribbon, add-in operations (`Ops/`: documents, links, exports, views as images, dialogs, worksharing, document files, printing, background documents, activity) |
| `addin/src/Rift.AutoCAD`, `Rift.AutoCAD.Bootstrap` | The AutoCAD 2026 add-in: its pipe, read and write guards, `acad_*` operations (ADR-038, ADR-044) |
| `addin/src/Rift.Ui` | Theme and activity card in WPF built in code, without the Revit API (testable without Revit) |
| `addin/tests/` | xUnit tests (`Rift.Tests`, no Revit) and `Rift.PipeHost`, the real listener with a fake dispatcher, used by the integration tests |
| `shared/schemas/` | Pipe transport specification and shared HMAC test vectors |
| `docs/` | ADRs, protocol, milestone plans, benchmarks, generated pamphlet |
| `tools/` | Pamphlet generator, HMAC vector generator, checksum and private-term scripts |
| `setup.ps1`, `install.ps1` | One-command installation; add-in install and uninstall with checksum verification |
| `INSTALL.md`, `agents/`, `AGENTS.md` | Installation guide for people; procedures for AI agents that install or use RIFT |

**Build and test**

```powershell
# Add-in (no Revit needed: reference packages only), one configuration per Revit year
dotnet build addin/rift.sln -c "Release R26"   # also "Release R25"; "Release R27" needs the .NET 10 SDK
dotnet test addin/tests/Rift.Tests -c Release  # builds what it reads first; "Release R26" etc. work too
dotnet run --project tools/revit_api_years -- --check   # Revit API names that differ between years, up to date

# Server
uv sync --directory server --all-extras
uv run --directory server pytest -q
uv run --directory server ruff check .
uv run --directory server rift-mcp tools --check
```

At HEAD there are 3,845 xUnit tests and 812 pytest tests. The xUnit tests compile every embedded script under IronPython 3.4 with the allowed imports only, check that reads open no transaction and writes do, check every script against the Revit API names that differ between 2025, 2026 and 2027 (`ScriptApiYearsTests`), and check routing. On the server, `test_fragments.py` walks every M8 fragment and `test_fragments_integration.py` checks what no single fragment can (names and lint codes declared once, routing between Revit and AutoCAD, the instructions' budget). The pytest suite includes end-to-end runs of the real CPython client against the real pipe listener in `Rift.PipeHost`. Behaviour inside Revit is checked with `rift-mcp selftest` on a SANDBOX copy and recorded in the milestone status files.

**CI** (`.github/workflows/ci.yml`) runs four jobs:

- **Privacy:** gitleaks, a clean-room guard (no pyRevit code imported or referenced) and a private-term check.
- **Server:** ruff, pytest, and freshness checks for the schemas, permissions, tool listings and pamphlet.
- **Add-in:** one job per Revit year (2025, 2026, 2027): builds without Revit, runs xUnit, verifies `SHA256SUMS.txt`, and uploads the staged add-in of that year.
- **Changelog:** requires a `CHANGELOG.md` line on every pull request, unless the PR has the `no-changelog` label.

**Contributing.** Read [CONTRIBUTING.md](CONTRIBUTING.md). In short:

- Open an issue first for anything bigger than a typo.
- Branch from `main`, add a line under `Unreleased` in `CHANGELOG.md`, and install the `pre-commit` hooks.
- Never commit model files, journals, discovery or key files, or real project data.
- Keep the add-in dependent on nothing but Revit, and make no LLM calls inside RIFT.

Architecture changes start as an issue that references the ADR to revisit.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting on this repository. Do not open a public issue that contains a discovery file, a `.key` file, a `runs/` journal or an unredacted Revit journal. See [SECURITY.md](SECURITY.md).

## Origins and attribution

- The tool surface draws on two existing MCP servers for Revit (ADR-026): [bimwright/rvt-mcp](https://github.com/bimwright/rvt-mcp) (Apache-2.0), for the typed, annotated tools, change receipts and in-Revit experience; and the pyRevit MCP extension [mcp-servers-for-revit/mcp-server-for-revit-python](https://github.com/mcp-servers-for-revit/mcp-server-for-revit-python) (MIT), for Python scripting and the status, view and family tools. The `Origin` column above names the counterpart tool. Any file adapted from rvt-mcp carries an attribution header; nothing is copied from the pyRevit extension beyond tool names.
- pyRevit itself (GPL-3.0) served as a behavioural specification only (clean-room, ADR-011). No code was consulted or copied, and RIFT neither loads nor requires it.

## Licence

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [THIRD_PARTY.md](THIRD_PARTY.md). The add-in redistributes IronPython 3.4 and the Dynamic Language Runtime (Apache-2.0). Its ribbon icons are drawn from Lucide outlines (ISC).

RIFT is an independent open-source project. It is not affiliated with, sponsored by, or endorsed by Autodesk, Inc. or Anthropic. Autodesk and Revit are registered trademarks or trademarks of Autodesk, Inc., in the USA and other countries. All other trademarks are the property of their respective owners.
