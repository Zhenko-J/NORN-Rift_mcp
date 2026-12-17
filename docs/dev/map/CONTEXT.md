# Map — where things live and what a change hits

One job: before editing, find the file that owns a fact and the other files that move with it.
This page routes and stores nothing else: the rules are in [CONTRIBUTING.md](../../../CONTRIBUTING.md),
the reasons in [DECISIONS.md](../../DECISIONS.md), the wire format in [PROTOCOL.md](../../PROTOCOL.md).
When this page and the code disagree, the code wins: fix the page.

## Where things live

| Thing | Home |
| --- | --- |
| MCP server (Python) | `server/src/rift_mcp/`: core modules at the root, served tools in `tools/`, one fragment per domain in `domains/` |
| A typed tool, server side | its entry in `registry.py` or in a `domains/<domain>.py` fragment: name, toolset, arguments, description |
| A typed tool, Revit side | `addin/src/Rift.Scripting/Tools/<Toolset>/<name>.py`, one folder per toolset; the shared preludes `_common.py` and `_family.py` at the root of `Tools/`; AutoCAD tools in `Tools/AutoCad/` |
| Add-in (.NET) | `addin/src/`, one project per role: `Rift.Core` (protocol, guards), `Rift.Scripting` (engines, script policy, scripts), `Rift.Revit`, `Rift.AutoCAD`, `Rift.Ui`, `Rift.Addin` |
| Generated listings | `docs/TOOLS.md` (tool table), `docs/pamphlet/` (`tools.json`, `schemas.json`, `permissions.claude.json`, `index.html`) |
| Shared contracts | `shared/schemas/` (pipe transport, signing test vectors) |
| Plans and acceptance records | `docs/dev/plans/<feature>/`, dated: history, not a specification |
| Guides for an assistant | `AGENTS.md`, `agents/` |
| Build and release scripts | `tools/`, `setup.ps1`, `install.ps1`; the release itself in `.github/workflows/release.yml` |

Product names and code names: a *toolset* is a group of typed tools switched on together; a
*domain* is the fragment file that declares several toolsets; a *typed tool* is an MCP tool whose
body is an embedded IronPython script.

## If you change this

Hits are first order only. *Does not hit* names the neighbour people expect to move and that does not.

| You change | Hits | Does not hit |
| --- | --- | --- |
| A tool's name, arguments, description or toolset (`registry.py`, a fragment) | The four generated listings: `rift-mcp tools --format md --write`, `tools --format json --write`, `schemas --format json --write`, `permissions --format claude --write`, then `python tools/gen_pamphlet.py`; `tools/assemble_acceptance.py` when the tool belongs to a fragment. `Rift.Ui` embeds `tools.json`: rebuild the add-in. The weight ceilings of `server/tests/unit/test_weight.py` (`rift-mcp tools --weight` prints the figures) | The script, unless an argument it reads changed |
| What a client is given of a schema (titles, null branches, arguments accepted but not published), or the refusal of an unknown argument key (`publish.py`) | `docs/pamphlet/schemas.json` (`schemas --format json --write`), the weight ceilings, `server/tests/unit/test_publish.py` | Validation: it runs on the argument model built from the tool's signature |
| A tool's toolset | The folder of its script: `Tools/<Toolset>/` must follow (`test_registry.py`) | The embedded resource name: scripts are embedded under their file name alone |
| A typed tool's script (`Tools/**/<name>.py`) | The server lint (`lint.py`, IronPython 3.4 only); the tests that read scripts (`server/tests/unit/scripts_dir.py`); a Revit API name one year lacks needs a `# rift-years:` line (`ScriptApiYearsTests`). The installed add-in keeps the old script until it is rebuilt and reinstalled, Revit closed | The listings |
| `Tools/_common.py` or `_family.py` | Every typed tool: run the whole add-in and server suites, then play the affected tools in Revit | — |
| A tool's refusal (`refusal`, `bad_argument`, `not_found`, `ambiguous`, `api_limit` in `_common.py`) | `details.kind` of `SCRIPT_ERROR` (`Runs/ToolRefusal.cs`, `docs/PROTOCOL.md` Refusal kinds). The name comparison exists twice, in `_common.py` (`closeness`) and in `ToolRefusal.cs` (`Closeness`, for C# operations): change both, `ScriptRefusalTests` compares them. A script variable named like a helper replaces it for that run (same test file) | The error code and `error.type` (`ValueError`); `_family.py`, a module of its own without these helpers |
| A new typed tool | Registry or fragment entry, script in its toolset folder, `selftest_args` for `rift-mcp selftest --tools`, the listings, the tool counts written by hand in `README.md` and asserted in the tests of its domain, a `CHANGELOG.md` line | `Rift.Scripting.csproj`: the glob embeds every script |
| A tool Revit's API cannot offer | `EXCLUDED` in `registry.py`, with the reason: the catalogue search answers it as `not_offered` | — |
| A prompt or a job recipe | `prompts.py`, `domains/_beyond_recipes.py`; the prompt count written by hand in `README.md` | The listings |
| The server instructions (`INSTRUCTIONS` in `server.py`) | Kept under 5000 characters (`test_fragments_integration.py`); `agents/first-session.md` and `SECURITY.md` say the same things in long form | — |
| What Heimdall refuses in a script (`ScriptPolicy.cs`) | `lint.py` on the server mirrors it; `SECURITY.md`; `describe_api` reports it | Loki, which lifts these limits by design |
| The wire protocol (a frame, a code, a field) | `PROTOCOL_VERSION` in `server/src/rift_mcp/__init__.py` and `addin/src/Rift.Core/Protocol/ProtocolVersion.cs`; `docs/PROTOCOL.md`; `shared/schemas/transport-pipe.md`; additions only within a major version | — |
| The signing scheme | `shared/schemas/test-vectors/` (`tools/gen_hmac_vectors.py`), read by both test suites | — |
| A supported Revit year | The list in `CONTRIBUTING.md` (build properties, package versions, solution configurations, CI matrix, `revit-api-years.json`); `test_revit_years.py` checks they agree | — |
| A Python dependency | `server/pyproject.toml`, `server/uv.lock`, `THIRD_PARTY.md` | — |
| The version | `<Version>` in `addin/Directory.Build.props` and `version` in `server/pyproject.toml`, together (`tools/release_check.py` refuses a tag when they differ), then `server/uv.lock` (`uv lock`); a release also needs a `## [<version>]` section in `CHANGELOG.md` | `PROTOCOL_VERSION`, which has its own number |
| A job or an artifact name of `ci.yml` | `.github/workflows/release.yml` runs `ci.yml` as its build and downloads `rift-addin-<year>` and `rift-autocad-2026` | — |
| The name or the layout of a release file | `tools/package_release.ps1` (writes it) and `tools/get_release.ps1` (reads it), `setup.ps1 -FromRelease`, `INSTALL.md`, `docs/REFERENCE.md` (Releases), `server/tests/unit/test_release.py` | `install.ps1`: it reads the unpacked folder, laid out like `addin/dist` |
| Anything a user can see | A line under `Unreleased` in `CHANGELOG.md` | — |

## Check

`uv run --directory server pytest -q`, `dotnet test addin/tests/Rift.Tests`, and
`uv run rift-mcp tools --check` (with `schemas --check`, `permissions --check` and
`python ../tools/gen_pamphlet.py --check`) from `server/`. A change to a script is not checked
until it has been played in Revit on a throw-away project.
