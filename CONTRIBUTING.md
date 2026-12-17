# Contributing

Thank you for your interest. A few ground rules, written to keep this project maintainable by a single part-time maintainer.

## Scope and expectations

- **No SLA.** Issues and pull requests are reviewed when time allows.
- **Supported platform**: Revit 2025, 2026 and 2027 (built; only 2026 exercised inside Revit so far), Windows 11. Revit 2024 and earlier run on .NET Framework 4.8 and are not supported. A new year is one entry in `RiftRevitYears` and `<Configurations>` (`addin/Directory.Build.props`), one `RiftRevitApiVersion` line (`addin/Directory.Packages.props`), the solution configurations, one CI matrix entry and a regenerated `revit-api-years.json`; `test_revit_years.py` checks they agree.
- **No external LLM calls** inside RIFT. Learning features (tool suggestions, rule proposals) are produced locally and always require a human to review and activate them.
- **The add-in depends on nothing but Revit.** `addin/` is a standalone .NET `IExternalApplication`; it does not load, import, reference or require any other Revit add-in (ADR-011), and its dependencies are isolated in their own `AssemblyLoadContext` (ADR-021). Build rules: .NET SDK 8 (and the .NET SDK 10 for Revit 2027), one configuration per Revit year — `dotnet build addin/rift.sln -c "Release R25"`, `"Release R26"`, `"Release R27"` — and `dotnet test addin/tests/Rift.Tests` (any configuration: it builds the host assemblies `ArchitectureTests` reads), warnings are errors, banned APIs (process spawning, networking, console) fail the build. Scripts executed by the add-in are Python 3.4 as implemented by IronPython 3.4 (ADR-016); the server lint is the judge. C# that differs between years goes under `#if REVIT2026_OR_GREATER` (constants `REVIT<year>` and `REVIT<year>_OR_GREATER`); a tool script, shared by every year, handles a Revit API name that one year lacks at run time (guarded import, `getattr`) and declares it with a `# rift-years: <Name> <why>` line, which `ScriptApiYearsTests` requires (data: `dotnet run --project tools/revit_api_years -- --write` after changing a reference package version). See `addin/README.md`.

## Privacy — read this before any commit

This repository is public. Never commit:
- model files (`*.rvt`, `*.rte`, `*.rfa`), Revit journals, dumps, discovery files, `.key` files, `runs/`, `captures/`, `learning/`;
- real project names, client names, internal identifiers, absolute paths containing a user name, machine names, screenshots showing a title bar or a title block;
- test fixtures extracted from a real model — fixtures are generated from a fictitious project created by the test itself.

CI runs `gitleaks` plus generic patterns; the maintainer runs an additional private term check. Install the hooks: `pre-commit install && pre-commit install --hook-type pre-push`.

## Workflow

1. Open an issue first for anything bigger than a typo. Bug reports must include the output of `rift-mcp doctor` (redacted) and, when relevant, a `run_id`.
2. Branch from `main` (`feat/…`, `fix/…`, `bench/…`). `main` is protected; everything lands through a pull request, even from the maintainer.
3. Add a line under `Unreleased` in `CHANGELOG.md` (Keep a Changelog). CI fails without it unless the PR carries the `no-changelog` label.
4. Tests: server code is tested with `pytest` against the fake Revit in `server/tests/fake_revit`; add-in code that does not need Revit is unit-tested with xUnit in `addin/tests`; behaviour inside Revit is covered by the self-test ribbon button, run manually and recorded in the release PR.
5. Files adapted from bimwright/rvt-mcp keep the attribution header required by Apache-2.0 §4.

## Decisions

Architecture decisions are recorded in `docs/DECISIONS.md` (ADR-NNN). Propose a change by opening an issue that references the ADR you want to revisit.

## Publication checklist (maintainer)

Run before the first public push and before every release:
1. `git log --all -p | grep -E "$PRIVATE_TERMS"` is empty (history counts, not only HEAD).
2. No fixture comes from a real model; `tests/` only contains generated data.
3. `docs/` screenshots are cropped (no title bar, no title block); example project is fictitious; no absolute path.
4. `pyproject.toml` authors = pseudonym + dedicated e-mail; no employer homepage.
5. `git log --format=%ae | sort -u` shows only the pseudonym address.
6. `.gitignore` covers `runs/`, `captures/`, `learning/`, `*.rvt`, `*.rte`, `*.dmp`, `journal.*.txt`, `private-terms.txt`, `export-allowlist.txt`, local `policy.json`.
7. `SECURITY.md`, `LICENSE`, `NOTICE`, `THIRD_PARTY.md`, `CODEOWNERS`, trademark disclaimer present.
8. Every `skills/*/SKILL.md` and `rules/*.yaml` re-read by a human (richest in internal context).
9. Dependabot, CodeQL and private vulnerability reporting enabled.
10. Clone the public repository into an empty folder, run `gitleaks detect` and the private regex again.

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
| `tools/` | Pamphlet generator, HMAC vector generator, checksum and private-term scripts, release gate, packing and download (`release_check.py`, `package_release.ps1`, `get_release.ps1`) |
| `setup.ps1`, `install.ps1` | One-command installation (from a local build, or from a release with `-FromRelease`); add-in install and uninstall with checksum verification |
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

On 2026-12-17 there were 4,082 xUnit tests and 1,050 pytest tests. The xUnit tests compile every embedded script under IronPython 3.4 with the allowed imports only, check that reads open no transaction and writes do, check every script against the Revit API names that differ between 2025, 2026 and 2027 (`ScriptApiYearsTests`), and check routing. On the server, `test_fragments.py` walks every M8 fragment and `test_fragments_integration.py` checks what no single fragment can (names and lint codes declared once, routing between Revit and AutoCAD, the instructions' budget). The pytest suite includes end-to-end runs of the real CPython client against the real pipe listener in `Rift.PipeHost`. Behaviour inside Revit is checked with `rift-mcp selftest` on a SANDBOX copy and recorded in the milestone status files.

**CI** (`.github/workflows/ci.yml`) runs four jobs:

- **Privacy:** gitleaks, a clean-room guard (no pyRevit code imported or referenced) and a private-term check.
- **Server:** ruff, pytest, and freshness checks for the schemas, permissions, tool listings and pamphlet.
- **Add-in:** one job per Revit year (2025, 2026, 2027): builds without Revit, runs xUnit, verifies `SHA256SUMS.txt`, and uploads the staged add-in of that year.
- **Changelog:** requires a `CHANGELOG.md` line on every pull request, unless the PR has the `no-changelog` label.

**Release** (`.github/workflows/release.yml`) runs on a tag `v<version>`. It refuses a tag that is not the version of `addin/Directory.Build.props` and `server/pyproject.toml`, or a version without a section in `CHANGELOG.md` (`tools/release_check.py`); it runs the CI jobs above, packs one zip per Revit year and one for AutoCAD with one `SHA256SUMS.txt` (`tools/package_release.ps1`), attaches them to the GitHub release of the tag with the changelog section as notes, and, when the repository variable `PUBLISH_PYPI` is `true`, publishes the server on PyPI by trusted publishing. Started by hand from the Actions tab it is a rehearsal that publishes nothing: run one before the tag. `setup.ps1 -FromRelease` installs from these files (`tools/get_release.ps1`); `server/tests/unit/test_release.py` covers the gate, the packing and the download-and-verify step against temporary folders.

Dependency updates arrive once a month, one grouped pull request per ecosystem (`.github/dependabot.yml`: uv, NuGet, GitHub Actions). The Revit and AutoCAD reference packages are left out: their version follows the host year, not the latest release. A pull request follows `.github/PULL_REQUEST_TEMPLATE.md`; conduct is covered by [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
