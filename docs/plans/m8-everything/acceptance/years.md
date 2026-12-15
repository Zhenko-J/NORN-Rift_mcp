## years — RIFT for Revit 2025, 2026 and 2027

Nothing has been run in Revit (Revit belongs to the user during the work; only Revit 2026 is installed on the maintainer's machine). What is proven outside Revit: `Release R25` and `Release R26` build without warnings or errors and are staged in `addin/dist/2025` and `addin/dist/2026` with their `SHA256SUMS.txt`; the C# code of `Rift.Revit` and `Rift.Addin` compiles without errors or warnings against the 2027 API and the .NET 10 reference assemblies (Roslyn check outside the SDK, the .NET 10 SDK not being installed); `ScriptApiYearsTests` passes on the embedded scripts; `install.ps1` puts each year in its own folder on temporary folders.

To check, year by year, on a SANDBOX copy of a project:

### Revit 2026 (non-regression)

1. `dotnet build addin/rift.sln -c "Release R26"`, Revit closed, `pwsh -File install.ps1 -Years 2026`: the `NORN` / `RIFT` ribbon appears, `get_context` answers `version: 2026`.
2. `rift-mcp selftest` then `rift-mcp selftest --write` on the SANDBOX copy: same results as before the wave (no line newly failing).
3. `create_rebar` on a concrete column or beam (straight shape, `layout: single`), as a dry run then kept: the bar is created as before (`RebarHookOrientation` path unchanged in 2026).

### Revit 2025 (machine where Revit 2025 is installed)

4. `pwsh -File setup.ps1 -CheckOnly -Year 2025`: every check passes ("Revit 2025 installed (Release R25)", SDK 8.0.400 or later).
5. `pwsh -File setup.ps1 -Year 2025` (Revit closed): `%APPDATA%\Autodesk\Revit\Addins\2025\rift.addin` and `rift\SHA256SUMS.txt` present; Revit 2025 starts, "Always Load" once, the `RIFT` panel appears.
6. `rift-mcp doctor`: the instance carries `"revit": "2025"`; `get_context` answers `version: 2025`.
7. `rift-mcp selftest` then `--write` on a SANDBOX copy: count the `ok`, `skip` and `fail` lines; any failing line that passes in 2026 is an API difference to note here with the message.
8. `run_query` with `result = doc.Application.VersionNumber`: `"2025"`; `list_view_templates`, `list_sheets`, `audit_template` preset `all`: complete answers (no `AttributeError` in the run log).
9. `create_rebar` (straight shape): `RebarHookOrientation` path (2025 does not have `BarTerminationsData`), bar created.

### Revit 2027 (machine where Revit 2027 and the .NET 10 SDK are installed)

10. `dotnet --list-sdks` shows an SDK 10; `dotnet build addin/rift.sln -c "Release R27"`: 0 warnings, 0 errors (the SDK 10 analysis rules are pinned to the 8.0 set; if a new IDE rule breaks the build, note it here).
11. `dotnet test addin/tests/Rift.Tests -c "Release R27"`: the tests run under .NET 10 (IronPython 3.4.2 engine included); note the total and the failures.
12. `pwsh -File setup.ps1 -Year 2027` (Revit closed) then start Revit 2027: the `RIFT` panel appears, the activity card and the Status window open (WPF under .NET 10), `get_context` answers `version: 2027`.
13. `rift-mcp selftest` then `--write` on a SANDBOX copy: as in point 7.
14. `create_rebar` (straight shape and stirrup): `BarTerminationsData` path (no hook); check that the bar has the default terminations and the right orientation.
15. A C# script (`run_query` `language: csharp`): it compiles in memory under .NET 10 (embedded Roslyn 4.8) and answers.
