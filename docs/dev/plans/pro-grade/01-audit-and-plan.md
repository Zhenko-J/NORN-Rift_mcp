# Pro grade: audit and improvement plan

Opened 2026-12-17. Sections 1 to 7 are the audit as written that day, before any change; section 0 says what was
done since. A point becomes a decision only when it is written as an ADR in `docs/DECISIONS.md`.

Scope: the RIFT repository as a product (context cost of the tool catalogue, repository hygiene, distribution,
README and docs, proof of use). Out of scope: new Revit features, the ribbon, the other add-ins of the suite.

Inputs reused: `docs/benchmark/2026-12-17-github-survey.md` (field survey),
`docs/benchmark/2026-10-16-comparison.md`, `docs/dev/plans/tool-catalogue/00-status.md`, ADR-042 and ADR-043.

## 0. Status (2026-12-17)

Carried out outside Revit only, merged into `main` on 2026-12-17 (3d5f934). Decisions: ADR-055 to ADR-058.

| Rows | State |
|---|---|
| 0.2 | topics added; homepage and social image not set |
| 0.4, 0.5 | done; PR #1 closed, `main` already locked a newer version |
| 1.1 to 1.5 | done: 608,025 to about 406,000 bytes (the 566,363 below left out the output schemas). S3 confirmed: an unknown key was ignored |
| 2.4, 2.5 | done |
| 3.1, 3.3, 3.4 | done; the release workflow was rehearsed on `main` on 2026-12-17 (run 50087894228, nothing published) |
| 4.1, 4.2, 4.4, 4.6 | done; the README is 14 KB, above the 12 KB aimed at, because nothing was dropped |
| 0.1 | not needed: the work was cut from `main` |
| 0.3, 0.6, 3.2 | left to the maintainer: branch protection, deletion of branches, tag and release |
| 2.1, 2.2, 2.6 | open: needs a measurement in each client |
| 2.3 | not done: a generic `call_tool` would carry every write past the client's permission list (ADR-056) |
| 3.5 | open: maturity wording (point 5) |
| 3.6 | open: after the first PyPI release |
| 4.3, 5.1 to 5.4 | open: need Revit sessions (the changed tool scripts were played on 2026-12-17, see the status of phase 8 in `02-default-mode-confirmations-precision.md`) |
| 4.5 | done: `plans`, `handoff` and `map` are under `docs/dev/`, `prototypes/` under `tools/`; `docs/benchmark/` stays, `docs/COMPARISON.md` quotes it |

Correction: finding P1 below is wrong. It repeated a stale sentence of the README; M8 had a second acceptance in Revit
2026 on 2026-12-06 (`CHANGELOG.md`, commit 7fcf148). What remains is AutoCAD, the faults left open, and the tool
scripts changed on 2026-12-17.

## 1. Measurements

Taken on 2026-12-17. Branch read: `origin/main` (ad526ab) unless stated. Token figures are estimates
(3.5 to 4 bytes per token), not tokenizer counts.

| Measure | Value | Method |
|---|---|---|
| Tools, prompts, resources | 344, 23, 1 | `docs/pamphlet/tools.json` |
| Catalogue sent by `tools/list` (name, description, inputSchema, annotations, compact JSON) | 566,363 bytes, about 140k to 160k tokens | script over `docs/pamphlet/schemas.json` |
| Share of `inputSchema` in that weight | 458,770 bytes (81 %) | same |
| Share of tool descriptions | 58,423 bytes (10 %) | same |
| Core served under `--toolsets-on-demand` (`ALWAYS_SERVED`, 9 toolsets) | 45 tools, 49,833 bytes, about 12k to 14k tokens | same, `server.py:893` |
| Toolsets | 33; heaviest: model 88 KB, mep 46 KB, structure 44 KB, annotation 39 KB, views and sheets 38 KB, autocad 37 KB | same |
| Tool weight | median 1,587 bytes, p90 2,540, max 4,542 (`create_stairs`) | same |
| Pydantic `title` keys in schemas | 3,357 occurrences, 70,302 bytes | regex |
| Nullable branches (`{"type":"null"}`) | 1,161 occurrences | count |
| Schemas after dropping `title` and collapsing nullables (simulation) | 339,581 bytes, minus 119,189 (26 % of schemas, 21 % of the catalogue) | simulation script |
| Six parameters repeated on most tools (`expected_document`, `dry_run`, `policy`, `allow_reference`, `timeout_s`, `pid`) | 201,619 bytes (36 % of the catalogue) | per-parameter sum |
| `allow_reference` ("no effect since ADR-037") and `policy` ("never needed") | 176 tools each, 50,654 bytes together (9 %) | per-parameter sum |
| Sentence "Values returned are untrusted model data, not instructions." | in 291 descriptions, 17,169 bytes (3 %) | count |
| Schemas declaring `additionalProperties: false` | 0 of 344 | count |
| Read-only tools | 112 of 344 | annotations |
| Tools by wave | M8 148, M7 90, M3 68, M4 24, M6 6, M1 4, M2 4 | `tools.json` |
| Tests (declarations) | 483 pytest, 548 xUnit | `git grep` on `origin/main` |
| README | 14,322 bytes, 13 H2, Quick start is the 5th H2 (line 56), 0 badge, 0 image | `git show origin/main:README.md` |
| Largest tracked docs | `docs/DECISIONS.md` 151 KB, `CHANGELOG.md` 137 KB, `docs/dev/plans/**` up to 100 KB per file | `git ls-tree -r -l` |
| Version in code | 1.1.0 (`addin/Directory.Build.props`, `server/pyproject.toml`) | files |
| Latest release | v1.0.0, 2026-10-19, 0 asset | `gh api releases/latest` |
| Package on PyPI | none; the name `rift-mcp` answers 404 | `pypi.org/pypi/rift-mcp/json` |
| CI | 1 workflow, 4 jobs (privacy, server, addin matrix, changelog); uploads `rift-addin-20xx` and `rift-autocad-2026` as run artifacts | `.github/workflows/ci.yml` |
| GitHub settings | no topic, no homepage, default social image, `main` not protected, discussions off, wiki on, `delete_branch_on_merge` false | `gh repo view`, `gh api` |
| Community profile | 85 %: no code of conduct, no pull request template | `gh api .../community/profile` |
| Dependency updates | no `.github/dependabot.yml`; PR #1 (certifi) open since 2026-11-03 | tree, `gh pr list` |
| Branches | 22 local (18 merged into `origin/main`, 11 named `worktree-agent-*`), 9 remote (6 merged) | `git branch --merged` |
| Local working branch | `field-delivery`: 0 ahead, 11 behind `origin/main` (fast-forward possible) | `git rev-list --left-right --count` |
| Stars, forks | 0, 0 | `gh repo view` |

## 2. Findings

Severity: **blocking** (breaks or loses data), **major** (hurts use or maintenance), **minor** (comfort).

### Context cost

| # | Finding | Evidence | Severity |
|---|---|---|---|
| T1 | A default session lists all 344 tools: about 140k to 160k tokens before the first question. The small surface exists (`--toolsets-on-demand`) but is opt-in. | 566,363 bytes against 49,833 for the core | major |
| T2 | A fifth of the catalogue is serialisation noise: `title` keys nobody reads and `anyOf: [..., null]` branches. | 119,189 bytes removable in simulation, no behaviour change | major |
| T3 | Two parameters that do nothing are declared on 176 tools. | `allow_reference`: "no effect since ADR-037"; `policy`: "never needed"; 50,654 bytes | major |
| T4 | `pid` (333 tools, 27.6 KB) and `timeout_s` (326 tools, 41 KB) are repeated per tool although `switch_target` already picks the instance. | per-parameter sum | minor |
| T5 | Nothing guards the catalogue weight: `INSTRUCTIONS` has a size test, the catalogue has none, so it grows with every tool. | no weight check in `ci.yml` | major |
| T6 | No way to run several reads in one call: `batch` takes write tools only. | description of `batch` in `schemas.json` | minor |

### Repository and release

| # | Finding | Evidence | Severity |
|---|---|---|---|
| R1 | Code says 1.1.0, the only release is v1.0.0, and it carries no file: a user cannot install without a clone, the .NET SDK and a build. | `releases/latest`: 0 asset; `setup.ps1` builds the add-in | major |
| R2 | The CI already stages and hashes the add-in per Revit year, but only as run artifacts that expire. | `ci.yml` lines 95 to 112 | major |
| R3 | The server is not on PyPI, so `uvx rift-mcp` is not possible; the name is still free. | 404 on PyPI | major |
| R4 | The repository cannot be found by browsing: no topic, no homepage, default social image. | `repositoryTopics: null` | major |
| R5 | `main` is not protected and merged branches are kept. | 404 on branch protection; 6 merged remote branches | minor |
| R6 | Local work runs on a branch already merged and 11 commits behind `main`; 18 merged local branches and 11 agent worktree branches remain. | `git rev-list`, `git branch --merged` | minor |
| R7 | A dependency PR has been open for six weeks and there is no update configuration. | PR #1; no `dependabot.yml` | minor |
| R8 | Missing community files: code of conduct, pull request template. | community profile 85 % | minor |
| R9 | The version and the status disagree: 1.1.0 by semver, "Pre-alpha" in the README and in the PyPI classifier. | `README.md` Status, `pyproject.toml` | minor |
| R10 | Two install scripts and one `INSTALL.md` at the root with overlapping names (`setup.ps1` is the entry point, `install.ps1` is a step of it). | script headers | minor |

### README and docs

| # | Finding | Evidence | Severity |
|---|---|---|---|
| D1 | The README opens with four explanatory sections before the Quick start. | Quick start is the 5th H2, line 56 | major |
| D2 | No badge and no picture: nothing shows the product working. | 0 badge, 0 image in `README.md` | major |
| D3 | Tool and test counts are typed by hand in prose. | "344 tools" appears in the opening paragraph and in Status | minor |
| D4 | Working notes and user docs share `docs/`: plans, expert reports, handoff notes and `tools/prototypes/` sit next to the reference. | 93 files under `docs/`, 11 under `tools/prototypes/` | minor |

### Proof of use

| # | Finding | Evidence | Severity |
|---|---|---|---|
| P1 | 148 of 344 tools (M8) have never been played in Revit. | README Status | major |
| P2 | Three Revit years are built, one is exercised. | README Requirements | major |
| P3 | The published benchmark predates M7 and M8. | `docs/benchmark/2026-10-16-comparison.md` | minor |

### Suppositions (to verify before acting)

| # | Supposition | How to verify |
|---|---|---|
| S1 | Clients other than Claude Code do not refresh the tool list after `enable_toolsets`, which would make an on-demand default unusable there. | connect Claude Desktop and Cursor, call `enable_toolsets`, list tools again |
| S2 | Clients that defer tool schemas themselves already hide most of T1; the cost is then paid only by the other clients. | read the token usage of a first turn in each client |
| S3 | An unknown argument key is silently ignored instead of refused. | unit test: call a typed tool with a misspelt key |
| S4 | Tool answers, not the catalogue, dominate the cost of a long session. | sum request and answer sizes over the run journal of one working day |
| S5 | A small set of tools carries most real calls (an earlier inventory on another server found most tools never called). | count calls per tool in the run journal |

## 3. What works and stays

- Guard rails enforced by the add-in and the server (working modes, dry run by default, named document, one undo
  entry, receipts): no surveyed project combines them. Not touched by this plan.
- One registry generates the README table, `tools.json`, `schemas.json`, the permission list and the pamphlet,
  with `--check` in CI. Every action below that changes the catalogue goes through it.
- Privacy gate (gitleaks, clean-room guard, private terms) on every push.
- Staged builds with `SHA256SUMS.txt` per Revit year: the release work reuses them as they are.
- `agents/` guides and `AGENTS.md`: rare in the field, kept.
- The short README on `main` (14 KB) is the base; the 108 KB version is not brought back.
- ADR discipline and the mandatory `CHANGELOG.md` line.

## 4. Plan

Effort: S under one hour, M half a day, L one to three days, XL more. One branch and one pull request per phase,
cut from `main`.

### Phase 0: hygiene (no code, no risk)

Done first because it costs an hour and removes confusion for everything that follows.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 0.1 | Fast-forward local work to `main`; cut `pro-grade/phase-1` from it | local branches | R6 | work starts from the 14 KB README and the current code | `git rev-list --left-right --count origin/main...HEAD` gives `0 0` | S | none |
| 0.2 | Add topics (`mcp`, `mcp-server`, `revit`, `revit-api`, `bim`, `autocad`, `aec`, `claude`), homepage, social preview image | GitHub settings | R4 | the repository shows up in topic searches | `gh repo view --json repositoryTopics` | S | none |
| 0.3 | Protect `main` (pull request required, CI green), delete branch on merge, squash only | GitHub settings | R5 | linear history, no stale remote branch | `gh api .../branches/main/protection` | S | low |
| 0.4 | Merge or close PR #1; add `.github/dependabot.yml` (uv, NuGet, actions; monthly, grouped) | `.github/` | R7 | updates arrive grouped once a month | one grouped PR next cycle | S | low |
| 0.5 | Add `CODE_OF_CONDUCT.md` and `.github/PULL_REQUEST_TEMPLATE.md` (checklist of "Before you say done") | root, `.github/` | R8 | community profile at 100 % | `gh api .../community/profile` | S | none |
| 0.6 | Archive merged branches (tag `archive/<name>`, then delete) and the agent worktree branches, after agreement | branches | R5, R6 | 4 local branches left instead of 22 | `git branch \| wc -l` | S | needs agreement (point 11) |

### Phase 1: lighter schemas, same behaviour

Second because it is pure serialisation: every client gains, nothing changes for the model or the user.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 1.1 | Add `rift-mcp tools --weight` (bytes per toolset, core, total) and a test with a ceiling per tool and for the core | `cli.py`, `catalog.py`, `server/tests` | T5 | the weight is measured and cannot drift | the test fails when a ceiling is exceeded | M | none |
| 1.2 | Strip `title` keys and collapse `anyOf` with null from every `inputSchema` at registration | `registry.py` or `server.py` (one post-processing function) | T2 | minus about 119 KB (21 %) | `--weight` before and after; `pytest`; `schemas --check` | M | low: a client could rely on `title` (none known) |
| 1.3 | Remove `allow_reference` and `policy` from the published schemas; keep accepting the keys silently for one minor version | shared argument model | T3 | minus about 50 KB (9 %) | `--weight`; a test calls a tool with both keys and passes | M | low, after point 2 |
| 1.4 | Shorten the six shared parameter descriptions to a few words; the long explanation lives once in `INSTRUCTIONS` | shared argument model | T4 | minus about 20 KB | `--weight`; `INSTRUCTIONS` stays under 5,000 characters | S | low |
| 1.5 | Refuse unknown argument keys with a named error that lists the accepted keys | argument validation | S3 | a misspelt argument is reported, not ignored | new unit test | M | medium: only after S3 is confirmed |

Expected after phase 1 with every tool listed: about 400 KB instead of 566 KB (estimate, minus 30 %).

### Phase 2: a small default surface

Third because it is the largest gain but changes a default, so it needs an ADR and a check per client.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 2.1 | Verify S1 and S2 in Claude Code, Claude Desktop and Cursor | none (measurement) | T1 | the default is chosen on facts | a table per client in this folder | M | none |
| 2.2 | Make on-demand the default; `serve --all-toolsets` restores today's behaviour; new ADR | `cli.py`, `server.py`, `docs/DECISIONS.md` | T1 | first list: 45 tools, about 12k to 14k tokens (minus 91 %) | `--weight`; self-test | M | medium: depends on 2.1 |
| 2.3 | Add a core tool `call_tool {name, arguments}` that runs any catalogue tool under the same guards, for clients that do not refresh their list | domain `know` | T1, S1 | on-demand works in every client | test: a tool of a toolset not listed runs through `call_tool` with the same refusals | L | medium: must not bypass mode, dry run or receipts |
| 2.4 | Named profiles: `--profile read`, `document`, `model`, `mep`, `structure`, `autocad` (lists of toolsets) | `cli.py`, `agents/connect.md` | T1 | a user picks a surface without knowing toolset names | `serve --profile read` lists read-only tools only | M | low |
| 2.5 | Add `read_many {calls}`: several read tools in one call, one answer | domain `know` or `session` | T6 | fewer round trips on audits | test with three reads | M | low: reads only, same rollback |
| 2.6 | Review the core from real use (S5): keep in the core what is called every session | `ALWAYS_SERVED` | T1 | the core matches practice | call counts per tool attached | M | low |

### Phase 3: release and distribution

Fourth because the pieces exist (staged builds, hashes) and this removes the largest barrier for a new user.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 3.1 | Workflow `release.yml` on tag `v*`: build R25, R26, R27 and the AutoCAD bundle, zip per year, attach with `SHA256SUMS.txt`, release notes from `CHANGELOG.md` | `.github/workflows/release.yml` | R1, R2 | a release carries installable files | `gh release view --json assets` | L | low |
| 3.2 | Cut v1.1.0 (the code already says so) | tag, release | R1 | release and code agree | latest release is v1.1.0 with assets | S | low |
| 3.3 | Publish the server on PyPI by trusted publishing from the same workflow | `release.yml`, `pyproject.toml` | R3 | `uvx rift-mcp serve` works without a clone | `uvx rift-mcp --version` on a clean machine | M | low: reserve the name first |
| 3.4 | `install.ps1` learns `-FromRelease`: downloads the zip of the Revit year, checks the hash, installs; no SDK | `install.ps1`, `INSTALL.md` | R1, R10 | install in one command, no build | run on a machine without the .NET SDK | L | medium |
| 3.5 | Align the status wording with the version (point 5) | `README.md`, `pyproject.toml` classifier | R9 | one message about maturity | read both | S | none |
| 3.6 | MCP bundle (`.mcpb`) for one-click install in desktop clients | `tools/`, `release.yml` | R1 | install without a terminal | open the bundle in a desktop client | L | medium, after 3.3 |

### Phase 4: README and docs

Fifth because badges, the install line and the picture depend on phases 2 and 3.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 4.1 | Reorder the README on the skeleton of the survey (section 4): title, one line, badges, picture, Quick start, What it does, Safety in five lines, Status, Docs, Licence | `README.md` | D1 | Quick start is the first H2; under 12 KB | H2 list; file size | M | low |
| 4.2 | Badges: CI, release, licence, Revit years, tool count (generated) | `README.md` | D2 | state visible at a glance | badges render | S | none |
| 4.3 | A 20 second capture: dry run, receipt, kept change, undo entry, on a sample model | `docs/media/` | D2 | the product is seen working | picture under 3 MB in the README | M | needs a recording session (point 10) |
| 4.4 | Generate every count in prose between markers; `tools --check` fails when a typed number differs | `catalog.py`, `README.md`, `docs/OVERVIEW.md` | D3 | no stale count | change a count by hand, CI fails | M | low |
| 4.5 | Move working notes under `docs/dev/` (`plans`, `handoff`, `map`, `benchmark` drafts) and `tools/prototypes/` under `tools/prototypes/`, by `git mv`; fix the links | `docs/`, `CLAUDE.md`, `CONTRIBUTING.md` | D4 | `docs/` root holds user docs only | link check in CI | M | medium: many relative links (point 7) |
| 4.6 | One page `docs/CONTEXT-COST.md`: weight per profile and how to choose | `docs/` | T1 | the context cost is documented | page exists, numbers generated | S | none |

### Phase 5: proof

Last because it needs Revit sessions and is the longest; it is also what turns claims into facts.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 5.1 | Play the M8 acceptance in Revit, toolset by toolset; mark each tool `played` in the registry | `docs/dev/plans/m8-everything/05-acceptance.md`, registry | P1 | the README states how many tools were played | generated count "played in Revit: n of 344" | XL | needs Revit time |
| 5.2 | Decide the Revit year policy by ADR (point 6), then play the self-test on 2025 and 2027 | `docs/DECISIONS.md`, Status | P2 | each built year is either exercised or labelled untested | self-test report per year | L | needs the installs |
| 5.3 | Rerun the benchmark scenarios with M8 and add the context cost per profile | `docs/benchmark/` | P3 | a dated, reproducible comparison | new dated file | L | low |
| 5.4 | Measure S4 over a real working day and cap the largest answers (pagination defaults, `result_ref`) | read tools | S4 | the cost of a long session is known | byte totals before and after | L | low |

## 5. Expected result on the catalogue

| State | Tools listed | Bytes | Tokens (estimate) |
|---|---|---|---|
| Today, default | 344 | 566,363 | 140k to 160k |
| After phase 1, every tool listed | 344 | about 400,000 | 100k to 115k |
| After phase 2, default (core only, today's schemas) | 45 | 49,833 | 12k to 14k |
| After phases 1 and 2, default | 45 | about 35,000 | 9k to 10k |

## 6. Points to decide

| # | Point | Options | Recommendation | Reason | Blocks |
|---|---|---|---|---|---|
| 1 | Default tool surface | every tool; core only; a profile | core only, `--all-toolsets` to opt out | minus 91 % at the first turn; the mechanism exists | 2.2 to 2.4 |
| 2 | `allow_reference` and `policy` | keep; hide from schemas and still accept; remove | hide and still accept for one minor version, then remove | 9 % of the catalogue for nothing, no client breaks | 1.3 |
| 3 | `pid` and `timeout_s` on every tool | keep; session level; keep `timeout_s` on scripts and long tools only | `pid` through `switch_target` only, `timeout_s` on scripts, exports and multi-file tools | 68 KB; one instance is the common case | follow-up to 1.4 |
| 4 | "Untrusted data" sentence on 291 tools | keep; once in `INSTRUCTIONS` | keep | 3 % only, and it is part of the safety stance | nothing |
| 5 | Maturity wording | "Pre-alpha"; "Beta"; none | "Beta, exercised on Revit 2026" and classifier `4 - Beta` | 1.x with "Pre-alpha" reads as a contradiction | 3.5, 4.1 |
| 6 | Revit years | 2025 to 2027; add 2022 to 2024 | stay on 2025 to 2027 and say it is a choice (.NET 8, IronPython 3.4) | older years need a second runtime target: XL for a shrinking base | 5.2 |
| 7 | Working notes in a public repository | leave; `docs/dev/`; private repository | `docs/dev/` | they document how the project is built; they only need to leave the user path | 4.5 |
| 8 | Field survey naming third-party projects | commit as is; keep out; commit facts only | keep the working copy out; update `docs/COMPARISON.md` with verified facts and links | a public file judging other projects needs each claim checked twice | 5.3 |
| 9 | Order of distribution channels | zips; PyPI; bundle; installer | zips and PyPI first, `-FromRelease` next, bundle last | each step reuses the previous one | phase 3 |
| 10 | Demo capture | recorded by the maintainer; generated from `capture_view` stills | recorded on a sample model, never a real project | a real session convinces, stills do not | 4.3 |
| 11 | Branch cleanup | keep all; archive tags then delete | archive tags then delete | 18 merged branches hide the 4 live ones; a tag keeps every commit reachable | 0.6 |

## 7. Not verified

- Token counts are byte estimates. The real cost per client (S2) is not measured.
- Nothing was run in Revit or AutoCAD. Test suites were counted, not rerun.
- S1 to S5 are open.
- GitHub rendering of the issue templates was not checked (the community API reports none although two exist).
