# Field delivery: T6 acceptance — what to play, in order

Single list of the delivery acceptance (final review I4, 2026-12-11). None of this has been played in Revit.
Document: a `SANDBOX` copy of a project designated by the maintainer (Task 6, Steps 0 and 1). Mode asked of the
maintainer; Heimdall by default for the points that involve consent or dry runs. Each point is ticked: passed / failed
(`T-n` in `01-audit.md`) / known limitation (written down).

## 0. Prerequisite

1. `get_context`: active document = the SANDBOX copy, otherwise stop.
2. `uv run --directory server rift-mcp selftest --tools`: each failure becomes a `T-n`.

## 1. M8 acceptance files (`docs/dev/plans/m8-everything/acceptance/`)

Play in this order, all the points of each file:

1. `core.md`
2. `reliability.md` (including §6 mode by the lease holder only, R7; §7 consent before keeping code that deletes,
   R8/ADR-051, cascade cases included; §8 interface, R23/R24)
3. `see.md`
4. `know.md`
5. `modelling.md` (including §10 transaction rolled back by Revit, R12; §11 level elevations and ceiling template,
   R9/R10)
6. `editing_annotation_views.md` (wall dimensions and alignment, R14/R15/R16)
7. `settings_schedules_worksharing_documents.md`: **schedules and `save_document_as` only**

## 2. Families (`docs/dev/plans/family-authoring/05-acceptance.md`)

1. A round trip `create_family` → `edit_family` (parametric table, `save_to` to a temporary folder).
2. Section "To replay after ADR-050": the **11** points, in order. Risky points: 3 (`SaveAs` to the transit folder
   while the target's group is open), 8 (`LoadFamily` that returns `null` on an `edit_family` without change: note
   what Revit returns and decide), 9 (`e.PathName` of `DocumentSavingAs` = transit path),
   10 (`written: false` visible, nothing says "saved").
3. Section "To replay after fixes R12, R18, R20": the **6** points (`flex` preprocessor against the guard's
   `FailuresProcessing` event: point 2).

## 3. Heimdall script policy (F1, fail-closed, final review I1)

1. A few ordinary scripts in Heimdall (`run_query`, `run_modify`) and family bodies: `with` blocks, classes with
   `__init__`, f-strings, comprehensions. Expected: they compile and run as before.
2. A `create_family` body with a deliberate syntax error (`x = (`): expected a `SyntaxError` with its line,
   not "the policy could not analyse this script".
3. A constant string containing `__` (e.g. `"____"`): expected a readable `PolicyError` (known limitation,
   ADR-048 §2).

## 4. Template audit

1. `audit_template` on the copy: expected documents p1 to p6 and `00_TOUT` in the response, no error.
2. `audit_template_write` to a temporary folder: expected files written to that folder only.

## 5. Audit doubts "to check in acceptance" (`01-audit.md`), R6 first

| id | to do | expected |
|---|---|---|
| R6 | `run_modify` (dry run, then kept) where a **function** opens a `Transaction` without closing it; then a script that opens a transaction and exceeds the timeout (short `timeout_s`, loop) | the run fails cleanly, the group is rolled back, **no transaction remains open** in the document (a following `run_query` works, Revit reports nothing, the undo stack has no orphan entry). Otherwise: blocker `T-n` |
| R13 | `copy_elements_between` of a wall to another level, wall with base offset and top constraint on a level | wall copied with the same height, offset and top constraint consistent with the target level; no zero or negative height |
| R17 | `set_temporary_view_mode` in dry run (Heimdall) on the active view | the view no longer has a temporary mode after the dry run |
| R21 | family body with `F.ref_plane(..., reference=)` `strong`, `weak`, `none`, then `left`, `front`, `bottom` | Properties of each plane in Revit (French install): « Est une référence » = Forte, Faible, Pas une référence, Gauche, Avant, Bas (`REFERENCE` table of `_family.py` correct) |
| R22 | `F.blend` (base and top drawn in the same sketch plane `ref_level`, `height_mm` given) | blend created, height correct; otherwise note the `NewBlend` exception |
| R32 | `edit_wall_profile` on a wall whose location line is not the wall centerline (finish face: exterior) | profile applied, wall intact; no "outside the sketch plane" error |
| R33 | `edit_slab_shape` on a sloped or offset floor, points without explicit Z | points added at the expected elevation, not all at the box's `Max.Z` |
| R34 | `edit_toposolid` in Revit 2026: excavation (`ExcavateBy`, `RemoveExcavationBy`) and subdivision | the members exist (no `AttributeError`); subdivision created in the expected order |
| R40 | `place_view_on_sheet` of a schedule at a given point | note whether the point is the top-left corner or the center; the receipt and the description must tell the truth |
| R42 | `reshape_elements` scaling of an image | the image keeps its center (or note the real fixed point) |
| R45 | `set_3d_view` `lock: true` on an already locked 3D view | no exception, consistent receipt |
| R47 | `F.sweep` with a profile drawn in the path plane | sweep created; otherwise note the message and the expected plane |
| R49 | `edit_family` on an `.rfa` with `path` = `save_to` = its own path, `overwrite`, kept | the source file is replaced once, after the family document is closed (ADR-050), without lock error |
| R55 | family body `F.box` locked, template without a "Niveau de référence" plan view (French install) | box locked in an elevation as fallback, flex `ok` |
| R62 | open then close the Status window and the history several times, change the opacity | no visible leak (opacity always applied, no warning in the log), no exception |
| R63 | click in the opacity menu, then Esc | the click does not move the window; Esc closes the menu, not the window |
| R64 | `pause` / `resume` from the RIFT panel (WPF click) | the ribbon button follows the state, no "outside API context" exception in the log |

## 6. After the acceptance

M8's `00-status.md`: slice 11, what is played; `01-audit.md`: each doubt moves to "checked" or becomes a
`T-n`. Blocker or "to fix" `T-n` go through the Task 4 loop, then the point is replayed.
