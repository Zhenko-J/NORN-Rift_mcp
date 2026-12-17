# Gate 1 — Product: everything a human does in Revit, through the assistant, with RIFT's guard rails

Date: 2026-11-05. Written after the notes of the four experts (`experts/`).

## The problem, in the user's words

A BIM modeller working with an assistant in Revit asks it for simple things: "create levels R+1 to R+3 every 3 m", "draw the four walls of the stair core", "put a room in every space on the ground floor and tag them", "dimension the facades", "make section AA and place it on sheet A101", "does this column go through a shaft?", "which walls are on the wrong workset?", "give me the concrete quantities per level". Today RIFT can manage the template, the families and the types, but for everything that is *modelling and documenting a project*, the assistant has to write a script every time: slower, more fragile, with no guarantee of the same result from one run to the next, and with a less readable receipt. The other Revit assistants (BIMWright's in particular) already have a ready-made tool for each of these actions, but without a dry run, without approval before deleting or overwriting, and without a log.

The user wants RIFT to do **everything these assistants do, and everything a human does in Revit**, better: each action is a named tool, with clear arguments in millimetres, a dry run that says what will change, a receipt, a single "Undo" entry, and never an irreversible action without their approval.

## What will be possible, action by action

1. **Model**: levels, grids, walls (straight or curved, structural or not), floors, ceilings, roofs, doors, windows, furniture and any component placed on a point, a host or in a view; move, rotate, copy, mirror, pin; join; change the type; group; assign a phase or a workset; hide or isolate in a view.
2. **Rooms and areas**: list, create (at a point or automatically in every closed space of a level), draw separators, read boundaries, doors and windows, finishes; areas.
3. **Annotate**: tag an element or a whole category in a view, place text, create dimensions (aligned, linear, angular, radial), draw detail lines and regions, manage keynotes, find empty tags and undimensioned elements.
4. **Measure**: bounding box, centre, areas, volumes, distance between two elements, what lies within a volume, overlaps and clashes between two categories, a ray cast.
5. **Organise**: worksets, phases, groups, assemblies, saved selections, current selection, revisions, project information, project base point and survey point, model statistics.
6. **Document**: create views (plan, ceiling, section, elevation, drafting, 3D) and legends, set scale, crop, phase, detail level; duplicate a sheet, read and arrange the layout, sheet sets, print and export setups, view name analysis.
7. **Materials**: identity, colour, patterns, thermal and structural assets, quantities per material.
8. **Read an element**: its relationships (host, group, view, joins, tags, dimensions, schedules), a family audit, the formulas and elements of a schedule.
9. **Exchange**: DWF, DGN, FBX exports, CSV/JSON of parameters, shared parameter file; import or link a DWG; link, reload, unload a Revit model; acquire the coordinates of a link; recent files.
10. **Structure**: columns, beams, foundations, rebar, loads, framing joins.
11. **MEP and electrical**: systems, connectors, disconnections, ducts, pipes, cable trays, conduits, fittings, connections, classification, electrical panels.
12. **Analyses and guided procedures**: BIMWright's seven composite procedures (clash review, data round trip, name normalisation, room documentation, sheet set, quantity take-off, view cleanup) become guided procedures in which each step stays visible and undoable.
13. **And across all tools**: long lists are read page by page; costly surveys have a time budget and say what they did not check; tools that overwrite something declare it; a creation by the hundreds asks for approval.

What RIFT will clearly refuse, with the equivalent: parametric stairs, design options, in-place families, masses, empty legend (the Revit API does not create them), publishing coordinates to a linked file (writes a user file outside any undo), a dialog in Revit, BIMWright's own office profiles and usage telemetry.

> Corrected on 2026-11-12 by ADR-043: parametric stairs **can be created** through the API (`StairsEditScope`); leaving them out of M7 was a choice, lifted in M8 (`docs/dev/plans/m8-everything/`).

## Success criteria (measurable, on a disposable copy of a template)

| # | Criterion | Measure |
|---|---|---|
| 1 | **Coverage**: each of the 154 uncovered BIMWright tools has a written outcome: a RIFT tool (new or extended), a guided procedure, or a justified exclusion. | The generated registry proves it: every BIMWright tool is cited by a tool, a prompt or the exclusion list; a mechanical check verifies it in continuous integration. |
| 2 | **Model a project better than by hand**: a test project (2 levels, 4 grids, 4 walls, 1 floor, 1 ceiling, 2 doors, 1 window, 3 tagged rooms, facade dimensions, 1 section, 1 sheet with 2 views and a schedule, 1 revision, 1 group, 1 saved selection) is produced in one pass. | Each dimension read back within ±0.5 mm, each area within ±0.01 m²; no Revit warning added; one "Undo" entry per action; the dry pass leaves nothing; the real pass takes less than 5 minutes. |
| 3 | **Measure correctly**: distance, box, centre, areas and volumes of the test project's elements; a clash between two crossing walls is found, and so is its absence after a move. | Values equal to the expected formulas (mm, m², m³); the clash is reported with both ids and the shared volume. |
| 4 | **Nothing irreversible without approval**: unloading a link, creating more than 1,000 elements at once, overwriting a file, deleting anything. | In Heimdall mode, each of these cases answers with a question in the chat; in Loki, none. |
| 5 | **Readable page by page**: every long list returns its total, its page and the next page; a clash survey with a short budget says "partial" and what remains. | Two consecutive pages do not overlap and cover everything; `coverage: partial` appears with a one-second budget on a large model. |
| 6 | **Same quality as the existing tools**: each new tool has its arguments described, is annotated read/write/overwrite, compiles and is checked by the same tests as the current 106 tools. | Build, unit tests and generated listings green; no private name in the repository. |

Criteria 2 to 5 are run in Revit when it is reopened (`tools/prototypes/model_recette.py`, `rift-mcp selftest`); criterion 1 and criterion 6 are run without Revit.

## The announcement before the feature

RIFT now does in Revit everything a modeller does by hand: levels, grids, walls, floors, ceilings, roofs, components, rooms, tags, dimensions, text, views, sections, sheets, revisions, groups, worksets, materials, links, exports, structure and MEP — 90 more tools, 196 in total, plus 7 guided procedures. Each action can be dry-run, returns a receipt, fits in a single "Undo" entry, and nothing irreversible happens without your approval. Long surveys are read page by page and say what they did not have time to check. What the Revit API does not allow (parametric stairs, design options, in-place families) is clearly refused, with the equivalent to do instead.
