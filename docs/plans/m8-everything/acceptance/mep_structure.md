## mep_structure — MEP (circuits, insulation, sizes, networks, zones) and structure (trusses, area reinforcement, analytical model, loads)

Nothing has been run in Revit (Revit belongs to the user during the work). The API names were checked by reflection on the Revit 2025, 2026 and 2027 reference assemblies (API NuGet packages); the behaviour remains to be observed. Everything is run on a **SANDBOX copy** of an MEP template (duct, pipe, insulation types, panels) and of a structural template (trusses, rebar, load natures), in Heimdall: each write as a dry run first, read, then kept with the same arguments.

### 0. M7 defect of `create_mep_segment` ("The referenced object is not valid")

Cause retained (reading of the code and of the API): the script read, before the transaction, the `Connector` objects of the neighbouring open ends (`open_at`), created the duct, regenerated the document, then reconnected to those objects; a `Connector` is a transient API object that does not necessarily survive regeneration. When the connection failed, the `except` branch re-read `other.Owner.Id` on the invalid object: the exception "The referenced object is not valid" then escaped the `try` and made the whole tool fail. The case occurs as soon as another duct has an open end at the start or end point (repeated pass of the M7 acceptance run: same duct at the same points). Fix: the connectors are stored by (owner id, connector id, index) before the transaction and found again after regeneration; the messages only use these identifiers; a duct whose two ends would meet the same element (overlapping duct) is only connected at the start, with a warning.

To run:
1. Duct A `[0,6000,2500] → [8000,6000,2500]`, 300 × 200: kept.
2. Duct B `[8000,6000,2500] → [8000,9000,2500]`: kept, `connected` = `[{end: start, element_id: A}]`, no error.
3. Duct C at the same points as A: kept, `warnings` contains "overlapping segment", never "The referenced object is not valid".
4. If step 2 still fails: note the exact message and the state of `A` (open connectors via `get_mep_connectors`) — next hypothesis: `Duct.Create` refuses a start point coinciding with an open end (in that case, go through `from_connector`).

### 1. Electrical

1. `create_circuit` on two receptacles (`element_ids`), `panel` = a panel, `load_name` "RIFT test", `rating_a` 16: the panel's `get_panel_schedule` lists the circuit, its load name, 16 A.
2. `edit_circuit add` of a third receptacle, then `remove` of it: members read again; `remove` of the remaining two refused ("would delete circuit").
3. `edit_circuit wires` in the level's plan: wires appear (number in `wires.count`); in 2027 `set wire_type` is refused (the property has disappeared from the API).
4. `create_panel_schedule` without a template then with one: view created, `panel_shown` = id of the panel.
5. `get_electrical_settings`: voltages in V, load classifications and demand factors consistent with « Paramètres électriques » (French install).

### 2. Ventilation and plumbing

1. `set_mep_insulation add` (25 mm) on a duct and its elbow, `set` 40 mm, `remove`: thicknesses read again; `remove` only deletes the insulation (Heimdall asks for consent). Same for `kind lining` on a duct; refused on a pipe.
2. `create_mep_flex flex_duct` from an air terminal (open connector) to the end of a duct: `connected` has two entries.
3. `create_mep_placeholder` ×2 in an L, `edit_mep_network placeholder_elbow`, then `convert_mep_placeholders`: real ducts and elbow, ids listed, no placeholder left.
4. `set_mep_size` of a pipe to Ø 50 then Ø 47 (refused with a clear message); `slope_pct` 1: end moved, slope read back 1 % (−1 % if `slope_down`), `disconnected` flags an end that would have come loose.
5. `create_mep_system mechanical` with an AHU as `base_equipment` and two air terminals: `BaseEquipment` read back.
6. `edit_mep_system_type duplicate` then `set` colour `#D93611`, abbreviation, `calculation flow`: read back on the type.
7. `edit_mep_zone create` with two spaces, `remove` of one; `get_space_loads`: W, L/s, m² equal to the spaces' properties.
8. `get_routing_preferences` of a pipe type; `set_routing_preference add` of an elbow (range 15–50 mm) then `remove`: visible then absent in « Préférences de routage ».
9. `edit_mep_network connect_terminal` (air terminal on the face of a duct), `break` at mid-length (two ducts), `tap` of a duct on a main, `cap` on the open ends of a pipe then of a duct (`PlaceCapOnOpenEnds` is a method of `PlumbingUtils`: to be observed for a duct).
10. `get_mep_sections` of a calculated system: flow and pressure drop per section in L/s and Pa, critical path.

### 3. Structure

1. `create_truss` of 8000 mm on a level, then at a height off the level (horizontal plane): chords created.
2. `create_beam_system` in a 6000 × 4000 bay, `direction_edge` 0, beam type given: beams parallel to the first side.
3. `create_surface_reinforcement` `area`, `path`, `fabric_area`, `fabric_sheet` in a structural slab: each created; for `fabric_sheet`, observe whether the sheet is placed in the host (`FabricSheet.Create(doc, host, type)`), otherwise `PlaceInHost` will be needed.
4. `set_rebar_cover cover_mm 35`: type "Cover 35 mm" found or created, common cover read back; `get_rebar_details` returns it.
5. `set_rebar_visibility unobscured` in a 3D view, `presentation first_last` on a set: visible.
6. `create_structural_connection` generic beam/column, then with a type.
7. `create_analytical_element member` associated with a beam: `get_analytical_model` returns the association both ways; `panel` on a planar outline.
8. `create_structural_load point` free (without host: `InvalidElementId` to be observed), `line` on an analytical element, `area` on a panel: read back by `list_structural_loads` in kN.
9. `edit_load_cases create_nature`, `create_case`, `create_combination` 1.35 G + 1.5 Q: factors read back by `get_structural_settings`; in 2025, `state accidental` cleanly refused.
10. `create_boundary_condition point` at the end of an analytical element (end reference of its curve, to be observed) and `area` on a panel.
11. `edit_structural_framing set` (100 mm extensions, offsets), `release pinned`, `cope` by a column, `join_end` disabled, `attach` of a column to a slab then `detach`.

### 4. Summary

`get_warnings_summary` before/after with no unexpected new warning; one undo entry "Agent: <tool>" per kept write; as a dry run, no element added.
