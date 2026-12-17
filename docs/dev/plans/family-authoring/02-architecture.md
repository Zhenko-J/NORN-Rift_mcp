# Architecture: family creation and parity with the user

## Existing code read

- `addin/src/Rift.Revit/Guard/WriteGuard.cs` — `Agent: <title>` group on the target document, read groups on the other documents (always rolled back), cancellation of save / save as / close / synchronise / export on **all** documents, `DocumentOpened` / `DocumentCreated` recorded (F-R14), failures rolled back without a dialog (ADR-010), dialog boxes forced to Cancel (ADR-009).
- `addin/src/Rift.Scripting/Runs/RunQueryOp.cs` (`RunModify`) — expected document, policy, dry run, arming, execution, decision; **a run that opened or created a document is never kept** (`ReasonDocumentOpened`), nor a run that wrote to another document (`ReasonOtherDocumentWrite`).
- `addin/src/Rift.Scripting/Runs/IRunHost.cs` — `IWriteGuard`, `GuardReport.DocumentsOpened`, `RunTarget`.
- `addin/src/Rift.Revit/Ops/RevitRunHost.cs` — the target is **always the active document** (`uiapp.ActiveUIDocument`).
- `addin/src/Rift.Revit/Ops/DocumentOp.cs` — `document.open` (`OpenAndActivateDocument`, `.rft` opened as is), `document.save` (refuses a document never saved, no save as), `document.close` (not the active document), `document.sync`.
- `addin/src/Rift.Scripting/ScriptPolicy.cs` — `OpenDocumentFile`, `NewFamilyDocument`… refused to the assistant's scripts in Heimdall; `EditFamily` missing from the list (gap).
- `addin/src/Rift.Scripting/Tools/_common.py`, `load_family.py`, `duplicate_family_type.py`, `create_shared_parameter.py` (`rift_dry_run` pattern for an effect outside the model, ADR-032 §4).
- `server/src/rift_mcp/lint.py` — E011 (`Save/SaveAs/Close/Synchronize…`) and E014 (`IFailuresPreprocessor`) stop `run_modify` in both modes; only E012 and W005 drop in Loki.
- `server/src/rift_mcp/mode.py` — Heimdall: fingerprint (tool, arguments, document) of a dry run valid for 30 min, one dry run = one keep; agreement in the chat (`CONFIRM_IN_CHAT`) for a **fixed** list of tools (`DELETES`, `DOCUMENT_AGREEMENT`).
- `server/src/rift_mcp/tools/typed.py` (`ARGS`), `registry.py` — a typed tool = a `ToolSpec` + an embedded script.
- `docs/DECISIONS.md` — ADR-006/007/009/010 (guards), ADR-027 §4 (element creation outside the catalogue), ADR-031 (guarded writes), ADR-032 (typed tools as scripts), ADR-036 (script policy), ADR-037 (Heimdall / Loki).

## The central lock

Everything gate 1 asks for runs into a single rule: **during a run, no document other than the target may live**. A document created or opened by the script is reported and condemns the run; it can be neither saved nor closed (the guard cancels both); and the target is necessarily the document shown. Blockers 1 to 5 of `00-status.md` follow from it.

The new piece is therefore a notion of **document owned by the run**: a document the run created (`NewFamilyDocument`, `NewProjectDocument`) or opened (`EditFamily`, `OpenDocumentFile`) during its execution. The guard follows it from start to finish, lets the script write to it, save it **only to a path the request declared**, and **always closes it without saving** on disarming, whatever happened. Documents the user had already opened keep today's rules.

## What it touches

### Add-in (C#)

| Component | Change |
|---|---|
| `WriteGuard` | Tracks the owned documents (`DocumentCreated` / `DocumentOpened` during the run). Lets `SaveAs` through on an owned document if the path is in the request's list of allowed writes and the run is not a dry run; lets `Close` of an owned document through. On disarming: rolls back what remains open in each owned document, then closes it without saving (`Close(false)`), in a `finally`, before deciding for the target. The user's documents: unchanged. |
| `RunQueryOp.RunModify` | An owned document that was closed again no longer condemns the run. Still condemning: a write to a user document, an owned document that could not be closed again. New receipt fields: `documents` (owned: title, opened/created, saved to which path, closed yes/no), `files` (written or, in a dry run, that would have been, with `exists` to flag an overwrite). |
| `RevitRunHost` | The target can be **any open non-linked document** named by `expected_document`, not only the document shown (`uidoc` is then `null` in the script). By default: the document shown, as today. |
| `ScriptPolicy` / `PythonPolicy` / `CSharpPolicy` | In Heimdall, `NewFamilyDocument`, `EditFamily`, `OpenDocumentFile`, `NewProjectDocument` leave the refused members **in a modify run** (they stay refused in `run_query`, where nothing is kept). `EditFamily` enters the list for `run_query` (current gap). `OpenAndActivateDocument`, `PostCommand`, events: still refused in Heimdall. |
| `DocumentOp` | `document.save` with `save_as` (absolute path): save as, including a document never saved; `document.open` with `background: true`: `OpenDocumentFile` without activating (the document becomes a possible target). `.rft` passed to `open`: refused with the advice to use `create_family` (never open the template itself again). |
| `Rift.Scripting/Tools/_family.py` (new, prelude of the family tools) | Reusable helpers, shipped and reviewed with the code: find a template (`FamilyTemplatePath` + language subfolder, list rather than guess), family transaction with a failure preprocessor **shipped by RIFT** (not written by the assistant, E014 stays), reference planes, labelled dimensions, parameters and formulas, types (`NewType` before `Set`), locked extrusion / sweep / revolution, subcategories, materials, annotation text and labels, flex test of all types, parameterised `IFamilyLoadOptions`. The same helpers are exposed to the assistant's scripts in `run_modify` (module `rift_family`). |
| Typed tools (new embedded scripts) | `list_family_templates` (read), `create_family`, `edit_family`, `set_type_layers` (write). Details below. |

### Server (Python)

| Component | Change |
|---|---|
| `registry.py` + `tools/typed.py` (`ARGS`) | Four typed tools, risk `never_auto` for the writes; arguments `save_to`, `load`, `overwrite`, `body`, `layers`. Generated lists regenerated (README, `tools.json`, `schemas.json`, `permissions.claude.json`). |
| `run_modify` | New argument `writes`: absolute paths the run is allowed to write (save as of an owned document). Passed to the add-in, part of the Heimdall fingerprint. |
| `lint.py` | E011 splits: `Save` / `SynchronizeWithCentral` / `SaveCloudModel` remain errors; `SaveAs` and `Close` become a warning ("allowed only on a document created or opened by the run, to a path in `writes`") — the add-in decides. E014 remains an error: the preprocessor goes through `rift_family`. |
| `mode.py` (Heimdall) | Agreement in the chat is no longer only a fixed list of tools: a dry-run receipt that announces an **overwrite** (`files[].exists`, or an already loaded family that would be replaced) makes agreement mandatory for the corresponding keep. Same token, same `confirm_change`. |
| `save_document` / `open_document` | Arguments `save_as` and `background`. `save_document` with `save_as` to an existing file: agreement in Heimdall. |
| MCP instructions, `agents/first-session.md` | When to use `create_family` / `edit_family` / `set_type_layers`, what Revit does not allow (in-place, new system family, closing the document shown) and the equivalent to propose. |

### Decision log

One ADR (ADR-041) before any code: documents owned by the run, non-active target, declared write paths, agreement on overwrite. It amends ADR-027 §4 (element creation enters the catalogue for families and types), ADR-031 §4 and F-R14 (an owned document closed again no longer condemns the run), ADR-036 §2 (document creation members allowed in a modify run in Heimdall).

## The tools

- **`list_family_templates`** (read): the installed `.rft` files, by language folder, with the category each one produces. The assistant chooses from the list instead of guessing a path.
- **`create_family`** (write): `template` (name or `.rft` path), `name`, `body` (code executed **in the family document**, with `doc` = the family, `project` = the target, and the `rift_family` helpers), `save_to` (folder or `.rfa` path, optional), `load` (yes by default), `overwrite`, `place` (optional: type, level, point, for the real trial). A single run: create → `body` → flex test → save as (if `save_to`, not in a dry run) → load into the target → close again.
- **`edit_family`** (write): `family` (name in the project) or `path` (library `.rfa`), `body`, `save_to` (by default: nothing, or rewrite the original `.rfa` if `path` and `overwrite`), `reload` (yes by default), `overwrite_parameters`. Clear refusal for an in-place or system family (`Family.IsEditable`).
- **`set_type_layers`** (write): `type` (wall, floor, roof, ceiling), `new_name` (duplicates first if given), `layers` (function, material, thickness in mm, core, wrapping), `wrapping`. `Get/SetCompoundStructure`. Text, dimension, line and railing types: the existing `duplicate_family_type` + `set_type_parameters` suffice; actions they do not cover go through `run_modify`.

The body (`body`) rather than a complete JSON description: "any family" fits in no schema, whereas named helpers give the same readability for common cases (a parametric table fits in fifteen lines of `rift_family` calls). This is the decision I am least sure of at this stage; it is taken up again at gate 3.

## End-to-end flow

### Create a family (Heimdall)

1. The user describes the family in the chat. The assistant calls `list_family_templates`, chooses the template.
2. `create_family(..., dry_run=true)`. Server: lint of the `body`, fingerprint. Add-in: arms the guard on the target (group `Agent: create_family <name>`); `NewFamilyDocument` → **owned** document; family transaction with the shipped preprocessor; `body`; flex test; save as **skipped** (dry run), the path is recorded in `files` with `exists`; `LoadFamily(target)` in the group; if `place`, one instance placed; disarming: family document closed without saving, target group **rolled back**.
3. Receipt: family, category, types and parameters, flex result, elements added to the target, file that would be written (and whether it already exists), documents opened then closed again. Nothing remains: no file, no document, no change.
4. If the receipt announces an overwrite: the server asks for agreement (form or `CONFIRM_IN_CHAT`).
5. `create_family(..., dry_run=false)` with the same arguments: same path, but save as to `save_to`, group **assimilated** (one "Undo" entry in the project), history written.

In Loki: step 5 directly, without agreement.

### Edit then reload a family

`edit_family`: `EditFamily(family)` → owned document → `body` → save as if requested → `LoadFamily(target, options)` with overwrite → closed again. In the project, the 20 instances follow; a single "Undo" entry. After the reload, the family is found again by name (the original object is no longer valid).

### System type

`set_type_layers`: `Duplicate` → `GetCompoundStructure` → layers → `SetCompoundStructure`, in the classic modify run. Nothing new in the guard.

### Work in another document

`open_document(path, background=true)` opens without activating. Any write tool that names this document in `expected_document` takes it as its target. `save_document(document=…, save_as=…)` saves it; `close_document` closes it (not the document shown).

## Revit data and parameters

- **Created in the project**: loaded families and their types, instances placed on request, duplicated system types, compound structures.
- **Created outside the project**: `.rfa` files (and `.rvt` through save as) **only** at the paths declared by the request (`save_to`, `writes`, `save_as`).
- **Read**: `Application.FamilyTemplatePath`, list of `.rft` files, `Family.IsEditable`, `FamilyCategory`, `FamilyManager` (parameters, formulas, types), compound structures.
- **No shared parameter or binding** is created by these tools; a shared parameter in a family goes through the existing shared parameter file (`create_shared_parameter` and its `rift_dry_run` pattern).
- **History**: one line per run as today, plus `documents` and `files`. Run log: the `body` is in it, like any script.

## Dependencies and runtime

- Revit 2026 (.NET 8, like the current add-in); no 2027-specific API used. The existing `REVIT2024_OR_GREATER` conditional compilation suffices.
- IronPython 3.4 for the embedded scripts and the `body`; C# (Roslyn) possible for a `body` via `language: csharp` as in `run_modify`.
- No new NuGet or Python package.
- Family templates: those installed with Revit (`FamilyTemplatePath`). Revit 2026 installs only part of the library: a missing template is reported with the list of those that exist.
- Revit behaviours to check first in Revit (gate 4, tracer bullet): `familyDoc.LoadFamily(project)` while a transaction group is open on the project; `SaveAs` of an owned document while the target's group is open; `DocumentCreated` raised by `NewFamilyDocument`; `Close(false)` of a family document during the run. If one fails, the flow moves to a two-stage sequence (family built and saved outside the group, then loaded under the group) — fallback described in gate 3.

## What does not change

The signed pipe and the lease, `expected_document` required, one "Undo" entry per kept change, receipts and history, `run_query` always rolled back, timeouts, rollback of a failed run, the ban on writing to a user document other than the target, the refusal to close the document shown, the pause button and the activity card in Revit. No new dialog box in Revit.

## Appendix — the 30 actions of criterion 5 (to approve)

"Route" column: the planned tool (existing or new), `run_modify` (assistant script with the helpers) or "impossible" with the proposed equivalent.

| # | Modeller action | Route |
|---|---|---|
| 1 | Create a parametric furniture family (W × D × H, material, 3 types) | `create_family` |
| 2 | Create a face-based generic model | `create_family` (face-based template) |
| 3 | Create a lighting family with a light source | `create_family` (shipped preprocessor) |
| 4 | Create a door tag (number, width) | `create_family` (tag template) |
| 5 | Create a generic annotation symbol | `create_family` |
| 6 | Create an A3 title block linked to the sheet parameters | `create_family` (title block template) |
| 7 | Create a parametric detail component | `create_family` |
| 8 | Create a profile (skirting, cornice) | `create_family` (profile template) |
| 9 | Add a parameter and a formula to a loaded family, reload | `edit_family` |
| 10 | Add a type to a loaded family | `edit_family` |
| 11 | Nest a family in another | `edit_family` / `create_family` (load into the owned document) |
| 12 | Save a loaded family to the library (`.rfa`) | `edit_family` with `save_to`, without changes |
| 13 | Load a family from the library | `load_family` (existing) |
| 14 | Create a 5-layer wall type | `set_type_layers` |
| 15 | Create a floor, roof, ceiling type with layers | `set_type_layers` |
| 16 | Create a text type (font, size, transparent background) | `duplicate_family_type` + `set_type_parameters` |
| 17 | Create a dimension type | `duplicate_family_type` + `set_type_parameters` |
| 18 | Create a line style (subcategory, weight, colour, pattern) | `run_modify` |
| 19 | Create a curtain wall type (grid, mullions, panel) | `duplicate_family_type` + `set_type_parameters` |
| 20 | Create a railing type | `duplicate_family_type` + `set_type_parameters`; the rail structure through `run_modify` within the limits of the API |
| 21 | Place walls, floors, doors, windows | `run_modify` |
| 22 | Place dimensions and tags | `run_modify` |
| 23 | Create a plan view, a section, an elevation | `run_modify` |
| 24 | Create a sheet and place views on it | `create_sheet` + `place_view_on_sheet` (existing) |
| 25 | Create a legend view | `run_modify` (duplication of an existing legend: the API does not create an empty legend) |
| 26 | Open another project in the background and create a type in it | `open_document(background)` + targeted write tool |
| 27 | Save under a new name | `save_document(save_as)` |
| 28 | Create an in-place family | impossible through the API → loadable family (`create_family`) |
| 29 | Create a new system family (e.g. a wall family) | impossible → new type in the existing family |
| 30 | Close the document shown | impossible directly → the assistant says so; close another document with `close_document` |
