## modelling — stairs, railings, openings, curtain walls, toposolids, shapes, extrusion roofs, model lines, reference planes, DirectShape, walls, parts and assemblies

Nothing has been run in Revit (Revit belongs to the user during the work). The API names were all checked by reflection on the Revit 2026.3 reference assembly that the solution references; what follows is **behaviour**, to run on a **SANDBOX copy** of a project that has two levels 3000 mm apart (« Niveau 1 », « Niveau 2 », French install), a straight basic wall, a curtain wall without a grid, a floor, a sloped roof, a beam and a stacked wall type with one instance. Heimdall mode: each write first as a dry run, then kept with the same arguments.

### 0. Prerequisite
1. `rift-mcp selftest --write` on the SANDBOX copy: `modelling.list_stairs_page` and `modelling.list_openings_page` are `ok`; `modelling.direct_shape_dry_run` is `ok` (volume 1.0 m³, nothing remains in the model).
2. The 22 tools answer (`list_stairs {limit: 1}` returns a page, not "tool … is not available in this build").

### 1. Stairs (`StairsEditScope`, architecture point)
1. `create_stairs {kind: straight, base_level: "Niveau 1", top_level: "Niveau 2", start_mm: [0, 0], riser_count: 18, width_mm: 1000}` **as a dry run**: the answer gives 18 risers, height 166.7 mm, one run; **after** the call, no stairs in the model (`list_stairs` total unchanged), no transaction left open (a second write goes through). This proves that the edit scope nests inside the run's transaction group and is rolled back with it.
2. The same, **kept**: a single undo entry "Agent: …"; Ctrl+Z removes it whole.
3. `kind: l_shape`, then `u_shape` (`gap_mm: 200`): two runs and a landing; `landing: automatic` expected. Measure that the second run starts on the `turn` side and that the landing is `landing_depth_mm` deep (default: the width).
4. Relative height: redo 1. with a base level at +3000 mm (Niveau 2 → Niveau 3); the stairs must **not** be offset by 3000 mm (the z of the run line is relative to the stairs' base, like the « Hauteur de base relative » parameters).
5. `kind: sketched`: one run (left/right boundaries, 18 riser lines, path) and a landing at `base_offset_mm: 1500`; Revit accepts the sketch.
6. `railings: true`: note whether the railings are created **inside** the scope (field `railings.count > 0`) or whether the warning points to `create_railing`; also note whether Revit adds railings by itself when `railings: false`.
7. A deliberate error (`first_run_risers: 17` for 18 risers): readable refusal, and the scope is rolled back (a following write goes through, no ghost stairs).

### 2. Railings
1. `create_railing {path_mm: [[0,0],[3000,0],[3000,2000]], level: "Niveau 1"}`: a railing on the level, length 5000 mm.
2. `create_railing {host: <id of the stairs>, position: stringer}`: placed on the stringer.

### 3. Openings
1. `create_opening {kind: shaft, base_level, top_level, boundary_mm: square 1000}`: the shaft cuts the floors between the two levels.
2. `kind: host` on the floor, then on the sloped roof with `perpendicular: true` and `false`: vertical or perpendicular cut.
3. `kind: wall, along_mm: 1000, width_mm: 900, height_mm: 2100` on the straight wall: opening measured 900 × 2100 at 1000 mm from the wall's origin.
4. `kind: structural, face: y` on the beam with a profile in its plane.
5. `list_openings`: all four, with host, levels (shaft) and footprint.

### 4. Curtain walls
1. `edit_curtain_grid {operation: add_grid_lines, direction: horizontal, positions_mm: [1200]}` then `vertical, [1500]` on the curtain wall **without** a grid: check that the line is indeed horizontal then vertical (the script reads the orientation and swaps U/V once if needed); `get_curtain_grid` returns `position_mm` 1200 and 1500.
2. `add_mullions` (all lines): mullions on each line.
3. `remove_segments {grid_lines: [id], near_mm: [...]}`: a single segment disappears; `add_segments` without a point restores it.
4. `set_panel_types` to a curtain wall door family: panel replaced; a pinned panel is unpinned (warning).
5. `get_curtain_grid {part: panels}`: `u_line` and `v_line` filled in (`ref` parameters of `Panel.GetRefGridLines` returned as a tuple by IronPython); if they stay `null`, note it.

### 5. Toposolid and shapes
1. `create_toposolid {level, boundary_mm: 20 m square, points_mm: 5 points including [10000, 10000, 1500]}`: the point peaks at the level's elevation + 1500 mm.
2. `edit_toposolid subdivide` (sub-region) then `excavate` by a floor: the terrain is dug out; `remove_excavation` fills it back.
3. `edit_slab_shape add_points [[x, y, 300]]` on a floor: the point is 300 mm **above** the unmodified top (semantics of `ModifySubElement`); `set_offsets` moves the nearest vertex; `add_split_lines` between two corners; `reset`; `get_slab_shape` lists them.

### 6. Extrusion roof, lines, reference planes
1. `create_extrusion_roof {level, from_mm: [0,0], to_mm: [8000,0], profile_mm: [[0,3000],[4000,5000],[8000,3000]], end_mm: 10000, name: "RP gable"}`: named reference plane created in the level's plan, two-slope roof over 10 m.
2. `create_model_lines` on a level, on "RP gable", and through three 3D points; `create_reference_plane` vertical then through a third point; a name already taken is refused.

### 7. DirectShape
1. A box, an extrusion and a closed tetrahedron (`solid: true`) in Generic Models, named: selectable, schedulable, volume returned.

### 8. Walls
1. `attach_walls {walls: [wall], target: roof, location: top}` then `detach`: height returned before/after.
2. `edit_wall_profile set` on the straight wall **without** a profile (`SketchEditScope.StartWithNewSketch` in the run's group) with a gable and an opening; as a dry run first (wall unchanged afterwards), then kept, then `reset`. If Revit refuses `StartWithNewSketch`, the message asks for a manual « Modifier le profil »: note it.
3. `create_wall_sweep` horizontal at 900 mm on the exterior side; a vertical `reveal` at 1200 mm.
4. `list_stacked_walls`: the stacked type, its members from bottom to top read on the instance; `{wall: id}` returns the member walls.

### 9. Parts and assemblies
1. `create_parts {elements: [wall]}` then `divide` by a level and a sketched line: parts listed.
2. `create_assembly {elements: [...], name: "ASM-01"}`: note whether the name applies before commit or whether the warning points to `rename_family_type`; keep.
3. `create_assembly_views {assembly, views: [3d, elevation_front, part_list], sheet: true}`: views and sheet created; on an assembly that was not kept, readable refusal.

### 10. Transaction rolled back by Revit (field-delivery audit R12, 2026-12-11; nothing run in Revit)
1. A `with tx(...)` tool whose commit causes a Revit error (e.g. `create_wall` whose curve exactly overlaps an existing wall of the same type, or an impossible join): the answer is an error "Revit rolled back the transaction 'rift: …' (status RolledBack) …" with `failure_messages` in the receipt, `outcome` not kept, `reason: revit_failure`; no receipt that announces the element anymore.
2. `create_stairs` with a run too short for the height (or an impossible landing): error "Revit rolled back the transaction 'create_stairs'" quoting the Revit message collected by `WarningsRemover.errors`; no more `AttributeError` on `stairs.GetStairsRuns()`.
3. `edit_wall_profile set` with an open or self-intersecting outline: same form of error ("'edit_wall_profile'") with Revit's message.
4. Check that `EditScope.Commit(pre)` does return `TransactionStatus` (and not `None`) in all three years: otherwise the status test raises wrongly; note it.

### 11. Level elevations and ceiling plan template (field-delivery audit R9, R10, 2026-12-11; nothing run in Revit)
1. Project whose level type is in "Survey Point" (or whose project base point is moved in Z): `list_levels` returns `elevation_mm` (value displayed by Revit) and `internal_elevation_mm` (internal coordinates: internal origin, the one of the Z of the points [x, y, z]); the two differ by the offset. `create_level {elevation_mm: <internal elevation of an existing level>}` warns "already at" and the receipt returns both values the same way.
2. Same project: `create_level {elevation_mm: 5000}` creates a level on which the Z of a point placed on it (`place_family_instance` with `level`, `create_wall` on that level) is indeed 5000; `create_room {all_enclosed: true}` and `create_room_separator` find the rooms and draw at the right Z; `place_family_instance` without a level picks the level just below the requested elevation.
3. `create_level {view_plans: true, plan_template: <floor plan template>}`: floor plan with the template, ceiling plan without a template and a warning that quotes `ceiling_template`, without error. With `ceiling_template: <ceiling plan template>`: the ceiling plan gets it. A template of another view type: warning "not valid for the …", level and plans created.
