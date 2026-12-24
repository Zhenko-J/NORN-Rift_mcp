# Field delivery — design

Written on 2026-12-11, revised the same day after the review and the maintainer's answers. Status: awaiting the
maintainer's approval.

> This file lives in the public RIFT repository: it names neither the firm, nor the team, nor workstation paths. The
> parts specific to the other NORN repositories are described here because the delivery goes through RIFT; their
> execution details go in the repository concerned.

## Intent

Deliver the **complete NORN suite** to a remote team (sister firm, Revit 2026) for daily use: modelling, plan
changes, occasional template audits, and the plugins of the suite. A single exe (`NORN-Setup.exe`, NORN_Forge
repository, `05_Source/installer/`) installs everything on each machine.

Two expectations:

1. **RIFT is "top-notch"** before it ships: code reviewed, tools used by the team played at least once in Revit,
   whatever breaks fixed.
2. **Zero hassle at start-up**: on a machine where Claude is already installed, the user runs the exe, opens Revit,
   and their Claude knows how to connect to RIFT (and to the plugins that go through Claude) without explanation.

## Starting point

- The maintainer's machine has the RIFT add-in `1.0.3+e7d15dc` (commit `2850bea`, head of `main`): all tools (344 in the README) are
  delivered and served. What is missing is the **acceptance in Revit** of the M8 wave (`m8-everything/00-status.md`,
  slice 11).
- RIFT: the `design/identite-i` branch carries the visual identity of the interface, uncommitted. It ships with the
  delivery.
- The suite counts six Revit add-ins and one library:

  | Repository | Nature | In the exe today |
  |---|---|---|
  | NORN_Forge | add-in (bundle) + the installer itself | yes |
  | NORN_Press | add-in (bundle, qpdf) | yes |
  | RIFT | add-in + Python MCP server | yes |
  | NORN_Trace | add-in; relies on Claude (skill `norn-trace`) to read the photo | **no** |
  | NORN_Edda | add-in (legends) | **no** |
  | NORN_Texture | add-in + Claude skill `norn-texture` | **no** |
  | NORN_Core | source library, compiled into each plugin; no file to install | — |

- The installer sets `RIFT_SHARE_DIR` to a synchronised folder fixed at build time. This folder serves ADR-047: each
  machine pushes its logs there (Revit failures, script errors, refusals, timeouts) that `rift-mcp field-report`
  gathers. The server never creates this folder. The remote team does not have reliable access to the same
  synchronised folder.
- Claude is installed **before** the exe on each machine. Arial MT Pro licence covered. Unsigned exe: accepted.

## Goals, non-goals, anti-goals

**Goals**
- Code audit and acceptance in Revit of RIFT, focused on the team's usage.
- An exe that installs the six add-ins, the fonts, the RIFT server and what Claude needs (RIFT start-up file, Trace
  and Texture skills).
- A local field folder created by the installer, without depending on the synchronised folder.
- A workstation guide in English: prerequisites, installation, first start-up.

**Non-goals**
- Acceptance of the RIFT domains outside usage: MEP, structure, AutoCAD, worksharing, printing (delivered, noted "not
  played in Revit").
- Revit 2025 and 2027. Signing the exe.

**Anti-goals**
- A remote Claude that picks the Heimdall/Loki mode in place of the user, or that tests by modifying a real project.
- A delivery that asks to install .NET, uv, PowerShell 7, Python, or to type a command.
- A firm, client, country or workstation-path name in a public repository.
- An acceptance run played in the maintainer's Revit while they are working in it.

## Approaches considered (RIFT: audit and acceptance)

| | Approach | Cost | What it lets through |
|---|---|---|---|
| **A** | Targeted code audit + automatic checks + `selftest --tools` and targeted acceptance on a SANDBOX copy, then fixes | medium; some of the maintainer's Revit time | domains outside usage |
| B | Code audit only, acceptance through field feedback | low | bugs found by the team |
| C | Full acceptance of all tools | very high | nothing, but half of it is not used |

**Chosen: A**, picked by the maintainer on 2026-12-11.

## What will be done

Three batches, in this order (batch 3 depends on the other two).

### Batch 1 — RIFT top-notch

1. **Design branch**: check `design/identite-i` as is (`Release R26` build without warnings, `Rift.Tests`, private
   terms), commit, push, open the PR to `main`. Merge after steps 2–4.
2. **Automatic audit**: `Release R26` and `R25` builds without warnings, `Rift.Tests`, `pytest`, `ruff check` and
   `format --check`, `rift-mcp tools|schemas|permissions --check`, `gen_pamphlet.py --check`, `revit_api_years
   --check`, `check_private_terms.ps1`.
3. **Independent review** (read-only reviewers, one area each): core (named pipe and secret, write guard, modes,
   document policy, receipts); modelling; editing, annotation, views and sheets; families; interface of the design
   branch; server security (Heimdall script guard, paths, model data treated as data). Findings graded blocker / to
   fix / minor with evidence, in `01-audit.md`.
4. **Acceptance in Revit**, only when the maintainer frees their Revit and announces it in the chat, on a **SANDBOX
   copy** of a project they designate: `rift-mcp selftest --tools`, then the points of `acceptance/core.md`,
   `reliability.md`, `see.md`, `know.md`, `modelling.md`, `editing_annotation_views.md`, a family round trip,
   `audit_template` / `audit_template_write`, and the schedule and `save_document_as` points of
   `settings_schedules_worksharing_documents.md`. Results ticked in these files and in M8's `00-status.md`.
5. **Fixes**: each blocker or "to fix" finding → test that reproduces it, fix, `CHANGELOG.md` line. Minor ones listed
   and left to the maintainer.
6. **Start-up file for Claude**: `agents/connect.md` (English, generic, single source):
   1. check that the `rift` server is declared and connected; otherwise say what to do (restart Claude, run the exe
      again);
   2. `get_context`; on `TARGET_LOST`: ask to open Revit and to answer *Always Load*;
   3. ask for the Heimdall or Loki mode (one line each), `choose_mode` with the answer;
   4. point to `agents/first-session.md`;
   5. table of common refusals (`PAUSED`, `LEASE_HELD`, `REVIT_BUSY`, `AGENT_CONFLICT`, `MODE_REQUIRED`);
   6. answer in the user's language.

### Batch 2 — The other plugins ready to ship

For Trace, Edda and Texture (absent from the exe) and for Forge and Press (already in it):
- each repository builds its Revit 2026 add-in with its tests, from the head of its main branch, on the NORN Core
  base it embeds;
- each repository provides the installer with a package in the expected format (`<Name>.bundle.zip` or
  `<name>.addin.zip`, with `.meta.txt`), through a build script callable from `build-installer.ps1`;
- Trace and Texture also provide their Claude skill (`norn-trace`, `norn-texture`) in a generic installable form,
  without workstation path or firm name.

Checks for these plugins: build and tests only.

### Batch 3 — The NORN-Setup installer (NORN_Forge repository)

- **Six add-ins**: Forge, Press, RIFT (existing), plus Trace, Edda, Texture. Each one a line of the card, with its
  state. Only the installed Revit years (2026 at minimum).
- **Fonts**: unchanged (Space Mono, Arial MT Pro).
- **RIFT server**: unchanged (standalone Python, declared in Claude Code and Claude Desktop).
- **Field folder**: the installer creates the user's `Documents\NORN\RIFT-Terrain` and sets `RIFT_SHARE_DIR` to it,
  if the variable is absent or points to a non-existent folder. A valid value already set is kept. `/silent` accepts
  `/share-dir:"<path>"` to target another folder (a shared synchronised folder, later). The logs stay on the
  machine; the maintainer collects them when they need them (`field-report` on that folder).
- **For Claude**:
  - Claude Code: the skills `rift-connect` (content of `agents/connect.md`), `norn-trace` and `norn-texture` placed
    in the user's `~/.claude/skills/`, without overwriting a skill of the same name from another origin;
  - Claude Desktop: the same start-up text delivered as a file next to the exe (to paste into the instructions of a
    Claude Desktop "Project"), for lack of a skills folder the installer could fill for this client.
- Uninstall: removes the six add-ins and the skills placed by the exe; keeps fonts, data and field folder.
- Rebuild the exe once batches 1 and 2 are done.

### Workstation guide (English)

Delivered next to the exe, `NORN-Setup-Guide.md` (and as PDF):
- **Prerequisites**: Windows 10 or 11; Revit 2026; Claude Code or Claude Desktop installed and signed in. Nothing
  else (no .NET, no uv, no Python, no PowerShell 7).
- **Install**: close Revit, run the exe, *install*; no administrator rights (except fonts for the whole machine,
  optional). The antivirus may ask for an authorisation (unsigned exe).
- **First start-up**: open Revit, answer *Always Load* for each unsigned add-in, restart Claude, tell it "connect to
  RIFT".
- **Troubleshooting**: the most common cases and what to do.

## "Top-notch" criterion

- RIFT: no open blocker finding; `selftest --tools` green on the SANDBOX copy; each acceptance point of batch 1
  played (passed, fixed, or known limitation written down); automatic checks green.
- Each plugin: 2026 build and tests green, package accepted by the installer.
- The exe: installation and reinstallation without error on the maintainer's machine; ideally on a clean machine:
  exe → Revit → Claude → `get_context` ok without help.

## Maintainer's decisions (2026-12-11)
- Revit 2026; usage: modelling, plan changes, occasional audits.
- Approach A for RIFT.
- The `design/identite-i` branch ships with the delivery.
- Claude installed before the exe. Arial MT Pro covered. Unsigned exe: accepted.
- The exe embeds the **whole** suite: Forge, Press, RIFT, Trace, Edda, Texture (and NORN Core through them).
- Field folder: created locally in the user's Documents, not in a synchronised folder.
- Guide in English.

## Author's choices (to review)
- Merge of the design branch after the audit.
- `agents/connect.md` in English, single source; placed as a skill for Claude Code, as a file for Claude Desktop.
- Skills `norn-trace` and `norn-texture` installed by the exe (without them, Trace and Texture do not work on the
  Claude side).
- RIFT domains outside usage delivered without acceptance. Minor findings not fixed.
- Field folder in `Documents\NORN\RIFT-Terrain`, no more choice window.

## Question decided after the review
- Trace, Edda, Texture, Forge and Press: **build and tests only** (maintainer, 2026-12-11), no review nor acceptance
  in Revit in this workstream.

## Left to the builder
- Exact split of the reviews.
- Shape of the new lines of the installer card (`Ui.cs`).
- Package format per plugin, within the existing convention of `Program.cs`.
