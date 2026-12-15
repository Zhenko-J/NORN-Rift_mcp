# Adding an M8 tool (ADR-043)

Your domain is one fragment: `server/src/rift_mcp/m8/<domain>.py`. The working example is `server/src/rift_mcp/m8/core.py` (+ `addin/src/Rift.Scripting/Tools/list_scope_boxes.py`, `server/tests/unit/test_m8_core.py`). Exact templates: `02-architecture.md`, "Gabarits exacts".

## 1. Create these files (and only these)

Always, once per domain:
- `server/src/rift_mcp/m8/<domain>.py` defining `FRAGMENT = Fragment(domain="<domain>", title=...)`. Import only `from ..fragment import ...` at the top; import any other RIFT module inside the function that uses it.
- `server/tests/unit/test_m8_<domain>.py`
- `docs/plans/m8-everything/acceptance/<domain>.md` (French: what to check in Revit, observable and measured)
- `docs/plans/m8-everything/changelog/<domain>.md` (English, Keep a Changelog bullet(s); add a "For the integrator" list for anything a shared file needs)

Then per tool:

| To add | In the fragment | Other new file |
|---|---|---|
| (a) typed read | `read(name, toolset, description, *origin)` in `tools`; `args[name] = [...] (+ PAGE for a list)` | `addin/src/Rift.Scripting/Tools/<name>.py`, first line `# rift-tool: read` (`Tools/AutoCad/` for `acad_*`) |
| (b) typed write | `write(name, ..., overwrites=True)` if it changes existing state; `args[name]` | same script path, first line `# rift-tool: write`, one `with tx("<name>"):` |
| (b') write that deletes | `write(name, ..., deletes=True)` and `deletes=frozenset({name})` | script first line `# rift-tool: write deletes` |
| (c) add-in operation (C#) | `operation(name, toolset, description, "<prefix>.<verb>", risk=...)`; `ops[name] = Op("<prefix>.<verb>", args, timeout_s, document=..., changes=...)` | `addin/src/Rift.Revit/Ops/<Name>Op.cs`: `[DiscoveredToolHandler] internal sealed class <Name>Op : IToolHandler` with a constructor `(RevitToolServices services)` and `Prefix => "<prefix>."` (AutoCAD: `Rift.AutoCAD/Ops/`, `AcadToolServices`). Revit-free logic in `addin/src/Rift.Scripting/<Domain>/` with `addin/tests/Rift.Tests/<Name>Tests.cs` |
| (d) tool served by the server | `served(name, toolset, description, ...)`; `served[name] = Served(handler, args, revit=True\|False, content=False\|True)` | long code in `server/src/rift_mcp/m8/_<domain>_<topic>.py` (a `_` module is not a fragment) |
| (e) prompt | `prompts=(prompt(name, description, "text with {scope}"),)` | — |
| lint rule | `lint_rules=(("E0xx", "error", re.compile(r"..."), "message"),)`; `guard_rules` for the ones Loki lifts | — |
| exclusion | `excluded={"rvt-mcp:<tool>": "reason"}`; `lifts=frozenset({...})` to take an excluded one over | — |
| selftest check | `selftest=(SelftestCheck("name", async_fn, writes=False),)` | — |

Rules `validate()` enforces (it fails the tests otherwise): wave M8; one kind per tool; reads `auto` and read-only; writes `never_auto`; an op that changes a document is `never_auto` with `document="required"`; never declare `expected_document`, `dry_run`, `policy`, `allow_reference`, `timeout_s`, `pid` (the server adds them); every argument described; lint codes unique.

## 2. Never edit

`registry.py`, `tools/typed.py`, `tools/typed_m7.py`, `tools/operations.py`, `mode.py`, `lint.py`, `server.py`, `selftest.py`, `catalog.py`, `fragment.py`, `Tools/_common.py` (copy a helper into your script instead), `Host.cs`, `AcadHost.cs`, `TypedToolTests.cs`, `TypedToolConventionTests.cs`, `test_m8.py`, `CHANGELOG.md`, `05-acceptance.md`, `00-status.md`, `docs/PROTOCOL.md`, `SECURITY.md`. Exceptions: the `reliability` and `years` domains (core code by nature, merged first).

## 3. Run these commands (repository root)

```
uv run --directory server --extra dev pytest -q
uv run --directory server --extra dev ruff check .
uv run --directory server --extra dev ruff format --check .
dotnet build addin/rift.sln -c "Release R26"
dotnet test addin/tests/Rift.Tests -c Release
uv run --directory server --extra dev rift-mcp tools --format md --write
uv run --directory server --extra dev rift-mcp tools --format json --write
uv run --directory server --extra dev rift-mcp schemas --format json --write
uv run --directory server --extra dev rift-mcp permissions --format claude --write
uv run --directory server --extra dev python ../tools/gen_pamphlet.py
uv run --directory server --extra dev rift-mcp tools --check
uv run --directory server --extra dev rift-mcp schemas --check
uv run --directory server --extra dev rift-mcp permissions --check
uv run --directory server --extra dev python ../tools/gen_pamphlet.py --check
pwsh -File tools/check_private_terms.ps1 <the files you created or regenerated>
```

Regenerate after the build: the C# tests read `docs/pamphlet/tools.json` to know which scripts must exist. `dotnet test addin/tests/Rift.Tests` builds the host assemblies it reads (any configuration); 0 failure is expected. `ScriptApiYearsTests` checks every embedded script against the Revit API of 2025, 2026 and 2027: a name one year lacks is handled at run time (guarded import, `getattr`) and declared on a `# rift-years: <Name> <why>` line (see `create_rebar.py`). Only after changing a Revit API package version: `dotnet run --project tools/revit_api_years -- --check`.

Shared helpers now in `Tools/_common.py` (use them, do not copy them): `WarningsRemover` (failures preprocessor for an edit scope's commit), `safe`, `elements_of`, `connectors_of`, `is_open_end`, `ws_int`. Lint codes taken: `W021` (modelling), `W040` (know), `E060`, `W061` (settings_schedules_worksharing_documents), `E070`–`E074` (autocad); `test_m8_integration.py` fails on a duplicate lint code or tool name across fragments. Give your typed tools minimal arguments in `Fragment.selftest_args` for `rift-mcp selftest --tools`.

## 4. Never

Call a `rift-mcp` command that talks to Revit or AutoCAD (`selftest`, `doctor`…), install the add-in, run `setup.ps1` or `install.ps1`, close anything: Revit and AutoCAD belong to the user. Put names of organisations, clients, projects, templates or workstation paths in a file (the repository is public). Write a file containing backslashes through a shell heredoc. Push.

## 5. Merging

A conflict in `README.md` (tools table), `docs/pamphlet/*`: take either side, then rerun the `--write` commands and `gen_pamphlet.py`. Nothing else should conflict; if it does, a shared file was edited.
