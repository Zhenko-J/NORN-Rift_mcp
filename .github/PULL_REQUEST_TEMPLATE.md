<!-- Rules: CONTRIBUTING.md. Where things live and what moves with a change: docs/dev/map/CONTEXT.md. -->

## What and why

<!-- One or two sentences. Link the issue or the ADR when there is one. -->

## Checks

Tick what you ran; strike what does not apply to this change.

- [ ] **Build:** `dotnet build addin/rift.sln -c "Release R26"` ends without a warning
- [ ] **Add-in tests:** `dotnet test addin/tests/Rift.Tests -c "Release R26"` is green
- [ ] **Server tests and lint:** `uv run --directory server pytest -q`, `ruff check .` and `ruff format --check .` are green
- [ ] **Generated listings:** `rift-mcp tools --check`, `schemas --check`, `permissions --check` and `python tools/gen_pamphlet.py --check` pass (a tool's name, arguments, description or toolset changed: regenerate with `--write`)
- [ ] **Changelog:** a line under `Unreleased` in `CHANGELOG.md` (or the `no-changelog` label, with the reason below)
- [ ] **Privacy:** no model file, no real project, client, organisation or person name, no absolute path, no screenshot showing a title bar or a title block

## Not played in Revit

<!-- Say exactly what was not exercised inside Revit or AutoCAD (tool, Revit year, document kind), or write "nothing: played in Revit <year> on a throw-away project". A script change is not checked until it has run in Revit. -->
