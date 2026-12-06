# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``modelling`` (ADR-043): the building gestures that still had no typed tool.

Stairs by component (``StairsEditScope``, which takes over rvt-mcp's ``revit_stairs`` prompt),
railings, openings and shafts, curtain grids, toposolids and shape editing, roofs by extrusion,
model lines and reference planes, DirectShapes, wall attachments, profiles and sweeps, parts and
assemblies. Every write is a typed write under the modify path: dry run by default, one undo
entry when kept, ``expected_document``, lengths in mm, points ``[x, y, z]`` mm, a cap on what one
call creates. Scripts: ``addin/src/Rift.Scripting/Tools/<Toolset>/<name>.py``.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from ..fragment import (
    PAGE,
    REQUIRED,
    Fragment,
    Ids,
    Point,
    Points,
    Ref,
    SelftestCheck,
    SelftestContext,
    prompt,
    read,
    write,
)

#: A list of closed or open polylines ``[[[x, y], ...], ...]`` mm.
Polylines = list[list[list[float]]]


async def _stairs_page(ctx: SelftestContext) -> str:
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "list_stairs", False, {"limit": 1})
    page = out["result"]
    assert "stairs" in page and "total" in page and "next_offset" in page, sorted(page)
    return f"{page['total']} stairs, read one page at a time"


async def _openings_page(ctx: SelftestContext) -> str:
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "list_openings", False, {"limit": 1})
    page = out["result"]
    assert "openings" in page and "total" in page, sorted(page)
    return f"{page['total']} opening(s) and shaft(s)"


async def _direct_shape_dry_run(ctx: SelftestContext) -> str:
    """A 1 m cube as a DirectShape, dry run: created, measured, rolled back."""
    from ..tools import typed

    out = await typed.call_typed(
        ctx.client,
        "create_direct_shape",
        True,
        {
            "expected_document": ctx.title,
            "dry_run": True,
            "name": f"RIFT selftest {ctx.stamp}",
            "shapes": [{"kind": "box", "min_mm": [0, 0, 0], "max_mm": [1000, 1000, 1000]}],
        },
    )
    assert out["dry_run"] is True, out
    result = out["result"]
    assert abs(result["volume_m3"] - 1.0) < 0.01, result
    return f"DirectShape {result['id']} of {result['volume_m3']} m3, rolled back"


_STAIRS_PROMPT = (
    "Stairs for {scope}. 1. get_context and list_levels: name the base and top levels and the "
    "height between them. 2. Ask the user for the shape (straight, L, U, or sketched runs), the "
    "run width, the riser count or the riser height they want (Revit's type gives a maximum riser "
    "height and a minimum tread depth), and whether railings go with it. 3. create_stairs with "
    "those arguments as a dry run; read the answer: risers, riser height, tread depth, runs, "
    "landing, warnings_removed. 4. If the risers or the landing are not what was asked, change the "
    "arguments (first_run_risers, landing_depth_mm, tread_depth_mm) and dry-run again. 5. Keep it "
    "with the same arguments and dry_run false. 6. If railings were asked and the answer says they "
    "were not created inside the stairs edit, create_railing with host = the stairs id, dry run "
    "then keep. 7. list_stairs on the base level to confirm, and record_change the reason."
)


_X, _Y = 400_000.0, 400_000.0
_SQUARE = [[_X, _Y], [_X + 3000, _Y], [_X + 3000, _Y + 3000], [_X, _Y + 3000]]
_NAME = "RIFT selftest {stamp}"
_DEPENDS = ("SCRIPT_ERROR", "BAD_REQUEST")
_SELFTEST_ARGS: dict[str, dict[str, Any]] = {
    "create_stairs": {"base_level": "$level", "top_level": "$level2", "start_mm": [_X, _Y, 0.0]},
    "create_railing": {"path_mm": [[_X, _Y], [_X + 3000, _Y]], "level": "$level"},
    "create_opening": {
        "kind": "shaft",
        "boundary_mm": _SQUARE,
        "base_level": "$level",
        "top_level": "$level2",
    },
    "edit_curtain_grid": {
        "wall": "$curtain_wall",
        "operation": "add_grid_lines",
        "direction": "vertical",
        "positions_mm": [500.0],
        # A curtain wall shorter than 500 mm, or a line already there, is refused by the script.
        "_expect": _DEPENDS,
    },
    "get_curtain_grid": {"wall": "$curtain_wall"},
    "create_toposolid": {"level": "$level", "boundary_mm": _SQUARE},
    "edit_toposolid": {
        "_skip": "a sub-division or excavation needs a boundary inside an existing toposolid, "
        "which depends on the model"
    },
    "edit_slab_shape": {"element": "$floor", "operation": "reset"},
    "get_slab_shape": {"element": "$floor"},
    "create_extrusion_roof": {
        "level": "$level",
        "profile_mm": [[0.0, 3000.0], [2500.0, 4500.0], [5000.0, 3000.0]],
        "from_mm": [_X, _Y],
        "to_mm": [_X + 5000, _Y],
        "end_mm": 3000.0,
    },
    "create_model_lines": {"points_mm": [[_X, _Y, 0.0], [_X + 1000, _Y, 0.0]], "level": "$level"},
    "create_reference_plane": {
        "from_mm": [_X, _Y, 0.0],
        "to_mm": [_X + 1000, _Y, 0.0],
        "name": _NAME,
        "view": "$plan",
    },
    "create_direct_shape": {
        "shapes": [
            {"kind": "box", "min_mm": [_X, _Y, 0.0], "max_mm": [_X + 1000, _Y + 1000, 1000.0]}
        ],
        "name": _NAME,
    },
    # The first roof found need not stand over the first wall: Revit may refuse the attachment.
    "attach_walls": {"walls": ["$wall"], "target": "$roof", "_expect": _DEPENDS},
    # A wall without an edited profile has nothing to reset: the script may say so.
    "edit_wall_profile": {"wall": "$wall", "operation": "reset", "_expect": _DEPENDS},
    "create_wall_sweep": {"wall": "$wall", "distance_mm": 500.0},
    "create_parts": {"elements": ["$wall"]},
    "create_assembly": {"elements": ["$wall"], "name": _NAME},
    "create_assembly_views": {
        "_skip": "Revit makes assembly views only on an assembly whose creation is committed; a "
        "dry run of create_assembly keeps none"
    },
}


FRAGMENT = Fragment(
    domain="modelling",
    title="stairs, railings, openings, curtain grids, toposolids, shape editing, extrusion roofs, "
    "model lines, reference planes, DirectShapes, walls further, parts and assemblies",
    tools=(
        write(
            "create_stairs",
            "model",
            "Create stairs by component between two levels: one straight run, an L or a U with a "
            "landing, or runs and landings sketched from boundary, riser and path lines; riser "
            "count or height, tread depth, run width, stairs type; railings on request.",
            "rvt-mcp:revit_stairs",
        ),
        write(
            "create_railing",
            "model",
            "Create a railing along a path sketched on a level, or on stairs or a ramp (treads or "
            "stringer).",
        ),
        read(
            "list_stairs",
            "model",
            "Stairs with base and top levels, risers, treads, riser height, tread depth, runs "
            "(width, relative heights, path ends in mm), landings and railings, paged.",
        ),
        write(
            "create_opening",
            "model",
            "Cut an opening: a shaft between two levels, an opening by boundary in a floor, roof "
            "or ceiling, a rectangular opening in a straight wall, or an opening in a beam or "
            "column.",
        ),
        read(
            "list_openings",
            "model",
            "Sketched openings and shafts with their kind, host, levels and extents in mm, paged "
            "(door and window families are found with find_elements).",
        ),
        write(
            "edit_curtain_grid",
            "model",
            "Edit a curtain wall's grid: add horizontal or vertical grid lines at positions, add "
            "mullions on grid lines, remove or restore grid line segments, change panel types "
            "(including to a door or window panel family).",
            overwrites=True,
        ),
        read(
            "get_curtain_grid",
            "model",
            "A curtain wall's grid: counts, then one page of its grid lines (position along the "
            "wall or above its base), its panels (type, the grid lines they sit between) or its "
            "mullions.",
        ),
        write(
            "create_toposolid",
            "model",
            "Create a toposolid (the topography of Revit 2024 and later) from a boundary, survey "
            "points, or both, on a level.",
        ),
        write(
            "edit_toposolid",
            "model",
            "Edit a toposolid: add a sub-division from a boundary, let an element (a floor used as "
            "a building pad) excavate it, or remove that excavation.",
            overwrites=True,
        ),
        write(
            "edit_slab_shape",
            "model",
            "Shape-edit a floor, roof or toposolid by points: add points with an offset, set the "
            "offset of existing points, draw split lines, or reset the shape.",
            overwrites=True,
        ),
        read(
            "get_slab_shape",
            "model",
            "The shape points of a floor, roof or toposolid: one page of vertices (position in mm, "
            "kind) and its creases.",
        ),
        write(
            "create_extrusion_roof",
            "model",
            "Create a roof by extrusion: an open profile in a vertical reference plane (existing, "
            "or created through two points), extruded across the plane between two distances.",
        ),
        write(
            "create_model_lines",
            "model",
            "Draw model lines (3D) on a sketch plane: a polyline or an arc, on a level, a "
            "reference plane or the points' own plane, in a line style.",
        ),
        write(
            "create_reference_plane",
            "model",
            "Create a named reference plane through two points and the vertical, or through a "
            "third point.",
        ),
        write(
            "create_direct_shape",
            "model",
            "Create a DirectShape in a model category from boxes, extrusions of a profile and "
            "meshes of triangles (bounded sizes), named: geometry no family covers.",
        ),
        write(
            "attach_walls",
            "model",
            "Attach the top or base of walls to a roof, floor, ceiling or wall, or detach them.",
            overwrites=True,
        ),
        write(
            "edit_wall_profile",
            "model",
            "Replace the elevation profile of a straight wall by an outline drawn along it (with "
            "openings), or reset it to a rectangle.",
            overwrites=True,
        ),
        write(
            "create_wall_sweep",
            "model",
            "Add a wall sweep or reveal to a wall, horizontal at a height or vertical at a "
            "distance, on its exterior or interior side.",
        ),
        read(
            "list_stacked_walls",
            "model",
            "Stacked wall types with their instance count and the wall types they stack bottom up "
            "(read from an instance), or one stacked wall's members, paged.",
        ),
        write(
            "create_parts",
            "model",
            "Create parts from elements, or divide parts by levels, grids, reference planes and "
            "lines sketched on a level.",
        ),
        write(
            "create_assembly",
            "model",
            "Create an assembly from elements, named after a category of its members.",
        ),
        write(
            "create_assembly_views",
            "model",
            "Create the views of a kept assembly: 3D, detail sections and elevations, parts list, "
            "material takeoff, a one-category schedule and a sheet.",
        ),
    ),
    args={
        "create_stairs": [
            (
                "kind",
                Literal["straight", "l_shape", "u_shape", "sketched"],
                "straight",
                "one straight run, an L or a U with a landing, or sketched runs and landings",
            ),
            ("base_level", Ref, REQUIRED, "base level id or name"),
            ("top_level", Ref, REQUIRED, "top level id or name (above the base)"),
            ("type", Ref | None, None, "stairs type id or name (by component)"),
            (
                "start_mm",
                Point | None,
                None,
                "start of the first run's centre line [x, y] mm (not for sketched)",
            ),
            ("direction_deg", float, 0.0, "direction of the first run, degrees from +X"),
            ("width_mm", float, 1000.0, "run width, mm"),
            ("riser_count", int | None, None, "number of risers (default: the type's)"),
            (
                "riser_height_mm",
                float | None,
                None,
                "desired riser height: the riser count is the height divided by it, rounded up",
            ),
            ("tread_depth_mm", float | None, None, "tread depth, mm (default: the type's)"),
            (
                "first_run_risers",
                int | None,
                None,
                "L and U: risers of the first run (default: half, rounded up)",
            ),
            ("turn", Literal["left", "right"], "left", "L and U: side the second run turns to"),
            (
                "landing_depth_mm",
                float | None,
                None,
                "L and U: landing depth along the first run (default: the width)",
            ),
            ("gap_mm", float, 0.0, "U: gap between the two runs (stair well)"),
            (
                "runs",
                list[dict[str, Any]] | None,
                None,
                "sketched: up to 20 runs {left_mm, right_mm (boundary polylines), risers_mm "
                "([[x, y], [x, y]] each), path_mm, base_offset_mm (above the stairs base)}",
            ),
            (
                "landings",
                list[dict[str, Any]] | None,
                None,
                "sketched: up to 20 landings {boundary_mm (closed), base_offset_mm}",
            ),
            ("railings", bool, False, "also create railings on the stairs"),
            ("railing_type", Ref | None, None, "railing type (default: the document's)"),
            (
                "railing_position",
                Literal["treads", "stringer"],
                "treads",
                "where the railings sit",
            ),
        ],
        "create_railing": [
            ("path_mm", Points | None, None, "path [[x, y], ...] mm on the level (or host)"),
            ("closed", bool, False, "close the path"),
            ("level", Ref | None, None, "base level of a sketched path"),
            ("host", int | None, None, "stairs or ramp id to put the railing on (or path_mm)"),
            ("type", Ref | None, None, "railing type id or name (default: the document's)"),
            (
                "position",
                Literal["treads", "stringer"],
                "treads",
                "on a host: on the treads or the stringer",
            ),
            ("base_offset_mm", float | None, None, "base offset of the railing, mm"),
        ],
        "list_stairs": [
            ("level", Ref | None, None, "only the stairs whose base is this level"),
            ("include_runs", bool, True, "describe each run (else their ids)"),
        ]
        + PAGE,
        "create_opening": [
            (
                "kind",
                Literal["shaft", "host", "wall", "structural"],
                REQUIRED,
                "shaft between levels, opening in a floor/roof/ceiling (host), rectangular wall "
                "opening, or beam/column opening (structural)",
            ),
            (
                "boundary_mm",
                Points | None,
                None,
                "closed outline [[x, y], ...] mm (shaft, host); [[x, y, z], ...] in the face "
                "plane (structural)",
            ),
            ("host", int | None, None, "floor, roof, ceiling, wall, beam or column id"),
            ("base_level", Ref | None, None, "shaft: bottom level"),
            ("top_level", Ref | None, None, "shaft: top level"),
            (
                "perpendicular",
                bool,
                False,
                "host: cut perpendicular to the face (else vertical)",
            ),
            ("along_mm", float | None, None, "wall: start of the opening along the wall, mm"),
            ("width_mm", float | None, None, "wall: opening width, mm"),
            ("bottom_mm", float, 0.0, "wall: sill height above the wall's base, mm"),
            ("height_mm", float | None, None, "wall: opening height, mm"),
            ("face", Literal["x", "y", "z"], "z", "structural: the centre plane the profile cuts"),
        ],
        "list_openings": [
            (
                "kind",
                Literal["shaft", "floor", "roof", "ceiling", "wall", "beam", "column"] | None,
                None,
                "only this kind of opening",
            ),
            ("host", int | None, None, "only the openings of this host"),
        ]
        + PAGE,
        "edit_curtain_grid": [
            ("wall", int, REQUIRED, "curtain wall id"),
            (
                "operation",
                Literal[
                    "add_grid_lines",
                    "add_mullions",
                    "remove_segments",
                    "add_segments",
                    "set_panel_types",
                ],
                REQUIRED,
                "what to change",
            ),
            (
                "direction",
                Literal["horizontal", "vertical"] | None,
                None,
                "add_grid_lines: horizontal (U or V, read from the wall) or vertical lines",
            ),
            (
                "positions_mm",
                list[float] | None,
                None,
                "add_grid_lines: heights above the wall's base (horizontal) or distances along "
                "the wall from its start (vertical), up to 200",
            ),
            (
                "grid_lines",
                Ids | None,
                None,
                "grid line ids (get_curtain_grid); add_mullions: default all",
            ),
            (
                "near_mm",
                Point | None,
                None,
                "remove_segments / add_segments: the segment of each line nearest this point",
            ),
            ("mullion_type", Ref | None, None, "add_mullions: mullion type (default: the first)"),
            (
                "panels",
                Ids | None,
                None,
                "set_panel_types: panel ids (get_curtain_grid part panels)",
            ),
            (
                "panel_type",
                Ref | None,
                None,
                "set_panel_types: curtain panel, door or window family type",
            ),
        ],
        "get_curtain_grid": [
            ("wall", int, REQUIRED, "curtain wall id"),
            (
                "part",
                Literal["lines", "panels", "mullions"],
                "lines",
                "which list is paged (counts always come)",
            ),
        ]
        + PAGE,
        "create_toposolid": [
            ("level", Ref, REQUIRED, "level id or name"),
            ("boundary_mm", Points | None, None, "closed boundary [[x, y], ...] mm"),
            (
                "points_mm",
                Points | None,
                None,
                "survey points [[x, y, z], ...] mm, z above the level (up to 10000)",
            ),
            ("type", Ref | None, None, "toposolid type (default: the first)"),
        ],
        "edit_toposolid": [
            ("toposolid", int, REQUIRED, "toposolid id"),
            (
                "operation",
                Literal["subdivide", "excavate", "remove_excavation"],
                REQUIRED,
                "what to do",
            ),
            ("boundary_mm", Points | None, None, "subdivide: closed boundary [[x, y], ...] mm"),
            ("type", Ref | None, None, "subdivide: toposolid type of the sub-division"),
            ("element", int | None, None, "excavate / remove_excavation: the cutting element"),
        ],
        "edit_slab_shape": [
            ("element", int, REQUIRED, "floor, roof or toposolid id"),
            (
                "operation",
                Literal["add_points", "set_offsets", "add_split_lines", "reset"],
                REQUIRED,
                "what to do",
            ),
            (
                "points_mm",
                Points | None,
                None,
                "add_points / set_offsets: [[x, y, offset_mm], ...] (up to 2000); set_offsets "
                "moves the vertex nearest to [x, y]",
            ),
            (
                "lines_mm",
                Polylines | None,
                None,
                "add_split_lines: [[[x, y], [x, y]], ...], each end on a vertex (added if none)",
            ),
            (
                "tolerance_mm",
                float,
                50.0,
                "how far from [x, y] an existing vertex is taken as that point",
            ),
        ],
        "get_slab_shape": [("element", int, REQUIRED, "floor, roof or toposolid id")] + PAGE,
        "create_extrusion_roof": [
            ("level", Ref, REQUIRED, "level id or name"),
            (
                "profile_mm",
                Points,
                REQUIRED,
                "open profile [[u, h], ...] mm: u along the plane from its start, h above the "
                "level",
            ),
            ("from_mm", Point | None, None, "start of the profile plane in plan [x, y] mm"),
            ("to_mm", Point | None, None, "a second point of the profile plane in plan"),
            (
                "reference_plane",
                Ref | None,
                None,
                "an existing vertical reference plane instead of from_mm / to_mm",
            ),
            ("name", str | None, None, "name of the reference plane created"),
            ("start_mm", float, 0.0, "extrusion start, across the plane, mm"),
            ("end_mm", float, REQUIRED, "extrusion end, across the plane, mm"),
            ("type", Ref | None, None, "roof type (default: the document's)"),
            ("view", Ref | None, None, "view the new reference plane is drawn in"),
        ],
        "create_model_lines": [
            ("points_mm", Points, REQUIRED, "polyline [[x, y, z], ...] mm, up to 1000 points"),
            ("closed", bool, False, "close the polyline"),
            ("arc_through_mm", Point | None, None, "with exactly 2 points: a third point (arc)"),
            ("level", Ref | None, None, "draw on this level's plane"),
            ("reference_plane", Ref | None, None, "draw on this reference plane"),
            ("line_style", Ref | None, None, "line style (Lines subcategory) id or name"),
        ],
        "create_reference_plane": [
            ("from_mm", Point, REQUIRED, "bubble end [x, y, z] mm"),
            ("to_mm", Point, REQUIRED, "free end [x, y, z] mm"),
            (
                "third_mm",
                Point | None,
                None,
                "a third point of the plane (default: the plane holds the vertical)",
            ),
            ("name", str | None, None, "name of the reference plane (unique)"),
            ("view", Ref | None, None, "view it is drawn in (default: the active view)"),
        ],
        "create_direct_shape": [
            (
                "shapes",
                list[dict[str, Any]],
                REQUIRED,
                "up to 100 shapes: {kind: box, min_mm, max_mm}, {kind: extrusion, profile_mm, "
                "base_mm, height_mm} or {kind: mesh, vertices_mm, triangles, solid} (meshes: "
                "20000 vertices and triangles at most)",
            ),
            ("category", Ref, "OST_GenericModel", "model category (default: Generic Models)"),
            ("name", str | None, None, "name of the DirectShape"),
            ("material", Ref | None, None, "material id or name"),
        ],
        "attach_walls": [
            ("walls", Ids, REQUIRED, "wall ids (up to 500)"),
            ("target", int, REQUIRED, "roof, floor, ceiling or wall id"),
            ("location", Literal["top", "base"], "top", "which end of the walls"),
            ("operation", Literal["attach", "detach"], "attach", "attach or detach"),
        ],
        "edit_wall_profile": [
            ("wall", int, REQUIRED, "straight wall id"),
            ("operation", Literal["set", "reset"], "set", "replace the profile, or reset it"),
            (
                "profile_mm",
                Points | None,
                None,
                "set: closed outline [[u, h], ...] mm, u along the wall from its start, h above "
                "its base",
            ),
            ("openings_mm", Polylines | None, None, "set: inner loops, same coordinates"),
        ],
        "create_wall_sweep": [
            ("wall", int, REQUIRED, "wall id"),
            ("kind", Literal["sweep", "reveal"], "sweep", "sweep or reveal"),
            ("type", Ref | None, None, "wall sweep or reveal type (default: the document's)"),
            ("orientation", Literal["horizontal", "vertical"], "horizontal", "orientation"),
            (
                "distance_mm",
                float,
                REQUIRED,
                "horizontal: height from the base (or top); vertical: distance from the wall's "
                "start",
            ),
            ("measured_from", Literal["base", "top"], "base", "horizontal: measured from"),
            ("side", Literal["exterior", "interior"], "exterior", "side of the wall"),
            ("offset_mm", float, 0.0, "offset from the wall face, mm"),
            ("flipped", bool, False, "flip the profile"),
        ],
        "list_stacked_walls": [
            ("wall", int | None, None, "one stacked wall: its members (else the stacked types)"),
        ]
        + PAGE,
        "create_parts": [
            ("operation", Literal["create", "divide"], "create", "create parts, or divide them"),
            (
                "elements",
                Ids,
                REQUIRED,
                "create: source elements; divide: parts, or elements whose parts to divide (500)",
            ),
            (
                "intersecting",
                Ids | None,
                None,
                "divide: levels, grids or reference planes that cut the parts",
            ),
            ("sketch_mm", Polylines | None, None, "divide: dividing polylines on the level"),
            ("level", Ref | None, None, "divide: level the sketch is drawn on"),
        ],
        "create_assembly": [
            ("elements", Ids, REQUIRED, "member ids (up to 2000)"),
            (
                "naming_category",
                Ref | None,
                None,
                "category naming the assembly (default: the first member's)",
            ),
            ("name", str | None, None, "assembly type name"),
        ],
        "create_assembly_views": [
            ("assembly", Ref, REQUIRED, "assembly instance id or type name"),
            (
                "views",
                list[str] | None,
                None,
                "3d, part_list, material_takeoff, horizontal_detail, section_a, section_b, "
                "elevation_top/bottom/left/right/front/back (default: 3d, elevation_front, "
                "part_list)",
            ),
            ("schedule_category", Ref | None, None, "also a schedule of this category"),
            ("sheet", bool, False, "also an assembly sheet"),
            ("titleblock", Ref | None, None, "title block of the sheet (default: the first)"),
            ("template", Ref | None, None, "view template for the 3D and section views"),
        ],
    },
    prompts=(
        prompt(
            "stairs",
            "Create stairs between two levels by component, check them, then add the railings.",
            _STAIRS_PROMPT,
            "rvt-mcp:revit_stairs",
        ),
    ),
    excluded={
        "revit-api:create_ramp": "Revit's API has no ramp creation (no Ramp class, no creation "
        "method in the 2026 API): draw the ramp in Revit; railings go on it with create_railing",
        "revit-api:create_model_text": "ModelText is created only in a family document "
        "(FamilyItemFactory.NewModelText): build a generic model family with create_family and "
        "place it",
        "revit-api:create_building_pad": "BuildingPad.Create still exists in 2026 but hosts on a "
        "topography surface, which Revit 2024 and later replace by toposolids: model the pad as a "
        "floor and edit_toposolid excavate",
        "revit-api:edit_slope_arrow": "no API edits a floor or roof sketch's slope arrow; "
        "edit_slab_shape sets point offsets instead",
        "revit-api:add_border_mullions": "CurtainGridLine.AddMullions covers grid lines only: the "
        "border mullions come from the curtain wall type",
    },
    lifts=frozenset({"rvt-mcp:revit_stairs"}),
    lint_rules=(
        (
            "W021",
            "warning",
            re.compile(r"\b(StairsEditScope|SketchEditScope)\b"),
            "an edit scope starts outside any transaction and stays open until Commit or "
            "Cancel: put its transaction inside it and Cancel it in a finally",
        ),
    ),
    selftest=(
        SelftestCheck("list_stairs_page", _stairs_page),
        SelftestCheck("list_openings_page", _openings_page),
        SelftestCheck("direct_shape_dry_run", _direct_shape_dry_run, writes=True),
    ),
    # rift-mcp selftest --tools (integration): minimal arguments, geometry far from the model
    # (400 m), names stamped; $<name> is found by the selftest's read-only probe.
    selftest_args=_SELFTEST_ARGS,
    to_check_in_revit=(
        "create_stairs straight (base Level 1, top Level 2, 3000 mm apart, riser_count 18, width "
        "1000) as a dry run: the answer gives 18 risers, riser height 166.7 mm, one run, and "
        "nothing remains in the model afterwards (the stairs edit scope is rolled back with the "
        "run's transaction group); kept: one undo entry 'Agent: ...' removes the whole stairs.",
        "create_stairs l_shape and u_shape: the two runs meet an automatic landing (landing: "
        "automatic), the second run starts at the landing on the turn side; the run line's z is "
        "taken relative to the stairs base (a stair whose base level is not at 0 is not shifted).",
        "create_stairs sketched: one run from left/right boundaries, 18 riser lines and a path, "
        "plus a landing at base_offset_mm 1500: Revit accepts the sketch, risers counted 18.",
        "create_stairs railings true: say whether Revit creates the railings inside the stairs "
        "edit, or the answer's warning sends to create_railing; and whether Revit adds default "
        "railings on its own (railings listed with railings false).",
        "create_railing on a path of 3 points on a level (height and base level right) and on a "
        "stairs host (treads and stringer).",
        "create_opening: shaft between two levels cuts the floors between; host opening in a "
        "floor and in a sloped roof (perpendicular true and false); wall opening 900 x 2100 at "
        "along 1000 mm; a beam opening with face y; list_openings lists all four with host and "
        "extents.",
        "edit_curtain_grid add_grid_lines horizontal at 1200 mm and vertical at 1500 mm on a "
        "curtain wall without grid: lines are horizontal and vertical as asked (the U/V mapping "
        "is read back, and swapped once on an empty grid); add_mullions on them; "
        "remove_segments near a point removes one segment; set_panel_types to a door panel "
        "family (pinned panels are unpinned first).",
        "get_curtain_grid panels: u_line and v_line come back from Panel.GetRefGridLines (ref "
        "parameters returned as a tuple in IronPython).",
        "create_toposolid from a boundary and 5 points (z above the level): the points' z land "
        "at level elevation + z; edit_toposolid subdivide and excavate by a floor.",
        "edit_slab_shape add_points [x, y, 300] on a floor: the point is 300 mm above the "
        "unmodified top (ModifySubElement offset semantics); set_offsets moves the nearest "
        "vertex; add_split_lines between two corners; get_slab_shape lists them.",
        "create_extrusion_roof with from_mm/to_mm and a gable profile: the reference plane is "
        "created in the level's plan, named, and the roof spans start_mm to end_mm across it.",
        "create_model_lines on a level, on a named reference plane and on three 3D points; "
        "create_reference_plane vertical and through a third point, name unique.",
        "create_direct_shape: a box, an extrusion and a closed tetrahedron mesh (solid true) "
        "in Generic Models, named; volume reported; the shape is selectable and scheduled.",
        "attach_walls top to a sloped roof then detach; edit_wall_profile set on a straight "
        "wall without a profile (SketchEditScope.StartWithNewSketch inside the run's group) and "
        "reset; dry run leaves the wall unchanged.",
        "create_wall_sweep horizontal at 900 mm, exterior, and a vertical reveal at 1200 mm; "
        "list_stacked_walls on a stacked type with one instance lists its members bottom up.",
        "create_parts on a wall then divide by a level and a sketched line; create_assembly "
        "(name applied before commit, or the warning), kept, then create_assembly_views 3d, "
        "elevation_front, part_list and a sheet.",
    ),
)
