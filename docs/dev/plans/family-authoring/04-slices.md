# Slices: family creation and parity with the user

Rules common to every slice:
- The slice's tests are written first and fail on the previous code; then the code; then `dotnet build addin/rift.sln -c "Release R26"`, `dotnet test addin/tests/Rift.Tests`, `uv run --directory server --extra dev pytest -q`, `rift-mcp tools|schemas|permissions --check`, ruff, private terms check.
- Acceptance in Revit is done on a **new project created by the selftest** or on a document the user designates; never by closing a user document or Revit. When the user announces they need Revit, every call stops.
- A slice is ticked in `00-status.md` with what was checked in Revit and what was not.
- `CHANGELOG.md` (Unreleased section) follows each slice; one commit per slice, at the user's request.

## Slice 1 — tracer bullet: an empty family created, loaded, undoable

**Before the code**: ADR-041 in `docs/DECISIONS.md` (documents owned by the run, agreement on overwrite, creation members allowed in a modify run, non-shown target; amends ADR-027 §4, ADR-031 §4, ADR-036 §2, F-R14).

**End to end**: `create_family(template, name)` in the chat → server (registry, `ARGS`, schema) → add-in (`TypedToolOp` → `RunModify`) → `create_family.py` creates the family from the template, gives it a type, loads it into the project → the guard tracks the family document and closes it again → receipt with `documents` → dry run then keep in Heimdall.

**Stubbed**: no `body` (refused with "not available yet"), no `save_to` (`WritePermits.None`), no geometry, no flexing, no placement. `OwnedDocuments` complete except `DecideSaveAs` (always `NotPermitted`).

**What becomes true**: a run that created a document and closed it again is kept; an "Undo" entry removes the family; a dry run leaves neither family nor open document.

**Tests**: A2 (closing part), A3, A5, A6, A9 (for `create_family` only), S6 (for `create_family` only); in Revit **R1** (selftest check `family_lifecycle`: `DocumentCreated` raised, `LoadFamily` under an open group, `Close(false)` on disarming) and **R3**. R1 settles uncertain decisions 2 and 5: if `LoadFamily` under a group fails, the two-stage fallback is designed here, before slice 2.

## Slice 2 — a parametric family described by a script body

**What becomes true**: `create_family(..., body)` builds a parametric 3D family (reference planes, parameters, formulas, types, driving dimensions, box, extrusion, sweep, revolution, subcategories, materials); the flex test goes through all types; `place` places an instance to check; `body` in C# possible. The body is compiled with the assistant's trust level and `RunPurpose.Modify`: in Heimdall, document creation is allowed in it, `OpenAndActivateDocument` and `PostCommand` are not.

**Tests**: A8, A10 (except `save_as`), A9 complete for `create_family`, `list_family_templates` (A9, S6); in Revit: criterion 1 of gate 1 on one of the three pieces of furniture (dimensions within 1 mm, flexing without warnings).

## Slice 3 — save the family and overwrite nothing without agreement

**What becomes true**: `save_to` writes the `.rfa` (folder or path); in a dry run nothing is written and the receipt says which file would be and whether it exists; in Heimdall, overwriting a file or replacing a loaded family asks for agreement in the chat; `run_modify` accepts `writes`; the lint turns `SaveAs` / `Close` into a warning.

**Tests**: A1, A2 complete, A7, A10 (`save_as`), S1, S2, S4, S5; in Revit **R2** (folder, open documents and undo stack identical before / after a dry run); criterion 1 complete (three pieces of furniture, three types each) and criterion 6 for creation.

## Slice 4 — edit then reload a family

**What becomes true**: `edit_family` opens a project family or a library `.rfa`, applies the body, saves if requested, reloads; the instances follow; in-place or system family refused with the equivalent; nested families (load a family into the owned document); action 12 (save a loaded family to the library).

**Tests**: A9 and S6 for `edit_family`; refusal test for in-place / system (fake `IsEditable`); in Revit: criterion 4 (20 instances, instance values kept, a single "Undo" entry) and criterion 6 for editing.

## Slice 5 — annotation families, title block

**First action of the slice**: check in Revit whether a label linked to a parameter can be created, or copied from an existing family then linked to another parameter (uncertain decision 1). If neither is possible: **stop, back to gate 1** to reword criterion 2, before writing the rest of the slice.

**What becomes true**: `detail_lines`, `filled_region`, `text`, `label` in 2D families; door tag, generic annotation symbol, detail component, profile, A3 title block.

**Tests**: A10 for the 2D helpers; in Revit: criterion 2 (correct values shown once placed), actions 4 to 8.

## Slice 6 — system types

**What becomes true**: `set_type_layers` for walls, floors, roofs, ceilings (layers, functions, materials, thicknesses, core, wrapping); text, dimension, curtain wall and railing types through the existing tools, and the actions these do not cover documented for `run_modify`.

**Tests**: A9 and S6 for `set_type_layers`; argument tests (unknown function, zero thickness, no core layer); in Revit: criterion 3 (zero deviation in "Modifier l'assemblage", French install; "Edit Assembly"), actions 14 to 20.

## Slice 7 — work in another document

**What becomes true**: `expected_document` can name an open document that is not shown; `open_document(background=true)`; `save_document(save_as, overwrite)` (save as, including a document never saved; agreement in Heimdall to overwrite); an `.rft` passed to `open_document` is refused with the advice to use `create_family`; the tools that work in the view refuse a non-shown target.

**Tests**: A4, A11, S3, refusal tests of the view tools; in Revit: actions 26 and 27.

## Slice 8 — the 30 actions and the documentation

**What becomes true**: MCP instructions and `agents/first-session.md` (when to use each tool, impossibilities and equivalents), `docs/PROTOCOL.md` (`args.writes`, `documents`, `files`), regenerated README, `SECURITY.md` (owned documents, declared write paths), `CHANGELOG.md`.

**Tests**: in Revit, the list of 30 actions replayed by the assistant (criterion 5): each done without any manual action, or refused with the explanation and the equivalent; criterion 6 replayed on all the scenarios of slices 2 to 7. Result recorded in `docs/dev/plans/family-authoring/05-acceptance.md`.

## Out of scope

- In-place families and masses, new system families, closing the document shown: impossible through the API, refused with the equivalent (gate 1).
- A complete JSON description of families (uncertain decision 3): considered only if slice 2 shows script bodies that are too long or fragile; it would be a separate feature.
- Third-party extensions (Dynamo, other add-ins), commands that exist only in the user interface (`PostCommand` remains refused in Heimdall).
- AutoCAD: nothing changes on the AutoCAD side.
- Revit 2027 and versions earlier than 2026: not tested here.
