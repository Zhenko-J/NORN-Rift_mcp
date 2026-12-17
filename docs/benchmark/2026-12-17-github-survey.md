# Revit MCP servers on GitHub: survey and gaps (2026-12-17)

Read-only survey of the public Revit MCP repositories, compared with RIFT. Draft for the maintainer: it names third-party repositories, so review it before committing it to this public repository.

**Method.** GitHub search (8 queries, about 120 repositories listed) then 31 repositories picked by stars and activity; metadata and README of all 31 collected with `gh api`; code read for about 28 of them (several belong to one family of repositories) (entry point, tool registration, transaction and safety code, tests, CI), in shallow clones that were never built or run. Tool counts were counted in the code or in a generated manifest, not copied from the README, and several READMEs disagree with their own code (see [Anti-patterns](#readme-anti-patterns)). Test counts are regex counts of test attributes (orders of magnitude only). Not read: the paid tier of one product, and about 80 repositories with 0 to 5 stars that were only listed.

**Verdict: draw ideas from the field, adopt nothing.** No server covers RIFT's combination (server-side working modes, dry run on every write, signed pipe, family authoring, AutoCAD). RIFT's gaps are in distribution, context weight, Revit-year coverage and README, not in safety.

## 1. The field

| Repository | Stars | Licence | Last commit | Revit years | Tools (verified) | Transport to Revit | Free code | Write guard rails |
|---|---|---|---|---|---|---|---|---|
| bimwright/rvt-mcp | 210 | Apache-2.0 | 2026-12-17 | 2022-2027 | 263 (66 by default, 24 toolsets) | pipe / loopback TCP + session token | Roslyn C# | `--read-only`, batch in one undo, PID/document pinning |
| Sam-AEC/aec-model-bridge | 144 | GPL-3.0 + commercial | 2026-12-14 | 2024-2027 | 112 Revit (343 with other hosts) | HTTP loopback + token, or pipe | IronPython behind approval | `look_only` / `ask_first` / `auto`, human approval, proof file, `plan_revert`, hash-chained audit |
| HorizunGroup/horizun-revit-mcp | 120 | Apache-2.0 | 2026-12-15 | 2023-2027 | 110 (a Pro tier of 152 is not in the repository) | pipe + token | IronPython, off by default, owner toggle | dry run + confirmation token, read-back after commit, identity guard |
| shuotao/REVIT_MCP_study | 116 | none (README says MIT) | 2026-12-16 | 2022-2027 | 273 | WebSocket, single instance | none | `dryRun` in 23 tools, annotations; no read-only mode |
| LuDattilo/revit-mcp-server | 101 | MIT | 2026-04-09 | 2023-2027 | 138 | TCP 8080 | Roslyn C# | `dryRun` in 10 tools, native confirmation dialog |
| bimproxy/bimproxy-mcp | 98 | Apache-2.0 | 2026-12-12 | 2024-2027 built, only 2027 tested | 154 (27 visible) | pipe, ACL + 256-bit token | Roslyn C#, off by default | risk levels, thresholds, Keep / Undo all, hash-chained journal |
| Nikola1Davydov/AnalyzeTool | 76 | Apache-2.0 | 2026-12-14 | 2025-2027 | 61 | HTTP in Revit + token | Roslyn, off by default | opt-in exposure, `document_changed` guard, rolled-back model tests |
| oakplank/RevitMCP | 74 | MIT | 2026-12-16 | 2027 validated | 17-22 (9 compact) | pipe ACL | Roslyn only with `--allow-code` | `--read-only` / `--no-code` / `--allow-code`, preview token, review dialog with countdown |
| Demolinator/revit-mcp-server | 57 | MIT | 2026-11-16 | 2024-2027 | 48 | pyRevit routes, HTTP | IronPython 2.7 | none |
| sharafutdinovdi/revit-model-mcp | 41 | MIT | 2026-12-14 | 2022-2027 | 94 (11 toolsets) | pipe, HTTP or files | Roslyn, isolated | read-only lock, `confirm_token` bound to the dry run, named undo, resumable jobs |
| mcp-servers-for-revit family (original, plugin, command set, fork, pyRevit server) | 218-506 each | MIT | archived 2026-02 (fork 2026-04; pyRevit server 2026-10) | 2020-2026 | 18-26 (pyRevit: 20) | TCP 8080 on all interfaces, no authentication (pyRevit: pairing + review dialog) | Roslyn / IronPython | none (pyRevit: review dialog) |
| Smaller, one line each | | | | | | | | Delures (28 tools, Revit 2019-2027, dry-run script, dialog manager); KenLP (100 tools, read-back, approval token, JSONL audit); rui-branco (88, dry run by default); BhaveshY (37 default, 253 operations); Sutra (175 counted, "code mode"); Nonica (closed binaries, about 50 tools); a docs-search server (4 tools); two Autodesk cloud samples (5 and 3 tools) |
| **RIFT** | 0 | Apache-2.0 | 2026-12-15 | 2025-2027 build, only 2026 exercised | 344 | pipe, ACL + HMAC per frame + lease | IronPython 3.4, C# | Heimdall / Loki, dry run default, one undo entry, receipts, snapshots, document policy |

Also seen, not an MCP server: an in-process chat agent that calls an LLM API directly (90 stars, one tool, 2022-2026).

## 2. Where RIFT leads

| Capability | Evidence in the field |
|---|---|
| Guard rails enforced server-side, whichever client connects | Most others rely on client prompts, hooks or a dialog; only a few have a server-held mode |
| Dry run as the default on every write | Others have it on a subset of tools (10 of 138, 23 of 273, ...) or optional |
| Signed local channel (HMAC per frame, lease) | Others use an ACL and a bearer token at best; at least three accept unauthenticated local connections (one on all network interfaces) |
| Family authoring from a template (`create_family`, `edit_family`) | Not seen anywhere else |
| AutoCAD in the same server | Only Sutra (AutoCAD, Civil 3D, Navisworks, Project) and a couple of small repositories reach other hosts |
| Published benchmark with security scenarios | None of the others publishes one; several publish token measurements |
| Agent-facing install and first-session guides (`agents/`) | Others ship an `llms.txt` or `AGENTS.md`; none has a guided connect flow |

## 3. Where RIFT is behind

Each row names a repository and file to read before copying the idea. "Confirmed" means read in code; "estimate" means computed from RIFT's own generated catalogue.

| # | Gap | RIFT today | What the field does | Where to look | Cost |
|---|---|---|---|---|---|
| 1 | **Context weight** | `tools/list` is 344 tools, 566 KB of compact JSON, about 140-160k tokens (estimate, 3.5-4 characters per token; `inputSchema` is 80 % of it). Smaller surfaces are opt-in (`--toolsets-on-demand`) | Small default surface: 66 of 263, 27 of 154, 14 of 28, 4 tools in "code mode"; published budgets: about 83k tokens for a 343-tool catalogue, 14k for the 54-tool core | `docs/mcp-token-budget.md` (Sam-AEC), `docs/TOKEN-MODES.md` (Sutra), `docs/bench.md` (bimproxy), `ToolsetFilter.cs` (rvt-mcp) | Medium |
| 2 | **Install** | Clone, .NET SDK, `setup.ps1` builds the add-in. v1.0.0 has no release asset (confirmed with `gh api`) | Release assets per Revit year with checksums, an installer, MCPB, NuGet or `uvx`; one release workflow with a matrix | `.github/workflows/release.yml` (monorepo fork, matrix per Revit year); `scripts/build-release.ps1` (KenLP); Inno Setup scripts (Delures, Horizun) | Medium |
| 3 | **Revit years** | 2025-2027 only; 2024 and earlier refused (.NET Framework 4.8); only 2026 exercised | 2022-2027 is common, 2019-2027 exists | Per-year projects of rvt-mcp (`ARCHITECTURE.md`) and Delures (`R2019` to `R2027`) | High, decision first |
| 4 | **Proof of use** | 148 of 344 tools (M8) never played in Revit | A "tested in Revit" matrix, an end-to-end suite on a real Revit, a self-hosted runner gating releases | Release gate on a Revit runner (`ci.yml`, Horizun); end-to-end scenarios (`e2e/scenarios`, revit-mcp-next) | Medium |
| 5 | **Multi-read in one call** | `batch` chains writes (50); reads are one tool call each | `read_chain`, `read_many`, `start_read_workflow`: several reads, one round trip | `ReadChainRunner.cs` (bimproxy) | Low |
| 6 | **Code mode** | Scripts are IronPython run by `run_query` / `run_modify` | A server-side script that composes typed tools, with quotas, read-only by default; its own measurement is 96.5-97 % fewer tokens against the full mode (the 98.1 % figure appears only in the repository description) | `CodeModeTool.cs`, `docs/TOKEN-MODES.md` (Sutra) | High |
| 7 | **Safety add-ons** | Receipts, history, `CONFIRM_IN_CHAT` token | Read-back after commit; confirm token bound to the dry-run intent and expiring; rejection of unknown argument keys; hash-chained audit log | `Reconcile.cs` (Horizun), `ReadBack.cs` (KenLP), `ToolArgumentGuard.cs` (rvt-mcp), `docs/actions.md` (Model MCP) | Low to medium; check what RIFT already does first |
| 8 | **Docs contract in CI** | Tool table, schemas, permissions and pamphlet are generated and checked; counts in the README are written by hand (CONTRIBUTING step) | A script that fails CI when a README count drifts | `scripts/check-readme-contract.ps1` (rvt-mcp) | Low |
| 9 | **Demo and no-Revit trial** | No image, no GIF | Animated demo near the top; a mock model to try the server without Revit | `scripts/make_chat_demo.mjs`, `server/mock.mjs` (constructelligence) | Low |

## 4. How a professional README is built

Measured on the 31 READMEs collected (size, headings, badges, images counted by script); section order read by hand on the 12 that were read in detail.

| Pattern | Observed in the stronger READMEs | RIFT `origin/main` | RIFT `field-delivery` |
|---|---|---|---|
| Size | 8-27 KB (rvt-mcp 14, bimproxy 8.5, AnalyzeTool 15, Model MCP 27) | 14 KB | **108 KB, 927 lines** |
| Header | Logo (optional), H1, one-line slogan, 4-9 badges (CI, release, licence, Revit years), language switch | H1, bold slogan, no badge | same |
| Demo | Animated GIF / WebP near the top (rvt-mcp, AnalyzeTool, Model MCP, Sam) | none | none |
| Quick start position | 1st or 2nd section in 8 of the 12 read in detail (the others: 3rd or 4th) | 5th | 6th |
| Safety | One short section or table; detail in `docs/` | short | 50 lines in the README |
| Tool list | Counts by category, generated; full table in `docs/` | in `docs/TOOLS.md` | 450 lines in the README |
| Honest status | One line plus a badge ("pre-release") | long paragraph | very long paragraph |
| Navigation | Table of documents at the bottom | present | 18-item contents list |

### README anti-patterns

| Anti-pattern | Example (verified) |
|---|---|
| Tool counts that disagree | 173 vs 288 (README vs code); 138 vs 124 in one README; 148 vs 175 vs 206 for one server; a changelog saying 167 against 273 |
| Stale tables | A pack catalogue README listing 2 packs when 3 exist; a roadmap at 94 tools when the code has 100 |
| Licence promised, file absent | README says MIT, no `LICENSE` file |
| Capabilities hidden from the README | Licensing and telemetry modules in the code of one server, README silent and MIT |
| Selling in the README | Course prices, promo codes, tracking parameters on links |
| Wall of text | 84 KB, 26 sections, install in section 6; 49 KB, install in section 10 |
| Deprecation banner before the title | Three archived repositories |

### Recommended skeleton for RIFT (target 10-15 KB)

1. **Title block**: logo, `RIFT`, one-sentence slogan, badges (CI, release, Apache-2.0, Revit 2025 / 2026 / 2027, pre-alpha).
2. **Demo**: one GIF, 10 seconds: ask, dry run, receipt, keep, Ctrl+Z.
3. **Why RIFT**: four bullets, the first being "guard rails live in Revit, not in your client".
4. **Quick start**: three steps, one command, first prompt. Requirements in a 5-row table right there.
5. **What it does**: a table of toolsets with generated tool counts (replaces Highlights and Tools).
6. **How it works**: the existing diagram, nothing else.
7. **Safety at a glance**: Heimdall / Loki side by side in a 6-row table; link to `docs/SAFETY.md`.
8. **Compatibility**: Revit years with tested / built-only status, AutoCAD, clients.
9. **Comparison**: five rows, link to `docs/COMPARISON.md`.
10. **Documentation**: table of guides. Then Contributing, Security, Licence, Origins.

Moves from today's `origin/main`: Quick start from 5th to 4th and Requirements folded into it; Status becomes a badge plus two lines; Highlights becomes "What it does" with counts generated; Roadmap moves to `docs/`; add the badges and the demo. The 108 KB README on `field-delivery` should not be reconciled by hand: `origin/main` already holds the shortened version.

## 5. Backlog proposed (not started)

| Priority | Item | Why first | Done when |
|---|---|---|---|
| P1 | Release assets per Revit year (zip + `SHA256SUMS`) from a CI matrix, then an installer or MCPB | Adoption gate; the add-in already builds into `addin/dist/<year>/` | A user installs without the .NET SDK |
| P2 | Measure and cut the default `tools/list` | Largest measured cost, 140-160k tokens (estimate) | A published budget and a default surface under 20k tokens |
| P3 | README rebuilt on the skeleton above, with a README-count contract script | Cheap, visible | README under 15 KB, CI fails on count drift |
| P4 | Decide the Revit-year policy (2022-2024 or stay 2025+) | Sets the addressable audience | An ADR |
| P5 | Per-tool "played in Revit" status in the generated tool table; play M8 | Trust: 148 tools unplayed | Column generated, recette list shrinks |
| P6 | `read_many`, then safety add-ons (read-back, intent-bound confirm token) after checking what RIFT already has | Round trips and assurance | Tools shipped with tests |

## 6. Unverified, and repositories behind the references

Unverified: the exact number of tokens (no tokenizer run, estimate only); whether RIFT already rejects unknown argument keys and keeps a tamper-evident audit log; the signing state of competitors' installers (most are unsigned, one README and its CI disagree); the Pro tier of one product; per-repository test counts beyond the order of magnitude; star counts and dates are as of 2026-12-17.

Repositories referred to by role above: rvt-mcp = `bimwright/rvt-mcp`; token budgets = `Sam-AEC/aec-model-bridge`, `mpomav/sutra-revit-mcp`, `bimproxy/bimproxy-mcp`; the monorepo fork with the release matrix = `mcp-servers-for-revit/mcp-servers-for-revit`; the single-file-broker server = `BhaveshY/revit-mcp-next`; the release gate on a Revit runner = `HorizunGroup/horizun-revit-mcp`; wide Revit coverage = `Delures/revit-mcp`, `sharafutdinovdi/revit-model-mcp`; mock model and generated demo = `constructelligence-lab/revit-mcp`; read-back and approval token = `KenLP/RevitMCPServer`.
