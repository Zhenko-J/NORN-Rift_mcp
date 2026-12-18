# RIFT

**An MCP server that lets an AI assistant read, model, document and check the open Revit (and AutoCAD) model, behind guard rails that live in Revit itself.**

[![CI](https://github.com/Zhenko-J/NORN-Rift_mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Zhenko-J/NORN-Rift_mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Zhenko-J/NORN-Rift_mcp)](https://github.com/Zhenko-J/NORN-Rift_mcp/releases)
[![Licence](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)
![Revit](https://img.shields.io/badge/Revit-2025%20%7C%202026%20%7C%202027-informational)
[![Tools](https://img.shields.io/badge/tools-345-informational)](docs/TOOLS.md)

RIFT connects any stdio MCP client (Claude Code, Claude Desktop, Cursor…) to a running Revit session through a local, signed channel. It is standalone: no pyRevit, no hosted service, no account, no outgoing network call.

- **<!--count:tools-->345<!--/count--> typed tools** for modelling, editing, annotation, views and sheets, schedules, worksharing, MEP, structure, families, exports and checks, plus free IronPython and C# scripts.
- **Safe by design.** Reads run in a transaction that is always rolled back; writes are dry runs first, return a receipt and make one undo entry.
- **Builds families** from any family template, **sees** a view as an image, **reads the API** of the running Revit, **snapshots and reverts** the model.
- **AutoCAD too**, under the same rules.

## Quick start

On Windows 11 with Revit 2026, PowerShell 7, the .NET SDK 8 and [uv](https://docs.astral.sh/uv/), close Revit and run from a clone of this repository:

```powershell
pwsh -File setup.ps1
```

It builds and installs the add-in (checksums verified), sets up the server and registers it in Claude Code. Without the .NET SDK, `setup.ps1 -FromRelease` installs the files of a [release](https://github.com/Zhenko-J/NORN-Rift_mcp/releases). Then start Revit, answer **Always Load** once (the add-in is not code-signed yet) and ask your assistant: *"Use rift: get_context"*.

Full steps, other MCP clients, update and uninstall: [INSTALL.md](INSTALL.md). Asking an AI agent to do it: [agents/install.md](agents/install.md).

## Working modes

A session starts in **Loki**: minimum guards, changes kept at once. Say "Heimdall" in the chat, or click the mode button of the RIFT panel, for a dry run before every change and your agreement before deleting, closing or syncing. `rift-mcp default-mode heimdall` makes it the default. The **server on** button pauses RIFT at once.

RIFT is not a sandbox: scripts run inside Revit with your Windows rights. Use Loki only on a model you can restore. Refusals carry a code (`PAUSED`, `LEASE_HELD`, `REVIT_BUSY`, `AGENT_CONFLICT`, `MODE_REQUIRED`): see [Troubleshooting](docs/TROUBLESHOOTING.md). The full model and its limits: [docs/SAFETY.md](docs/SAFETY.md).

## Status

**Early release (1.1.0).** Played inside Revit 2026.3 on throw-away projects: the whole tool surface answers (`selftest --tools`) and the changed scripts were run one by one. Not yet played: AutoCAD writes, Revit 2025 and 2027 (they build in CI). Windows 11 and Claude Code only. Read the [known limitations](docs/SAFETY.md#security-status-and-known-limitations) before connecting RIFT to a model you care about. What is done and what is next: [ROADMAP](docs/ROADMAP.md), [CHANGELOG](CHANGELOG.md).

## Documentation

| | |
|---|---|
| [docs/TOOLS.md](docs/TOOLS.md) | Every tool, generated (risk, origin) |
| [docs/REFERENCE.md](docs/REFERENCE.md) | Architecture, requirements, Revit years, configuration, CLI |
| [docs/SAFETY.md](docs/SAFETY.md) · [SECURITY.md](SECURITY.md) | Safety model, threat model, reporting a vulnerability |
| [docs/CONTEXT-COST.md](docs/CONTEXT-COST.md) | What the tool list costs a client, and how to start with fewer tools |
| [docs/OVERVIEW.md](docs/OVERVIEW.md) · [docs/COMPARISON.md](docs/COMPARISON.md) | Long overview; benchmark against other Revit MCP servers |
| [docs/DECISIONS.md](docs/DECISIONS.md) · [docs/PROTOCOL.md](docs/PROTOCOL.md) | Architecture decisions; wire protocol |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Rules, build and test, repository layout |

## Licence and credits

Apache-2.0: [LICENSE](LICENSE), [NOTICE](NOTICE), [THIRD_PARTY.md](THIRD_PARTY.md). The tool surface draws on [bimwright/rvt-mcp](https://github.com/bimwright/rvt-mcp) (Apache-2.0) and [mcp-server-for-revit-python](https://github.com/mcp-servers-for-revit/mcp-server-for-revit-python) (MIT); pyRevit (GPL-3.0) served as a behavioural specification only, clean-room (ADR-011).

RIFT is an independent open-source project, not affiliated with, sponsored by or endorsed by Autodesk, Inc. or Anthropic. Autodesk and Revit are trademarks of Autodesk, Inc.
