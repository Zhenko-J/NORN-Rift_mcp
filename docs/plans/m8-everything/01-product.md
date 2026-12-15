# Gate 1 — Product: beyond parity

Date: 2026-11-12. Written after the delivery of M7 and the maintainer's request ("all the batches and beyond").

## The problem, in the user's words

With M7, the assistant does in Revit everything the other MCP servers do, with dry run, receipt and consent. What remains are the things a modeller still does alone, or that no server does:

- "**Show me** section AA": the assistant describes the model but does not see it; nor does it know that a Revit dialog box is waiting for an answer and blocking everything.
- "Does this method **exist in my version** of Revit?": the assistant guesses the API instead of reading it; it cannot read back a spreadsheet of values to import.
- "My office is still on **Revit 2025**": RIFT only builds for 2026.
- "Make the **stairs**, the railing, the shaft, the curtain wall"; "**align**, trim, split, offset, array"; "the view range", "the section box", "the colour legend": the gestures M7 left aside.
- "Prepare the **material takeoff**, the line styles, the units, enable **worksharing** and create the worksets, print": settings, schedules, documents and worksharing.
- "The **circuit** of this panel", "the insulation of this system", "the truss", "the area reinforcement": MEP and structure beyond placement.
- "Fix the **DWG** too": AutoCAD is read-only.
- "What has **changed** since this morning?", "do it on **these three models**": compare two states, work on several documents.
- And, underneath, **reliability**: a long call that cannot be cancelled while one waits for it, a restarted Revit instance that makes the current call fail, a script that defeats the cooperative timeout.

## What will be possible, domain by domain

1. **Reliability** (`reliability`): cancel a running job from the client, find a restarted instance within the same call, read timeouts on the pipe, rate-limited secret rotation, refusal of calls that defeat the cooperative timeout (catastrophic regular expression), tool-by-tool dry-run selftest.
2. **See** (`see`): a view, a sheet or a region rendered as an MCP image in the answer; read a Revit modal dialog box and answer it with the user's consent.
3. **Know** (`know`): `describe_api` (members, overloads, enumeration values of the loaded API), import of parameter values from a CSV or XLSX read by the server, toolsets enabled during the session.
4. **Every year** (`years`): RIFT built for Revit years other than 2026.
5. **Model** (`modelling`): stairs, railings, ramps, openings and shafts, curtain wall grids, mullions and panels, terrain (toposolid), extrusion roof, model lines, reference planes, DirectShape, attach a wall, wall profile.
6. **Edit, annotate, set up views** (`editing_annotation_views`): align, trim/extend, split, offset, array; spot elevations and spot coordinates, revision clouds, detail components, symbols, 2D extents of grids and levels; view range, section box, 3D orientation and camera, dependent views, legend duplication, colour legends.
7. **Settings, schedules, worksharing, documents** (`settings_schedules_worksharing_documents`): key schedules, material takeoffs, sheet lists, calculated fields; line styles and patterns, fill patterns, object styles, units, text and dimension types, global parameters, transfer of standards between documents; enable worksharing, create worksets, reload latest, borrow and relinquish; new document from a template, save as, print.
8. **MEP and structure** (`mep_structure`): circuits, insulation, sizing; trusses, area and path reinforcement, analytical model.
9. **AutoCAD** (`autocad`): kept writes in AutoCAD (today six reads).
10. **Beyond** (`beyond`): snapshots and comparison of two states of the model, one tool run on several documents, and whatever the plan justifies along the way.

And everywhere, what M7 already guarantees: dry run, receipt, a single "Undo" entry, consent before what cannot be undone, paged lists, time budgets.

Correction to M7: gate 1 of M7 said that Revit's API does not create parametric stairs. That is wrong: `StairsEditScope` creates them. Their exclusion was a choice; M8 lifts it (ADR-043).

## Success criteria

| # | Criterion | Measure |
|---|---|---|
| 1 | **Adding a tool edits no shared file.** | The foundation proves it with `list_scope_boxes`: one fragment, one script, one test file, two plan notes, plus the regenerated listings. The domain branches merge without conflicts outside generated listings (regenerated after merge). |
| 2 | **Same guarantees as in M7.** | `registry.validate()` applies ADR-012 and the fragment rules to every M8 tool; `test_m8.py` checks arguments, script or handler, annotations, plan notes; the conventions of the M7 scripts apply to the M8 scripts. |
| 3 | **Each domain delivers what its section promises**, or writes why not (reasoned exclusion, postponement). | `changelog/<domain>.md` and `acceptance/<domain>.md` of each domain. |
| 4 | **Run in Revit before being called accepted.** | `05-acceptance.md` assembled, run on a SANDBOX copy, ticked with date and result. |
| 5 | **Nothing private.** | `tools/check_private_terms.ps1` passes on every branch. |

## The announcement before the feature

RIFT now sees what it does: a view or a sheet comes back as an image in the conversation, and a Revit dialog box no longer blocks the assistant without you knowing. It reads the API of your version of Revit instead of guessing it, imports your spreadsheets of values, and builds for several years of Revit. Stairs, railings, curtain walls, alignments, view ranges, material takeoffs, line styles, worksharing, circuits, trusses, and kept writes in AutoCAD join the gestures already covered — always as a dry run first, with a receipt, an "Undo" entry and your consent before what cannot be undone. And you can ask what has changed since this morning.
