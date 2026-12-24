# field-delivery — current status

Updated on 2026-12-14. Branch `field-delivery` (nothing pushed). Add-in installed and played: `1.1.0+fb25d22` (commit `b411b1e`, all fixes T-5 to T-16 replayed in Revit on 2026-12-14) (Revit 2026.3, Loki mode, blank acceptance project). The fixes after `90e878c` (T-5, T-7, T-8, T-10, T-11, T-12, T-14, T-15, T-16) are merged (`c6e5f3f`) and **replayed in Revit 2026.3 on add-in `fb25d22`** (see the table below).

## T6 acceptance — played in Revit 2026.3 on 2026-12-14

| Point | Result | Remark |
|---|---|---|
| T-6 stairs, wall profile | passed | `EditScope.Commit` returns `void` in 2026; fixed `2e725d8` |
| §10.2 impossible stairs | inconclusive | Revit only emits warnings, carried into `failure_messages` |
| §10.3 self-intersecting profile | passed with reservation | cleanly cancelled; generic message fixed (T-12, replayed) |
| T-9 dimensioning | passed | stacked wall and curtain wall refused up front; `create_dimension` returns the values |
| `save_document_as`, `audit_template(_write)` | passed | six files written in the requested folder only |
| R6 transaction left open, loop | passed | `rolled_back` / cooperative `TIMEOUT`, document intact |
| ADR-050 points 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 | passed | |
| ADR-050 point 11 | passed after fix | failure played (`Saving failed.`, T-16), then replayed successfully |
| R12, R18 (points 2-4), R20 (point 5) | passed | readable refusals, `flex` does not mark the run as failed |
| R21 plane roles | passed after fix | values shifted by one step (T-14), replayed |
| R22 `F.blend` | passed after fix | `code 1` for any shape (T-15), replayed |
| T-5 `describe_api` | passed | `DimensionStyleType.Aligned`: suggests Linear, Angular, Radial |
| T-7 `create_assembly` | passed | the warning cites the real type (4483) |
| T-8 `extend_to` of a joined end | passed | warning "end joined to wall … Revit kept it on the join" |
| T-10 `set_view_crop_shape` | passed | inactive crop activated, `crop_activated: true`, shape set |
| T-11 `place_view_on_sheet` | passed | `anchor`: `center` for a view, `top_left` for a schedule; positions read back (200, 150 and 50, 250) |
| T-12 self-intersecting profile | passed | message with Revit's text ("Lines cannot intersect each other"); wall intact (18 m²) |
| T-14 plane roles | passed | `Is Reference` read back: strong, weak, none as expected |
| T-15 `F.blend` | passed | square to small square (500×500×600) and triangle (500×400×400) |
| T-16 double `save_as` | passed | a single file reaches the target, transit folder empty |
| Heimdall script policy §3 | passed | ordinary scripts; `SyntaxError` with its line; `"____"` refused readably. `import clr` is refused in Heimdall (E012): import from `Autodesk.Revit.DB` |
| R17 temporary mode in dry run | passed | `reveal_hidden`; `temporary_properties` not played (requires a view template) |
| R8 / ADR-051: consent before deletion by script (§7 points 1 and 4) | passed | dry run `deleted: 2`; kept: `CONFIRM_IN_CHAT` with the right ids; deleted after consent; `edit_wall_profile` kept without a question |
| R33 slab shape, R34 toposolid | passed | distinct offsets per point; subdivision, excavation, excavation removal |
| R47 sweep, R49 source overwrite, R55 `box` locks | passed | |

## Still to play

- R20 point 6 (symbolic line), R42 (image), remaining doubts of the `01-audit.md` table.
- R8 §7 points 2 (frozen command that deletes), 3 (curtain wall) and 5 (Loki); R17 `temporary_properties`.
- User's manual points: reliability §8 (R23/R24), R62 to R64, dialog boxes 10 to 15, `rift-mcp selftest --tools` without a connected Claude session.

## Still to do before delivery

1. Done on 2026-12-14: add-in reinstalled and fixes replayed in Revit.
2. Full pass done on 2026-12-14 after merge, with no other load: `Rift.Tests` 4044 passed, `pytest` 894 passed, `ruff`, `--check` listings and `Release R26` build without warnings. To be redone after any new fix.
3. T7: PR `field-delivery` → `main` in 1.1.0, `Release R26`, `addin/dist/2026` rebuilt (user's consent before push and merge).
4. T14: installer built from the branch of the installation repository, installed with Revit closed, junctions checked.
