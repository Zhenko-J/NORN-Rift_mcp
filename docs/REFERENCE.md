# Reference

How RIFT works in detail, requirements and supported Revit years in detail, prompts and resources, configuration and the command line. The [README](../README.md) gives the short version.

## How it works in detail

1. **Discovery.** At start-up, the add-in writes `%LOCALAPPDATA%\rift\instances\revit-<pid>.json` (pipe name, versions, generation). Next to it, `revit-<pid>.key` holds a 32-byte secret, with an owner-only ACL. The server trusts a record only if the pid is alive, its creation time matches, and the process serving the pipe is that pid.
2. **Authentication and lease.** Signatures are accepted within a ±120 s window, and each nonce can be used once. After ten failed attempts, the add-in rotates the secret. Only one client holds the 60-second lease; any other client gets `LEASE_HELD` and its request does not run.
3. **Execution.** Each request becomes a job on the Revit API thread. If Revit does not start the job within `start_timeout_s` (30 s by default), for example because a modal dialog is open, the answer is `REVIT_BUSY`. The job is cancelled and never runs later.
4. **Guards.** Reads go through the read guard. Writes go through the working mode (the Heimdall checks in the server, `MODE_REQUIRED` in the add-in), then the write guard (see [Safety model](SAFETY.md#safety-model)). Typed tools are embedded IronPython scripts that take the same two paths (ADR-032).
5. **Answers.** Results are JSON, sanitised and capped at 1 MiB per frame. A result larger than 700 KiB stays in the run journal and comes back as a `result_ref` with a preview.
6. **Hosts.** AutoCAD's add-in writes `acad-<pid>.json` and serves `rift-acad-<pid>` the same way. Each tool names its hosts: `acad_*` tools go only to AutoCAD, Revit tools only to Revit (`WRONG_HOST` otherwise), and the session, code and history tools (`get_context`, `run_query`, `run_modify`, `record_change`, `get_change_records`, `cancel_job`, `list_jobs`) to either.
7. **Long calls.** The server holds the pipe at most 2 s per request and polls a long job, so `list_jobs` and `cancel_job` get through while a call waits; a call that failed before reaching the add-in rediscovers the instance and is sent once more.

Since M8 (ADR-043) a domain of tools is one server module, `server/src/rift_mcp/domains/<domain>.py`, that declares its tools, arguments, add-in operations, prompts, lint rules and selftest arguments; the registry, the MCP surface, the generated listings and the add-in (C# operations marked `[DiscoveredToolHandler]`, scripts under `Tools/`) find them without a shared list to edit.

In Revit, a non-modal **activity card** shows when a client connects and when each call ends. It shows the MCP tool name and the error code the client received, never script text or model data. You can turn it off from **status**. The **history** button lists every call of the session (tool, result, error code, duration and, for a write, what it added, modified or deleted). The RIFT panel has four buttons: **server on**, **status**, **mode** (switches Heimdall / Loki; the chat can switch it too, the last choice wins) and **history**; the tool catalogue opens from **status**. Baked commands are reviewed in the chat: the assistant shows you the script, and accepts it (`accept_baked_tool`) or rejects it only on your answer.

The wire protocol is documented in [docs/PROTOCOL.md](PROTOCOL.md), with a normative pipe description in [shared/schemas/transport-pipe.md](../shared/schemas/transport-pipe.md). The architecture decisions (ADR-001 to ADR-058) are in [docs/DECISIONS.md](DECISIONS.md).

## Requirements in detail

| Component | Requirement |
|---|---|
| Operating system | Windows 11 (Windows only: named pipes and Windows ACLs) |
| Revit | Autodesk Revit 2025, 2026 or 2027 (see [supported Revit years](#supported-revit-years-in-detail)); only 2026 has been exercised inside Revit. |
| AutoCAD (optional) | AutoCAD 2026, for the `acad_*` tools (milestones M6 and M8). |
| Building the add-in | .NET SDK 8.0.400 or later for Revit 2025 and 2026; .NET SDK 10 for Revit 2027 (`addin/global.json` rolls forward to the newest SDK installed, which then builds every year). Revit does not need to be installed for the build. |
| Installing the add-in | PowerShell 7 (`pwsh`). Revit must be closed. With `setup.ps1 -FromRelease` the add-in comes from a [release](#releases) and no .NET SDK is needed. |
| Server | Python 3.13 and [uv](https://docs.astral.sh/uv/) |
| MCP client | Any stdio MCP client. `rift-mcp install claude` automates the Claude Code setup; other clients get a config block to paste. |

## Supported Revit years in detail

One build per year, each installed in its own `%APPDATA%\Autodesk\Revit\Addins\<year>\` folder with its own `SHA256SUMS.txt`. The list lives in `addin/Directory.Build.props` (`RiftRevitYears`); `setup.ps1`, the CI matrix and the tests read or check it.

| Revit | Runtime | Build configuration | Status |
|---|---|---|---|
| 2027 | .NET 10 | `Release R27` (.NET SDK 10) | Configured, built only by its CI job with the .NET 10 SDK (not on a machine without that SDK). The add-in's Revit code was compiled against the 2027 API and .NET 10 reference assemblies outside the SDK, without errors. Not yet exercised inside Revit. |
| 2026 | .NET 8 | `Release R26` | The reference year: M1 to M5 accepted inside Revit 2026.3, M7 partly; M8 not yet played. |
| 2025 | .NET 8 | `Release R25` | Builds; not yet exercised inside Revit. |
| 2024 and earlier | .NET Framework 4.8 | none | Not supported: the add-in isolates its dependencies in an `AssemblyLoadContext` (ADR-021), which .NET Framework does not have, and its code needs .NET 8. |

The C# code compiles per year with constants `REVIT2025`, `REVIT2026`, `REVIT2027` and `REVIT2025_OR_GREATER`… The IronPython tool scripts are shared by every year: `ScriptApiYearsTests` checks them against the Revit API names that differ between the years (generated from the reference assemblies by `tools/revit_api_years`), and a script that uses one handles it at run time and declares it with a `# rift-years:` line. The server needs nothing per year: it reads the Revit version from the add-in's discovery record (`rift-mcp doctor`, `list_targets`, `get_context`).

## Releases

A tag `v<version>` runs `.github/workflows/release.yml`. It refuses a tag that is not the version of `addin/Directory.Build.props` and `server/pyproject.toml`, or a version without a section in `CHANGELOG.md` (`tools/release_check.py`); it then runs the jobs of `ci.yml`, packs what they staged (`tools/package_release.ps1`) and attaches to the GitHub release of the tag:

| File | Content | Unpacks into |
|---|---|---|
| `rift-<version>-revit-<year>.zip` (2025, 2026, 2027) | `rift.addin` and the `rift` folder, with its own `SHA256SUMS.txt` | `%APPDATA%\Autodesk\Revit\Addins\<year>\` |
| `rift-<version>-autocad-2026.zip` | `RIFT.bundle` | `%APPDATA%\Autodesk\ApplicationPlugins\` |
| `SHA256SUMS.txt` | the SHA-256 of each zip, one `<hash>  <file>` line per zip | — |

The release notes are the section of that version in `CHANGELOG.md`. When the repository variable `PUBLISH_PYPI` is `true`, the same run publishes the server (`rift-mcp`, sdist and wheel built by `uv build`) on PyPI by trusted publishing, without a stored token. Started by hand from the Actions tab, the workflow is a rehearsal: it builds and packs, keeps the files as run artifacts and publishes nothing.

Installing from a release:

| Command | What it does |
|---|---|
| `pwsh -File setup.ps1 -FromRelease [version]` | The whole installation, with the add-in of the latest release (or of `version`, `1.1.0` or `v1.1.0`) instead of a local build. Every zip is checked against `SHA256SUMS.txt` before any is unpacked; a mismatch stops the installation and nothing is installed. |
| `pwsh -File setup.ps1 -ReleaseDir <folder>` | The same from a folder that already holds `SHA256SUMS.txt` and the zips: nothing is downloaded. With `-CheckOnly`, the hashes are verified and nothing is unpacked. |
| `pwsh -File tools/get_release.ps1 -Years 2026 [-Acad] [-Version V] [-ReleaseDir DIR] -Destination DIR` | The download-and-verify step alone: unpacks into `DIR\<year>\` and `DIR\acad-2026\`, the layout `install.ps1 -Source DIR` and `tools\dev-deploy-acad.ps1 -Source DIR\acad-2026\RIFT.bundle` read. `-VerifyOnly` checks the hashes and unpacks nothing; `-BaseUrl` serves a fork or a mirror. |

`SHA256SUMS.txt` and the zips come from the same release: the check tells an incomplete or altered download from the published file. It does not prove who published the release.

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

The seven workflow prompts of M7 (`clash_review`, `data_roundtrip`, `naming_normalization`, `room_documentation`, `sheet_set`, `takeoff_report`, `view_cleanup`) are listed in the [tool catalogue](TOOLS.md).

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
| `default_mode` | `loki` | The working mode a session starts in (ADR-054): `loki`, `heimdall`, or `ask` (no mode until you choose in the chat). `rift-mcp default-mode` shows or writes it; the ribbon and the chat switch for the current Revit session only. |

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
| `serve --profile NAME` | The same server with a named surface instead of toolset names (see [Serve profiles](#serve-profiles)): `read`, `document`, `model`, `mep`, `structure` or `autocad`. An unknown name is refused with the list. Adds to `--toolsets`; not with `--toolsets-on-demand`. Without it nothing changes: every tool is listed. |
| `install claude [--scope user\|local\|project] [--print]` | Registers the server through `claude mcp add` (scope `user` by default) and prints the `mcpServers` block for other clients. It never writes a file itself. |
| `install claude --with-permissions [--profile ask\|loki\|session]` | Also merges the permission rules of that profile into the Claude Code settings of the scope (see [Permission profiles](#permission-profiles)); `--permission-profile` is the same option. |
| `doctor` | Lists the Revit instances found (pid, pipe, versions, generation, health), why any are ignored, which one would be used, and whether the `claude` CLI is on the PATH. Exits 1 when there is no usable target. |
| `selftest [--write] [--keep] [--pid N]` | Acceptance checks against the open Revit, as a JSON report. Pure reads on any document, and, when no mode is in force (`default_mode` `ask`), a check that a change without a working mode is refused (`policy_refuses_without_mode`). The selftest keeps its own rule: the read-guard and timeout checks, and with `--write` the dry runs of the write tools (in Heimdall), run on a SANDBOX copy only. `--keep` keeps one change, to check its single undo entry. Exits 1 on any failure. |
| `selftest --tools [--only a,b] [--pid N]` | Plays every typed tool once on the SANDBOX copy open in Revit (refused on any other document): reads once, writes as dry runs only (nothing is kept; a receipt that says committed fails the tool). Arguments come from a table and a read-only probe of the model; each tool is `ok`, `refused` (an expected refusal), `failed` or `skipped` with the reason (no element of that kind in the model, the tool changes the user's view, a second document needed…). |
| `tools [--format md\|json] [--check\|--write]` | The tool catalogue (`docs/TOOLS.md` and `docs/pamphlet/tools.json`) |
| `permissions [--format claude] [--check\|--write]` | The Claude Code permission rules (`docs/pamphlet/permissions.claude.json`) |
| `permissions --profile ask\|loki\|session [--install [--scope user\|local\|project]]` | Prints the rules of a profile, or with `--install` merges them into the Claude Code settings of the scope (a backup first; every other rule is kept). `--check` and `--write` cover the generated file, which is the `ask` profile. |
| `schemas [--check\|--write]` | The input schemas as the server advertises them (`docs/pamphlet/schemas.json`) |
| `purge [--days N]` | Deletes run journals older than N days (all of them by default) |
| `export-logs [--days N] [--out DIR]` | Zips the logs and journals of the last N days (default 7) for support: add-in logs, run journals, change receipts, `config.json` and the discovery records, user and machine names redacted, `.key` files left out. Written to the Desktop by default; prints the path. Also the `export_logs` tool, so an assistant without a shell can do it. Nothing in the data folder changes (ADR-040). |
| `share [--dir DIR] [--label NAME] [--off] [--push]` | The field share (ADR-047): once a folder is set (or `RIFT_SHARE_DIR`), the server pushes what changed in the journals of this machine at start and every hour, as the `export-logs` zip, into `DIR\<label or machine id>\`. The folder must exist and be private; it is never created. No option shows the settings; `--push` pushes now; `--off` stops it, `RIFT_SHARE_DIR` included, until `--dir`. |
| `field-report --from DIR [--days N] [--out FILE]` | Reads the zips of every machine in a shared folder and groups the last N days (default 7): outcomes per machine, the failure rate (`rates`: calls, failures and rate overall, per tool and per error code, the share of tasks that succeeded at the first call, the ten worst tools; a call refused before a run, such as a busy answer or a lint error, is in no journal and so in no count), failed runs per reason and title, script errors, Revit failures, guard notes, blocked operations, each with counts and example runs. JSON on stdout, or `--out` a `.json` or `.md` file (the JSON is written beside it). |
| `default-mode [MODE]` | Shows, or with `loki`, `heimdall` or `ask` writes, the `default_mode` key of the add-in's `config.json` (ADR-054): the working mode a session starts in. In force at the next start of Revit and of the server; every other key is kept. Revit is not called. |

`pause` and `resume` exist only to say that pausing is a ribbon command (ADR-029); they exit with code 2.

### Serve profiles

A profile is a named start-up list for people who do not know toolset names. It is layered on the toolset mechanism: the core toolsets (context, session, targets, code, history, jobs, safety, ui, documents: 46 tools) are always listed, and the other toolsets stay one `enable_toolsets` away, `read` excepted.

| Profile | Tools listed | Toolsets beside the core |
|---|---|---|
| *(none)* | 345 | every toolset, as before |
| `read` | 113 | every toolset, and of each only the tools annotated read-only. The write tools of the core are not served either (`run_query`, `run_modify`, `batch`, `choose_mode`, `enable_toolsets`, `cancel_job`…), and nothing brings a write tool back in that session: the user restarts the server without the profile |
| `document` | 157 | elements, views and sheets, sheets, view templates, filters and graphics, annotation, schedules, organisation, exports |
| `model` | 141 | elements, model, families, rooms, materials, parameters, geometry |
| `mep` | 111 | elements, mep, families, parameters, geometry |
| `structure` | 149 | elements, structure, model, families, parameters, geometry |
| `autocad` | 72 | autocad |

In an MCP client's configuration the profile goes in the server's arguments: `"args": ["serve", "--profile", "document"]`. `list_toolsets` reports the profile of the session. A profile changes what is listed, not what is allowed: the working mode, the document policy and the permission list apply as before.

`read_many {calls: [{tool, arguments}]}` (core) runs up to ten read-only tools in one call and returns one result per call: the tool's own answer, or its error; a failed call does not stop the others. Each call takes the path of a direct call (same arguments, target, document and read guards). It refuses, call by call, a tool that is not annotated read-only, a read the permission list asks about (`capture_view`, `get_file_info`), a tool that is not listed now, and itself.

### Permission profiles

How much Claude Code asks before a RIFT tool runs (`rift-mcp permissions --install --profile <name>`). The working mode (Heimdall or Loki) is another layer and applies in every profile.

| Profile | Claude Code asks before |
|---|---|
| `ask` (default) | every script, write, history and job-control tool. Reads run without a prompt, and so does `close_background_document`, which closes only a document RIFT opened itself |
| `loki` | what Revit cannot undo or what the user loses, and nothing else: `delete_elements`, `delete_view_template`, `unload_family`, `remove_parameter_binding`, `purge_unused`, `acad_erase_entities`, `acad_purge`, `close_document`, `acad_close_drawing`, `sync_with_central`, `enable_worksharing`, `worksharing_operation` |
| `session` | nothing: the working mode alone governs changes |

The `loki` list is written by hand in `server/src/rift_mcp/settings.py` (`LOKI_ASK`), beside the list of the other destructive tools it allows and why (`LOKI_ALLOW`: scripts and `batch`, saving, links and xrefs, printing, `answer_dialog`, tools that remove through an argument). A test derives from the registry every tool that deletes, is annotated destructive beyond a typed overwrite, or needs the user's agreement in Heimdall, and fails when one is in neither list. A rule is per tool: `run_modify` and `batch` are allowed whole, so a script that deletes is not asked about by the client in this profile.

## Tools by domain

Moved here from the README. The generated, complete catalogue is [TOOLS.md](TOOLS.md).

| Domain (toolsets) | Tools | What for |
|---|---|---|
| Session, context, targets, jobs | 13 | Working mode, agreements, toolsets on demand, Revit/AutoCAD instances, long calls |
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

## Architecture diagram

Moved here from the README; the prose is in [How it works in detail](#how-it-works-in-detail).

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
