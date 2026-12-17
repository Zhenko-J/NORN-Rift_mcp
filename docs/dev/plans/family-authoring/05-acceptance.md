# Acceptance in Revit — family creation (2026-11-05)

Revit 2026.3 (build 26.3.0.37), add-in `1.0.0+dcde3e9` then server fixes of the same day, Heimdall mode, document: a disposable copy of the default French template (`RIFT_SANDBOX_family.rte`, never saved). Scripts: `rift-mcp selftest --write --keep --pid <pid>` and `tools/prototypes/family_recette.py` (dry, then `--keep`), pinned to the acceptance Revit (`RIFT_PID`). Nothing was done in a user document.

## Result per gate 1 criterion

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | A parametric family in one request | **OK** | `create_family` "Metric Furniture" + `rift_family` body (18 reference planes, 7 parameters, 10 labelled dimensions including 2 EQ, 2 subcategories, top + 4 legs as locked boxes), 3 types (1600x800, 1200x600, 2000x900) all flexed `ok`; placed instance measured at exactly **1600 × 800 × 750 mm**; after `--keep`: `.rfa` written to the declared path, family in the project, 1 instance; 1200x600 placed measures 1200 × 600 × 720. Only one piece of furniture out of the three planned (the other two follow the same route). |
| 2 | Annotation families | **OK, with a limitation** | Generic annotation symbol (detail lines + text) created and placed; door tag created from "Metric Door Tag" with a **label copied** from the library's "Etiquette de porte" (French install), placed; A3 title block created (frame, title block, text). Limitation confirmed (uncertain decision 1): the API does not create a label and neither reads nor changes the parameter it shows; `F.label()` copies it from a family **of the same category** (door → door, title block → title block: tested) and refuses clearly without a source or across categories. The values shown were not checked on screen. |
| 3 | System types | **OK** | Wall "Ext. Voile BA 20" (French install) duplicated into 5 layers (finish 15, substrate 20, **structure 200 core**, insulation 100, finish 15: 350 mm, opening wrapping ExteriorAndInterior, ends Exterior), validated by `CompoundStructure.IsValid`, kept and read back: exact thicknesses. Floor duplicated into 2 layers (270 mm). Text and dimension types not replayed (existing tools). |
| 4 | Edit then reload | **OK** | Table kept, placed 20 more times (21 instances), `edit_family` adds "Shelf" (yes/no), "Shelf height", two planes, a dimension, a shelf associated with "Visible", changes "Top thickness" to 40; flex `ok`, reload: **21 instances before and after**, 3 types kept, one "Agent: edit_family" entry. Keeping of instance values was not checked (no instance parameter in the scenario). |
| 5 | The 30 actions | **OK** | Replayed by `family_recette.py`: 1, 4, 5, 6, 9, 10, 14, 15; by `family_gestures.py` (18/18, dry runs except 26-27): 2, 3, 7, 8, 11, 12, 16–23, 25, 26, 27; existing and already in M3 acceptance: 13, 24; 28, 29, 30: refusal with equivalent, written in the MCP instructions and `first-session.md`. Details below. |
| 6 | Nothing is lost or overwritten | **OK** | Dry run of `create_family` with `save_to`: number of families and documents identical before/after, folder empty, receipt `file.written: false`, family document `closed: true`. After `--keep`: a single file, the one announced. Undo stack not read (no API): the selftest `family_keep_undo` confirms one "Agent: create_family" entry. |

## Actions 2, 3, 7, 8, 11, 12, 16–23, 25–27 (`tools/prototypes/family_gestures.py`, 2026-11-05)

| # | Action | Result |
|---|---|---|
| 2 | Face-based generic model | created from "Metric Generic Model face based", locked box, flexed ok |
| 3 | Lighting fixture with light source | created from "Metric Lighting Fixture", flexed, placed (bounding box enlarged by the template's light source) |
| 7 | Parametric detail component | "Metric Detail Item": parameter, reference plane, labelled dimension, detail lines, region; placed in the view |
| 8 | Profile | "Metric Profile": closed loop of detail lines, flexed |
| 11 | Nest a family | `F.nest` loads the acceptance run's table `.rfa` into a new family and places it; placed in the project: 1600 × 800 × 750 |
| 12 | Save a loaded family to the library | `edit_family` without a body, `save_to` folder, `reload: false`: file announced `<folder>\<family>.rfa` |
| 16 | Text type | `duplicate_family_type` on "Note textuelle 1" (French install) |
| 17 | Dimension type | `duplicate_family_type` by id (three types share the name "Linear Dimension Style": RIFT asks for the id; the first id is an internal Revit style, copied as is) |
| 18 | Line style | `run_modify`: subcategory of Lines, weight 5, colour, pattern |
| 19 | Curtain wall type | `duplicate_family_type` on "1m x 2m" |
| 20 | Railing type | `duplicate_family_type` on "Type Bateau" (French install) |
| 21 | Walls, floor, door | `run_modify`: 4 walls, 1 floor, 1 door in a wall |
| 22 | Dimensions and tags | `run_modify`: dimension between the faces of a wall (5000 mm read), door tagged with `F.tag` (text "1") |
| 23 | Plan, section, elevation | `run_modify`: `ViewPlan.Create`, `ViewSection.CreateSection`, `ElevationMarker` |
| 25 | Legend view | written refusal: the API does not create an empty legend and the document has none to duplicate |
| 26 | Other project in the background | `open_document background` on a second SANDBOX copy, then `duplicate_family_type` with `expected_document` = this non-shown document |
| 27 | Save as | `save_document save_as` on this document (file written), then `close_document` after the Heimdall agreement |

## Selftest checks

`family_lifecycle` ok ("family created, loaded and rolled back; 1 family document(s) closed"), `family_keep_undo` ok, `kept_change` ok, `dry_run_*` ok. Reads answered `MODE_CHANGED` as long as the selftest declared no mode while the add-in held one (chosen by the current MCP session): fixed the same day, the selftest follows the mode held.

## Uncertain decisions of gate 3, decided

1. **Labels**: copy from a source family of the same category; no creation, no reading of the parameter shown. Criterion 2 met, no return to gate 1.
2. **`LoadFamily` under the open group**: works (R1), no two-stage fallback.
3. **Body as a script**: a complete parametric table fits in 32 lines of `rift_family` calls; no JSON description needed.
4. **Raw `SaveAs` in a dry run**: not exercised (the tools go through `rift_family.save_as`).
5. **Tracking of owned documents**: `DocumentCreated` is indeed raised; `EditFamily` gives a document with an empty title, tracked and closed again all the same.
6. **Non-shown target**: not exercised in Revit.
7. **Preprocessor**: the guard (`FailuresProcessing`) was enough; no flexing raised a warning.

## Defects found in Revit and fixed the same day

- Comparing a closed document raises an exception (`Document.Equals`): the guard marks an owned document as closed before closing it and compares without error.
- `op: compile` compiled with the "query" purpose and refused `NewFamilyDocument` for `run_modify`: it now follows `args.mode`.
- 2D families draw in a `DrawingSheet` view; a reference plane created in the transaction has no geometric reference before regeneration; `OpeningWrappingCondition.ExteriorAndInterior`; `CompoundStructure.IsValid` returns a triple in IronPython; a title block is placed by creating a sheet.
- `call_typed` lost `outcome` when `save_to` was missing (shadowed variable); the selftest read `documents` at the wrong level; reloading a model family through `edit_family` asked for an overwrite agreement.

## Not verified

The C# body, instance values kept on reload, and the on-screen appearance of the families (checks by measurements and receipts only).

## To replay after ADR-050 (field-delivery audit R2, R3, R19, R48, R54; acceptance T6)

Code and tests outside Revit on 2026-12-11; none of this has been run in Revit.

1. `create_family` with `save_to` to a temporary folder, kept: the `.rfa` appears at `save_to` only after the choice to keep; `files[0].written` true; the `%TEMP%\RIFT\stage\<run>` folder has disappeared.
2. Same call with a `body` that raises after `save_as`, then with a Discard (`ask` policy): `save_to` absent (or, with `overwrite` on an existing file, unchanged byte for byte); `files[0].written` false; staging folder deleted.
3. `SaveAs` of an owned document to a staging path while the target's group is open: accepted by Revit; document title afterwards = staging file name (with or without `.rfa` depending on Explorer).
4. `create_family` without `save_to` in a project that already contains a "Family1" family: the new family is loaded under `name`, "Family1" is intact; same name in the dry run and in the run.
5. `run_modify` that calls `rift_family.save_as` to an existing file in `writes` in a dry run: the receipt carries `files[].existed: true` and Heimdall asks for agreement when keeping.
6. `run_modify` that calls `fdoc.SaveAs(path_from_writes)` directly, run kept: cancelled (`blocked: save_as`, note `save_as_not_staged`), nothing written.
7. `edit_family` on an `.rfa` (`path`, `overwrite`, `body`): the source file is replaced only if the run is kept (move after the document is closed).
8. `edit_family` of a model family **without any change** (no `body`): if Revit returns `null` from `LoadFamily` for an identical family, `rift_family.load` now raises ("did not reload") instead of returning the old family. Note what Revit returns; if it is `null`, decide between accepting this refusal or recognising the "nothing to reload" case.
9. `DocumentSavingAs`: `e.PathName` equal, after `Path.GetFullPath`, to the staging path passed to `SaveAs` (otherwise the guard blocks: `blocked: save_as` without the `save_as_not_staged` note). Also try a `%TEMP%` as an 8.3 short path if the machine has one.
10. Kept run whose move fails (read-only target, or open in another application): the client sees `outcome: committed`, `files[].written: false` and `guard_notes: [file_move_failed]`; check that the assistant and the activity card do not say "saved" and that the family is indeed loaded in the model.
11. Two `rift_family.save_as` to the same target in the same run: the second replaces the staging file, a single file arrives at the target.

## To replay after fixes R12, R18, R20 (field-delivery audit, 2026-12-11; acceptance T6)

Code and tests outside Revit (`ScriptTransactionTests`); none of this has been run in Revit.

1. **R12** `create_family` with a `body` that sets an impossible constraint in the build transaction (two contradictory locked dimensions): error "Revit rolled back the transaction 'rift: create_family: build' in the family"; no file staged, nothing loaded.
2. **R18** family with two types, one of which violates a constraint (e.g. "Width" = 100 whereas two locked planes impose 300): `flex` returns `ok` for the sound type and Revit's message for the other; `create_family` fails with "the family does not flex: …". Check in the receipt that the guard **did not** mark `failure_rolled_back` or `failures: true` because of the flexing (hypothesis: a preprocessor that returns `ProceedWithRollBack` with `SetClearAfterRollback(true)` stops processing before the `FailuresProcessing` event); otherwise note it (no consequence for the family tools, which fail anyway, but a `run_modify` script that calls `F.flex` then continues would end in `revit_failure`).
3. **R18** after flexing, the family's current type is the previous one (group rolled back), no entry remains in the family document, no error dialog appeared (`dialogs` empty).
4. **R18** a `body` that calls `F.flex(fdoc)` (inside the build transaction): refusal "call it outside a transaction" — check that `Document.IsModifiable` is true at that moment.
5. **R20** `F.visibility(fdoc, solid, plan=False, coarse=False, when_cut=False)` on an extrusion of a furniture family: the element's "Visibilité/Graphismes" dialog (French install; "Visibility/Graphics") matches (Plan/RCP unchecked, Coarse unchecked, "Lorsque coupé en plan/RCP" unchecked). On a non-cuttable category, note whether `IsShownInPlanRCPCut = False` is accepted or raises.
6. **R20** `F.visibility(fdoc, symbolic_line, fine=False)`: accepted with the `ViewSpecific` type (otherwise `ArgumentException` "not valid for symbolic curves": try `Model` and fix `_view_specific`); "Uniquement si l'occurrence est coupée" (French install) stays unchecked by default; `only_when_cut=True` checks it.
