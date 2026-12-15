# Research: family creation in bimwright/rvt-mcp and pyRevit (2026-11-04)

Reading of the public sources (GitHub) and of the local installation of the pyRevit MCP extension. Nothing was executed. Sources at the bottom of the page.

## bimwright/rvt-mcp (Apache-2.0)

No tool creates a family (no `NewFamilyDocument`, no `FamilyManager`, no `FamilyTemplatePath` in any tool; no `PostCommand`).

| Tool | What it does | API calls | Limits |
|---|---|---|---|
| `revit_load_family_from_path` | loads or reloads an `.rfa` | `doc.LoadFamily(path, opts, out fam)` in a transaction; `IFamilyLoadOptions` set by `overwrite_existing` and `overwrite_parameter_values` | identical content: Revit returns false (treated as a refusal) |
| `revit_export_family_to_path` | saves a project family as `.rfa` | `EditFamily` → `SaveAs(path, OverwriteExistingFile)` → `Close(false)` in a `finally` | refuses in-place and system families |
| `revit_duplicate_family_type` | duplicates a type (including `WallType`, `FloorType`) with values | `ElementType.Duplicate` | does not touch the layers (`CompoundStructure`) |
| `revit_send_code_to_revit` | Roslyn C#, `compile_only` | syntax rewriting that spots `OpenDocumentFile`, `NewFamilyDocument`, `NewProjectDocument`, `EditFamily` (`McpDocument.TrackOpened`) and redirects `Close(false)`; failure preprocessor that rolls back | can create a family, transactions are up to the script; "tracking" a document does not amount to permission to save it; reflection escapes the tracking |
| `revit_batch_execute` | N tools in a `TransactionGroup` (one Undo entry) | `Assimilate` / `RollBack` | active document only |

## pyRevit MCP extension (MIT, pyRevit Routes, port 48884 without authentication)

`execute_revit_code`: IronPython `exec()` without an automatic transaction (`use_transaction` documented, not implemented), without any guard: anything is possible, `NewFamilyDocument` and `SaveAs` included. `save_document` does `Save` or `SaveAs` without restriction. `close_document` goes through `PostCommand(Close)` (the API refuses `Close` on the active document): asynchronous, with no reliable return. `place_family`: `symbol.Activate()` then `NewFamilyInstance`.

## pyRevit 7, "Agent Runtime" (develop branch)

Same idea as RIFT: `run_query` / `run_modify` under a `TransactionGroup` "Agent: <title>", diff through `DocumentChanged`, dry run, `ask`, `auto` modes.
- Family documents opened by `EditFamily` or `NewFamilyDocument` are **not** undone by the dry run: they are closed without saving at the end of the run; only the `LoadFamily` into the project can be undone.
- `Save` / `SaveAs` blocked during a run; the documentation contradicts itself on whether a family obtained from `EditFamily` can be saved.
- `pyrevitlib`: `FamilyLoaderOptionsHandler` (always yes), `load_family*`, `create_text_type`, `create_filledregion`, `create_wall`. Layers go through `GetCompoundStructure` / `SetCompoundStructure`.
- `family-geometry` skill: parametric box (reference planes, labelled dimensions, extrusion locked by alignments), tested in 2024 and 2026.

## What RIFT takes from them

1. **Full life cycle of a family document in a single call**: `NewFamilyDocument` or `EditFamily` → transaction in the family (`try/except RollBack`) → `LoadFamily(project, opts)` → `Close(false)` in a `finally`. Roll back the transaction **before** closing (otherwise "Close is not allowed when there is any open sub-transaction" hides the real error).
2. Parameterised `IFamilyLoadOptions` (`overwrite`, `overwrite_parameter_values`) and a `was_overwrite` return.
3. Two-stage dry run: the load into the project is rolled back with the group; the family document is closed without saving; the receipt says so.
4. Tracking of the documents opened during the call, automatic closing, report of those that remain open.
5. After a reload, the original `Family` object is no longer valid: find it again by name.
6. Templates: `Application.FamilyTemplatePath` + language subfolder, folder listed rather than guessed; check `OwnerFamily.FamilyCategory`; hosting no longer changes after creation.
7. System types: `Duplicate` → `GetCompoundStructure` → layers and materials → `SetCompoundStructure`. Neither project makes it a tool: RIFT will.
8. One Undo entry per batch, failure preprocessor that rolls back on error.
9. `compile_only` (RIFT already has it: `op: compile`).
10. Save a new `.rfa` only on request, to a given path (separate permission).

## Limits of the Revit API

- **In-place families and in-place masses: no creation through the API** (confirmed by Autodesk); `EditFamily` refuses them (`Family.IsEditable` false). Equivalents: a loadable family, or a `DirectShape` (not equivalent to an in-place family).
- **System families**: only types can be created (`Duplicate`); no unloading or `.rfa` export.
- **Active document**: `Close` forbidden, only `PostCommand(Close)` (asynchronous, after the command returns, one at a time).
- `Save` / `SaveAs` fail as long as an API `TransactionGroup` is open on the document.
- `OpenAndActivateDocument` under an open group raises "An internal error has occurred" but opens the file: check `ActiveUIDocument` afterwards.
- New family: no type (`NewType` before `SetFormula`/`Set`); internal units in feet; names of the template's views and planes depend on Revit's language.
- Revit 2026 installs only part of the library: an `.rft` may be missing.

## Sources

- https://github.com/bimwright/rvt-mcp — `src/shared/Handlers/Families/{LoadFamilyFromPathHandler,ExportFamilyToPathHandler,DuplicateFamilyTypeHandler}.cs`, `src/server/Tools/FamiliesTools.cs`, `src/shared/Handlers/Runtime/{SendCodeToRevitHandler,BatchExecuteHandler}.cs`, `src/shared/Infrastructure/SendCodeDocumentRewriter.cs`, `docs/send-code.md`
- https://github.com/mcp-servers-for-revit/mcp-server-for-revit-python — `revit_mcp/{code_execution,document,placement}.py`
- https://github.com/pyrevitlabs/pyRevit/tree/develop — `docs/agent-runtime.md`, `pyrevitlib/pyrevit/agent/skills/{family-editing,family-geometry,revit-files,modeling}/SKILL.md`, `pyrevitlib/pyrevit/revit/db/create.py`
- In-place families: Autodesk forum "Creating in-place families", "How to create an in-place mass"; revitapidocs (Family editability).
