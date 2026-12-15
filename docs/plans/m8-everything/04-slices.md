# Gate 4 — Slices

The maintainer asked (2026-11-12) for "all the batches and beyond", gates and slices **chained without intermediate validation**, as for M7. Each domain is a slice entrusted to an agent, in its own worktree cut from the foundation commit.

## Rules common to every slice

1. Read `RECIPE.md` and `02-architecture.md`. Edit nothing on the list "What stays shared"; what would need changing there is written in `changelog/<domain>.md` under "For the integrator".
2. Tests first (`server/tests/unit/test_m8_<domain>.py`, and `addin/tests/Rift.Tests/<Subject>Tests.cs` for C# code without Revit), then the fragment, the scripts, the handlers.
3. Check outside Revit: `dotnet build addin/rift.sln -c "Release R26"`, `dotnet test addin/tests/Rift.Tests -c Release`, `uv run --directory server --extra dev pytest -q`, `uv run --directory server --extra dev ruff check .`, listings regenerated (`--write`) then checked (`--check`), `pwsh -File tools/check_private_terms.ps1 <files>`.
4. **Never** a `rift-mcp` command that talks to Revit or AutoCAD, an installation, a closing: they belong to the user. What remains to be run in Revit goes into `acceptance/<domain>.md` and into `to_check_in_revit`.
5. A single local commit per slice (or a few), nothing is pushed.
6. Decide alone what the domain does not say, and write it down (in `changelog/<domain>.md`); an exclusion is justified in `Fragment.excluded`.

## Merge order

The `reliability` and `years` domains touch core code by nature (client, transport, router, build files): merged **first**, in that order. Then `know` (toolsets enabled in session may touch `server.py`) and `see`. Then the content domains, in any order: `modelling`, `editing_annotation_views`, `settings_schedules_worksharing_documents`, `mep_structure`, `autocad`, `beyond`. At each merge, a conflict on a generated listing: take one side, regenerate.

## Slices

| # | Domain (fragment) | What becomes true | Shared files the domain may have to touch |
|---|---|---|---|
| 0 | **`core`** — foundation (done) | fragments exist and are discovered on the server and add-in sides; `list_scope_boxes`; ADR-043; `RECIPE.md` | — |
| 1 | **`reliability`** | `cancel_job` usable while waiting (the job id is returned to the client as soon as it is accepted); rediscovery of the instance within the same call on `TARGET_LOST`; read timeouts on the named pipe; rate-limited secret rotation; guard against calls that defeat the cooperative timeout (catastrophic regular expression: refusal or own timeout); tool-by-tool dry-run selftest (each typed write run as a dry run on a SANDBOX copy) | `client.py`, `transport/`, `RequestRouter`, `JobOp`, `ScriptPolicy`: **yes** (merge no. 1) |
| 2 | **`years`** | builds for other Revit years (configurations `Release R25`, `R27`…, per-year API constants, compatible scripts), `ArchitectureTests` on `bin\Release` repaired | `Directory.Build.props`, `*.csproj`, `rift.sln`, `setup.ps1`: **yes** (merge no. 2) |
| 3 | **`see`** | a view, a sheet or a region rendered as an MCP image in the answer; read a modal dialog box and answer it with the user's consent | no: a `Served(..., content=True)` returns an MCP `Image` (proven by `test_m8.py`); reading a dialog box goes through a C# operation |
| 4 | **`know`** | `describe_api` (reflection on the loaded API: members, overloads, enumerations); import of parameter values from CSV/XLSX read by the server; toolsets enabled during the session | toolsets in session: `server.py` (`--toolsets`): to flag if a `Served` is not enough |
| 5 | **`modelling`** | stairs (`StairsEditScope`, lifts `rvt-mcp:revit_stairs`), railings, ramps, openings and shafts, curtain wall grids/mullions/panels, toposolid, extrusion roof, model lines, reference planes, DirectShape, attach a wall, wall profile | no |
| 6 | **`editing_annotation_views`** | align, trim/extend, split, offset, array; spot elevations/coordinates, revision clouds, detail components, symbols, 2D extents; view range, section box, 3D orientation/camera, dependent views, legend duplication, colour legends | no |
| 7 | **`settings_schedules_worksharing_documents`** | key schedules, material takeoffs, sheet lists, calculated fields; line styles and patterns, fill patterns, object styles, units, text and dimension types, global parameters, transfer of standards; enable worksharing, worksets, reload latest, borrow/relinquish; new document from a template, save as, print | no (operations outside undo through `Op(changes="agreement")`) |
| 8 | **`mep_structure`** | circuits, insulation, sizing; trusses, area and path reinforcement, analytical model | no |
| 9 | **`autocad`** | kept writes in AutoCAD (M8-wave `acad_*` tools, `Tools/AutoCad/` scripts) | no |
| 10 | **`beyond`** | snapshots and comparison of two states of the model; one tool on several documents; whatever the plan justifies along the way | no |
| 11 | **Integration** | merges in the order above; listings regenerated; `uv run --directory server python ../tools/assemble_m8.py --changelog`; `INSTRUCTIONS`, `PROTOCOL.md`, `SECURITY.md`, `agents/first-session.md` from the "For the integrator" notes; `_common.py` helpers factored out; `00-status.md` | all, by definition |

## Tests per slice

Each slice: `test_m8.py` (generic, already written, never edited) passes on its fragment; `test_m8_<domain>.py` covers its sent arguments, its refusals before sending, its served handlers, its prompts, its selftest checks (with a fake add-in and `selftest.run_fragment_checks`), its lint rules; `TypedToolTests` and `TypedToolConventionTests` pass on its scripts; its pure C# classes have their xUnit tests.
