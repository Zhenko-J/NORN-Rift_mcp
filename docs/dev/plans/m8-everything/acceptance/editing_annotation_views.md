## editing_annotation_views — editing, annotation and views

Nothing has been run in Revit (Revit belongs to the user during the work). The API names (types, methods, overloads, properties, enumeration values) of the 25 scripts were checked by reflection on `RevitAPI.dll` 2026.3; what remains to be seen is the behaviour. To run on a SANDBOX copy of a project that has walls, doors, columns, a floor, grids on two levels, ducts and pipes, rooms with a colour scheme, a sheet with two viewports and an unissued revision.

Each write is first run as a dry run (`dry_run` true, receipt read), then kept; Ctrl+Z undoes the "Agent: …" entry in one go.

### Editing (`model`)

1. **reshape_elements** — `trim_corner` on two walls in an L that overshoot by 300 and 500 mm: both ends on the intersection of the location lines, Revit joins them. `extend_to` of three walls to a grid: each nearest end on the grid. Measure with a dimension.
2. `split` of a wall without inserts at two points: three walls whose lengths add up to the original; of a wall hosting a door: refused with the message "Split Element". `split` of a duct: `BreakCurve` gives two ducts; note whether Revit places a fitting and which piece keeps the original id (the script finds the right piece at each cut).
3. `offset` by 1000 mm of a straight wall with a door: the copy is 1000 mm to the left of the wall's direction, door included; of a detail line arc: same side. `copy: false` moves.
4. `scale` 2 of a detail line: length doubled, midpoint fixed; of an image: width doubled, centre fixed.
5. **align_elements** — three columns on a grid (`center`), then `lock: true` in a plan: moving the grid drags the columns. `wall_face: exterior` of a wall whose location line is not the centreline: the exterior face on the grid. Check that a column whose insertion point is not on its central reference plane locks (otherwise Revit's message is returned).
6. **array_elements** — linear 5 × 1000 mm of a desk, `associate: false`: 4 copies; `associate: true`: an array group whose count Revit changes; radial 6 × 60° around a point; check that an array of model elements accepts the active view passed to the API.
7. **match_element_properties** — from one door to three doors of another type, `parameters: ["Comments"]`: types and comments identical; from a wall to a door: refused (category).
8. **copy_elements_between** — `to_views`: detail lines and text of a plan pasted into two other plans at the same coordinates. `to_levels`: walls and floor of level 1 to level 2: on level 2, base offset kept, doors only once; note what becomes of a wall whose top is constrained to a level (the script resets the position, the height is to be looked at).
8b. **align_elements, walls and lock (R15, R16)** — `reference` = a wall, `lock: true` in a plan: the elements are moved, no lock, `warnings` says why (a wall's location line is not a reference). Same test with `reference_face: exterior` (then `interior`): the alignment exists, moving the wall drags the element. A wall aligned with `lock` without `wall_face`: moved, warning. A family whose origin is not on its central plane, `center` + `lock: true`: moved by its insertion point, lock refused by Revit, `warnings` says so and the alignment is not created; if Revit accepts, note the gap between the insertion point and the plane.

### Annotation (`annotation`)

9. **create_spot_dimension** — `elevation` on a floor in a plan, 3 points: three spot elevations reading the top of the floor; `coordinate`: N/E; `kind: slope`: the refusal. Try a family (table): the faces of an instance come from `GetInstanceGeometry`, check that their references are accepted.
10. **create_revision_cloud** — on a sheet around a viewport (`around_element_ids`), and in a plan from a polygon: the cloud carries the revision, the title block lists it; an issued revision is refused.
11. **place_line_based_detail** — a break line across a section: one instance per segment, given length; a point-based detail component points to `place_family_instance`. Insulation: if it is a loaded line-based detail family, it goes here.
12. **edit_text_notes** — `find: "EXIST"`, `replace_with: "EXISTING"` in a view: as a dry run, the list of notes and the number of occurrences; kept, the notes' bold and underline remain. `add_leader`, `remove_leaders`, `type`, `align`.
13. **edit_dimensions** — `prefix` and `value_override: "EQ"` on segment 1 of a chain of three: only that segment changes; `""` restores the value; `reset_text_position`.
14. **edit_tags** — `move_by_mm [500, 0, 0]` and `leader: true` on door tags; `leader_end: free`; type change; a room tag takes `move_by_mm` and `head_mm`.
15. **list_annotations** — reads back the above (per-segment overrides, tag heads).
16. **set_datum_extents** / **get_datum_extents** — in a plan: grids in `view_specific`, bubbles at the start only, `propagate_all_parallel`: the plans of the other levels show the same 2D extents; `curve_mm` shortens a grid in the view; `get_datum_extents` reads it all back.
17. **create_keynote_legend** — a keynote legend with its default fields; `place_view_on_sheet` places it.
17b. **create_dimension, walls (R14)** — two parallel walls without `reference`: `reference: auto` in the receipt, each wall gives its two faces (4 references, segments thickness / gap / thickness). `reference: exterior`, then `interior`: one face per wall. `reference: center` on a wall: refused with the message that points to `auto`; if Revit returns a centreline reference, say so to re-enable the centre. A wall + a door in `auto`: faces of the wall, centre of the door. `references: [{id: <wall>}, {id: <wall>}]` without `kind`: faces (default kind `auto`), `reference` null in the receipt. A stacked wall (parent): does `GetSideFaces` return usable faces? A curtain wall in `auto`: note the refusal message (or the reference returned).

### Views and sheets (`views and sheets`)

18. **set_plan_view_range** — `cut {offset_mm: 1500}`, `depth {level: "below", offset_mm: 0}`: Revit's « Plage de vue » box (French install) shows the same thing; an invalid range (top below the cut) is refused before anything; `underlay: "none"` clears the underlay; a template that controls the range: refused.
19. **set_3d_view** — `orientation: iso_sw`, then `section_box {mode: elements, element_ids: [walls of a room], margin_mm: 500}`, then `lock: true`: view locked, box tight on the walls; in a perspective view, `eye_mm`/`target_mm` move the camera.
20. **duplicate_views** — `as_dependent`, `copies: 2` on a plan: two dependent views "<plan> - 1/2"; `duplicate` of a legend: a new legend.
21. **set_view_crop_shape** — L-shaped polygon in a plan: Revit shows the L-shaped crop (check the elevation Revit expects for a plan's crop curves: the script takes that of the current crop); `reset_shape` restores the rectangle; annotation crop offsets in paper mm; `scope_box` assigns, `"none"` removes.
22. **list_color_fill_schemes** / **edit_color_fill** — room schemes with entries and colours; `set_scheme` on a plan shows the fill; `set_entries` changes a colour; `place_legend` places the legend at the point.
23. **set_temporary_view_mode** — `temporary_properties` with a template, `reveal_hidden`, then the ends: note whether Revit keeps a temporary mode set in a transaction after a dry run.
24. **set_viewport_properties** — viewport type, `label_offset_mm` and line length move the title, `rotation: clockwise`, detail number unique on the sheet.
25. **set_sheet_titleblock** — another title block type on three sheets; on a sheet without a title block it is placed at the origin; `guide_grid` assigns an existing guide grid.
26. **get_view_settings** — on a plan, a section and a 3D view: range, crop, scope box, camera and section box identical to Revit's properties.
