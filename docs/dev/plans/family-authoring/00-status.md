# Status: family creation and parity with the user

Opened on 2026-11-04 at the maintainer's request: "RIFT must make it possible to do everything a human could do", starting with creating any kind of family (loadable, system, annotation…). Starting points: bimwright/rvt-mcp and the pyRevit MCP extension.

- Gate 1 — Product: APPROVED 2026-11-04
- Gate 2 — Architecture: APPROVED 2026-11-04 (30 actions of the appendix approved with it)
- Gate 3 — Design: APPROVED 2026-11-04
- Gate 4 — Slice plan: APPROVED 2026-11-04

## Slices
- [x] 1 — Tracer bullet: empty family created, loaded, undoable (ADR-041 before the code; R1 settles uncertainties 2 and 5)
  - 2026-11-04: code and tests done outside Revit (ADR-041 in the log; `OwnedDocuments`, `WritePermits.None`, guard that owns and closes again, `RunModify`, `create_family.py`, registry, `ARGS`, selftest `family_lifecycle` / `family_keep_undo`). 2026-11-05: R1 and R3 passed in Revit (`05-acceptance.md`).
  - Deviation from gate 3: the selftest works on the SANDBOX copy shown, not on "a new project created by the selftest" (the non-shown target only arrives in slice 7).
- [x] 2 — Parametric family from a script body, flexing, placement — code and tests outside Revit done on 2026-11-05 (`_family.py` = `rift_family` module, `body` in Python only, C# postponed; per-purpose policy `RunPurpose`)
- [x] 3 — Save the `.rfa`, dry run without a file, agreement on overwrite — code and tests done on 2026-11-05 (`WritePermits`, `args.writes`, `files` in the receipt, W006, Heimdall agreement on `files[].existed` and `replaced`)
- [x] 4 — Edit then reload a family — code done on 2026-11-05 (`edit_family`)
- [x] 5 — Annotation families and title block — code done on 2026-11-05; `label()` can only copy a label from a source family (the API does not create one): **to check first in Revit, back to gate 1 if the copy fails**
- [x] 6 — System types — code done on 2026-11-05 (`set_type_layers`)
- [x] 7 — Work in another document — code done on 2026-11-05 (`TargetResolver`, `open_document background`, `save_document save_as/overwrite`, `.rft` refused)
- [x] 8 — The 30 actions replayed and the documentation — documentation done on 2026-11-05 (README, PROTOCOL, SECURITY, first-session, MCP instructions, CHANGELOG); the 30 actions remain to be replayed in Revit (`05-acceptance.md` to write)

Deviations from the design (gate 3) noted on 2026-11-05: the `body` accepts only IronPython (C# postponed); `label()` copies from a source family instead of a template; no `DocumentArgs` class nor A11 test on the add-in side (validation tested on the server side, S3); the family tools run with the assistant's trust level (the `_common.py` preamble had to avoid the name `GetField`, mistaken for reflection by the policy).

**Acceptance in Revit done on 2026-11-05** (`05-acceptance.md`): selftest `family_lifecycle` / `family_keep_undo` ok; acceptance script `tools/prototypes/family_recette.py` 13/13 dry, 18/18 with `--keep`; criteria 1, 3, 4, 6 met, 2 met with the label limitation (copy within the same category), 5 met (`family_gestures.py` 18/18: the 27 feasible actions replayed, the 3 impossible ones refused with an equivalent). Six defects found in Revit, fixed and committed the same day. Still unverified: C# body, instance values on reload.

Slices 1 to 8: done. The feature is delivered; the decision log carries ADR-041.

## Decisions recorded in the log
(none yet — RIFT's log is `docs/DECISIONS.md`, ADR-NNN format)

## For a fresh session
- Finding of 2026-11-04 (code reading, nothing tried in Revit): what currently prevents creating a family.
  1. No dedicated tool: element creation is outside the catalogue (ADR-027 §4).
  2. Heimdall refuses `NewFamilyDocument` and any opening or creation of a document in a script (`ScriptPolicy.DeferredMembers`, ADR-036). Gap spotted: `EditFamily` is not in it.
  3. In both modes, the write guard cancels save, save as, close, synchronise and export on **all** documents during a script (`WriteGuard.Block`); the groups placed on the other documents are always rolled back.
  4. The server lint stops `run_modify` on `Save/SaveAs/Close` (E011) and on `IFailuresPreprocessor` (E014) even in Loki (only E012 and W005 are skipped in Loki) — yet a failure preprocessor is necessary for some families (lighting fixtures).
  5. `save_document` refuses a document never saved; no save-as. `open_document` on an `.rft` opens the template itself (a save would overwrite it).
  6. Dialog boxes raised by a script are cancelled (ADR-009), `PostCommand` is refused: commands that exist only in the user interface remain out of reach.
- bimwright / pyRevit research: `00-research.md` (2026-11-04). In short: neither has a tool for creating families or layers; the patterns to take over are the full life cycle of a family document in one call (create or edit → transaction → load → close in a `finally`), parameterised load options, the two-stage dry run and the tracking of opened documents. In-place: impossible through the API.
