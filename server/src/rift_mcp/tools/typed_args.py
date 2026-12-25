# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Arguments of the typed tools of M7 (ADR-042): everything a user does in Revit.

Same convention as ``typed.ARGS`` (merged into it): ``(argument, type, default or REQUIRED,
description)``; lengths in mm (``*_mm``), angles in degrees (``*_deg``), points ``[x, y, z]`` mm
(``[x, y]`` allowed where the level gives z), elements by id or name, categories by displayed or
``OST_`` name. Every list that can be long takes ``limit`` and ``offset`` (``PAGE``) and answers
``total, offset, limit, returned, truncated, next_offset, order``.
"""

from __future__ import annotations

import inspect
from typing import Any, Literal

REQUIRED = inspect.Parameter.empty

Ref = int | str
Refs = list[int | str]
Ids = list[int]
Point = list[float]
Points = list[list[float]]
Connector = dict[str, Any]

#: Pagination arguments of every list that can be long.
PAGE: list[tuple[str, Any, Any, str]] = [
    ("limit", int, 500, "maximum rows returned (1-5000); the total is still counted"),
    ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
]

M7_ARGS: dict[str, list[tuple[str, Any, Any, str]]] = {
    "create_level": [
        (
            "elevation_mm",
            float,
            REQUIRED,
            "elevation, mm, internal coordinates (internal origin; the Z of the points [x, y, z])",
        ),
        ("name", str | None, None, "level name (default: Revit's next name)"),
        ("view_plans", bool, True, "also create the floor plan and ceiling plan of the level"),
        ("plan_template", Ref | None, None, "view template applied to the floor plan created"),
        ("ceiling_template", Ref | None, None, "view template applied to the ceiling plan created"),
    ],
    "create_grid": [
        ("from_mm", Point, REQUIRED, "start point [x, y, z] mm"),
        ("to_mm", Point, REQUIRED, "end point [x, y, z] mm"),
        ("name", str | None, None, "grid name (default: Revit's next name)"),
        ("arc_through_mm", Point | None, None, "a third point for a curved grid"),
        ("type", Ref | None, None, "grid type id or name"),
    ],
    "create_wall": [
        ("from_mm", Point, REQUIRED, "start point [x, y, z] mm"),
        ("to_mm", Point, REQUIRED, "end point [x, y, z] mm"),
        ("level", Ref, REQUIRED, "base level id or name"),
        (
            "type",
            Ref | None,
            None,
            "wall type id or name (default: the document's default wall type)",
        ),
        (
            "height_mm",
            float | None,
            None,
            "unconnected height (default: 3000, ignored with top_level)",
        ),
        ("top_level", Ref | None, None, "top constraint level"),
        ("base_offset_mm", float, 0.0, "base offset from the level"),
        ("structural", bool, False, "structural wall (usage bearing)"),
        (
            "location_line",
            Literal[
                "wall_centerline",
                "core_centerline",
                "finish_exterior",
                "finish_interior",
                "core_exterior",
                "core_interior",
            ],
            "wall_centerline",
            "location line",
        ),
        ("flip", bool, False, "flip the exterior side"),
        ("arc_through_mm", Point | None, None, "a third point for a curved wall"),
    ],
    "create_floor": [
        ("boundary_mm", Points, REQUIRED, "closed polygon [[x, y], ...] mm, at least 3 points"),
        ("level", Ref, REQUIRED, "level id or name"),
        ("type", Ref | None, None, "floor type id or name (default: the document's default)"),
        ("offset_mm", float, 0.0, "height offset from the level"),
        ("structural", bool, False, "structural floor"),
        ("openings_mm", list[list[list[float]]] | None, None, "inner loops cut out of the floor"),
    ],
    "create_ceiling": [
        ("boundary_mm", Points, REQUIRED, "closed polygon [[x, y], ...] mm, at least 3 points"),
        ("level", Ref, REQUIRED, "level id or name"),
        ("type", Ref | None, None, "ceiling type id or name (default: the document's default)"),
        ("height_offset_mm", float, 2600.0, "height offset from the level"),
        ("openings_mm", list[list[list[float]]] | None, None, "inner loops cut out of the ceiling"),
    ],
    "create_roof": [
        ("boundary_mm", Points, REQUIRED, "closed footprint [[x, y], ...] mm"),
        ("level", Ref, REQUIRED, "base level id or name"),
        ("type", Ref | None, None, "roof type id or name"),
        ("offset_mm", float, 0.0, "base offset from the level"),
        ("slope_deg", float | None, None, "slope of every edge marked slope_edges (default: flat)"),
        (
            "slope_edges",
            list[int] | None,
            None,
            "indexes of the footprint edges that define a slope (default: all when slope_deg is "
            "given)",
        ),
        ("overhang_mm", float, 0.0, "overhang applied to the footprint before creation"),
    ],
    "place_family_instance": [
        ("type", Ref, REQUIRED, "family type id or name"),
        ("family", Ref | None, None, "family, to disambiguate a type name"),
        (
            "at_mm",
            Point,
            REQUIRED,
            "insertion point [x, y, z] mm (z relative to the level when level is given)",
        ),
        ("level", Ref | None, None, "level id or name (default: nearest level below z)"),
        (
            "host",
            int | None,
            None,
            "host element id (wall, floor, ceiling, roof) for hosted families",
        ),
        (
            "face",
            Literal["auto", "top", "bottom", "nearest"],
            "auto",
            "host face for face-based families (a wall: nearest, its side)",
        ),
        ("view", Ref | None, None, "view for view-specific (2D) families"),
        ("rotation_deg", float, 0.0, "rotation around the vertical axis"),
        ("flip_hand", bool, False, "flip hand"),
        ("flip_facing", bool, False, "flip facing"),
        ("structural", bool, False, "structural usage (columns, framing families)"),
    ],
    "transform_elements": [
        ("element_ids", Ids, REQUIRED, "elements to transform"),
        ("operation", Literal["move", "rotate", "mirror", "pin", "unpin"], REQUIRED, "what to do"),
        ("by_mm", Point | None, None, "move: translation [dx, dy, dz] mm"),
        ("angle_deg", float | None, None, "rotate: angle, counter-clockwise seen from above"),
        (
            "center_mm",
            Point | None,
            None,
            "rotate: centre (default: centre of the elements' bounding box)",
        ),
        ("axis", Literal["z", "x", "y"], "z", "rotate: axis"),
        ("mirror_from_mm", Point | None, None, "mirror: a point of the mirror plane"),
        ("mirror_to_mm", Point | None, None, "mirror: a second point of the vertical mirror plane"),
        (
            "copy",
            bool,
            False,
            "move, rotate, mirror: keep the originals and transform copies (new ids returned)",
        ),
    ],
    "join_elements": [
        (
            "element_ids",
            Ids,
            REQUIRED,
            "two or more elements; joined pairwise in order with the first one",
        ),
        (
            "action",
            Literal["join", "unjoin", "switch_order"],
            "join",
            "join geometry, unjoin it, or switch the join order of a pair",
        ),
        (
            "pairs",
            list[list[int]] | None,
            None,
            "[[a, b], ...] explicit pairs instead of element_ids",
        ),
    ],
    "hide_elements": [
        ("element_ids", Ids, REQUIRED, "elements"),
        (
            "action",
            Literal["hide", "isolate", "unhide", "reset"],
            REQUIRED,
            "hide or isolate them, unhide them, or reset the temporary mode of the view",
        ),
        ("view", Ref | None, None, "view id or name (default: active view)"),
        (
            "temporary",
            bool,
            True,
            "temporary hide/isolate (view mode) rather than permanent hiding",
        ),
    ],
    "change_element_type": [
        ("element_ids", Ids, REQUIRED, "elements whose type changes"),
        ("to_type", Ref, REQUIRED, "type id or name of the same category"),
        ("family", Ref | None, None, "family of to_type, to disambiguate a name"),
    ],
    "create_group": [
        ("element_ids", Ids, REQUIRED, "two or more elements"),
        ("name", str | None, None, "name of the group type (default: Revit's)"),
        (
            "kind",
            Literal["model", "detail"],
            "model",
            "model group or detail group (view-specific elements)",
        ),
    ],
    "set_element_phase": [
        ("element_ids", Ids, REQUIRED, "elements"),
        ("phase_created", Ref | None, None, "phase id or name"),
        (
            "phase_demolished",
            Ref | Literal["none"] | None,
            None,
            "phase id or name, or 'none' to clear",
        ),
    ],
    "set_element_workset": [
        ("element_ids", Ids, REQUIRED, "elements"),
        ("workset", Ref, REQUIRED, "user workset id or name"),
    ],
    "list_rooms": [
        ("level", Ref | None, None, "only this level"),
        ("phase", Ref | None, None, "only this phase (default: every phase)"),
        (
            "status",
            Literal["all", "placed", "unplaced", "not_enclosed", "redundant"],
            "all",
            "room status",
        ),
        ("include_parameters", bool, False, "also return every parameter of each room"),
        ("names", list[str] | None, None, "with include_parameters: only these parameter names"),
    ]
    + PAGE,
    "create_room": [
        ("level", Ref, REQUIRED, "level id or name"),
        ("at_mm", Point | None, None, "placement point [x, y] mm (omit with all_enclosed)"),
        ("name", str | None, None, "room name"),
        ("number", str | None, None, "room number (default: Revit's next number)"),
        ("phase", Ref | None, None, "phase id or name (default: the level's plan view phase)"),
        ("kind", Literal["room", "space"], "room", "a room or an MEP space"),
        (
            "all_enclosed",
            bool,
            False,
            "create one room (or space) in every enclosed circuit of the level that has none",
        ),
        (
            "max_created",
            int,
            500,
            "all_enclosed: refuse, before anything is kept, to create more rooms than this",
        ),
    ],
    "create_room_separator": [
        ("points_mm", Points, REQUIRED, "polyline [[x, y], ...] mm, at least 2 points"),
        ("view", Ref | None, None, "plan view id or name (default: active view)"),
        ("kind", Literal["room", "space", "area"], "room", "room, space or area boundary lines"),
    ],
    "get_room_boundaries": [
        ("rooms", Refs, REQUIRED, "room ids, unique ids, numbers or names"),
        (
            "location",
            Literal["finish", "center", "core_center", "core_boundary"],
            "finish",
            "boundary location",
        ),
        ("include_openings", bool, False, "also list the doors and windows of the bounding walls"),
        (
            "max_points",
            int,
            64,
            "a curved segment (not a line) returns points_mm, at most this many points (3-1000)",
        ),
    ],
    "get_room_finishes": [
        ("rooms", Refs | None, None, "room ids, numbers or names (default: every placed room)"),
        ("level", Ref | None, None, "only rooms of this level"),
        (
            "include_materials",
            bool,
            True,
            "materials of the bounding faces (walls, floor, ceiling) with areas",
        ),
    ]
    + PAGE,
    "list_areas": [
        ("scheme", Ref | None, None, "area scheme id or name"),
        ("level", Ref | None, None, "only this level"),
        ("include_parameters", bool, False, "also return every parameter of each area"),
        ("names", list[str] | None, None, "with include_parameters: only these parameter names"),
        (
            "include_boundaries",
            bool,
            False,
            "also return the boundary loops of each area, as get_room_boundaries gives them",
        ),
    ]
    + PAGE,
    "create_area": [
        ("view", Ref, REQUIRED, "area plan view id or name"),
        ("at_mm", Point, REQUIRED, "placement point [x, y] mm"),
        ("name", str | None, None, "area name"),
        ("number", str | None, None, "area number"),
    ],
    "tag_elements": [
        ("element_ids", Ids | None, None, "elements to tag (or use category)"),
        ("category", str | None, None, "tag every element of this category visible in the view"),
        ("view", Ref | None, None, "view id or name (default: active view)"),
        (
            "tag_type",
            Ref | None,
            None,
            "tag family type id or name (default: the first loaded tag of the category)",
        ),
        ("leader", bool, False, "add a leader"),
        ("orientation", Literal["horizontal", "vertical"], "horizontal", "tag orientation"),
        (
            "offset_mm",
            Point | None,
            None,
            "tag head offset from the element's tag point [dx, dy] mm",
        ),
        ("skip_tagged", bool, True, "skip elements already tagged in the view"),
        ("limit", int, 2000, "maximum tags placed in one call"),
    ],
    "find_empty_tags": [
        ("view", Ref | None, None, "view id or name (default: every view)"),
        ("category", str | None, None, "only tags of this category"),
    ]
    + PAGE,
    "create_text_note": [
        ("view", Ref, REQUIRED, "view id or name"),
        ("at_mm", Point, REQUIRED, "anchor point [x, y] mm in the view's plane"),
        ("text", str, REQUIRED, "text (line breaks allowed)"),
        ("type", Ref | None, None, "text type id or name (default: the document's default)"),
        ("width_mm", float | None, None, "wrapping width on paper (default: unwrapped)"),
        ("rotation_deg", float, 0.0, "rotation"),
        ("align", Literal["left", "center", "right"], "left", "horizontal alignment"),
        ("leader_to_mm", Point | None, None, "add a leader whose end is this point"),
    ],
    "create_dimension": [
        ("view", Ref, REQUIRED, "view id or name"),
        (
            "element_ids",
            Ids | None,
            None,
            "elements to dimension, in order (walls, grids, levels, columns, families)",
        ),
        (
            "reference",
            Literal["auto", "center", "faces", "both", "exterior", "interior"],
            "auto",
            "which references of each element. auto (default): a wall by its two faces, any other "
            "element by its centre; center: centreline (a wall gives none in its view geometry: "
            "refused); faces: the two faces; both: centre and faces; exterior or interior: one "
            "face of each wall (other elements: their centre). The receipt says the reference "
            "used for each element",
        ),
        (
            "references",
            list[dict[str, Any]] | None,
            None,
            "[{id, kind: auto|center|face|grid|level|point, index?; kind defaults to auto: a wall "
            "by its faces, anything else by its centre}] explicit references instead of "
            "element_ids",
        ),
        ("kind", Literal["aligned", "linear", "angular", "radial"], "aligned", "dimension kind"),
        (
            "line_from_mm",
            Point | None,
            None,
            "a point of the dimension line (default: offset_mm from the first reference)",
        ),
        ("line_to_mm", Point | None, None, "a second point giving the dimension line direction"),
        ("offset_mm", float, 1000.0, "offset of the dimension line from the references, model mm"),
        ("type", Ref | None, None, "dimension type id or name (default: the document's default)"),
    ],
    "find_undimensioned_elements": [
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("category", str, REQUIRED, "category name"),
    ]
    + PAGE,
    "create_detail_lines": [
        ("view", Ref, REQUIRED, "view id or name"),
        (
            "points_mm",
            Points,
            REQUIRED,
            "polyline [[x, y], ...] mm in the view's plane, at least 2 points",
        ),
        ("closed", bool, False, "close the polyline"),
        ("line_style", Ref | None, None, "line style (Lines subcategory) id or name"),
        ("arc_through_mm", Point | None, None, "with exactly 2 points: a third point for an arc"),
    ],
    "create_filled_region": [
        ("view", Ref, REQUIRED, "view id or name"),
        (
            "boundary_mm",
            list[list[list[float]]],
            REQUIRED,
            "one or more closed loops [[[x, y], ...], ...] mm",
        ),
        ("type", Ref | None, None, "filled region type id or name (default: the first)"),
        ("line_style", Ref | None, None, "boundary line style id or name"),
    ],
    "list_keynotes": [
        ("prefix", str | None, None, "only keys starting with this prefix"),
        ("contains", str | None, None, "text filter on key or text"),
    ]
    + PAGE,
    "set_element_keynote": [
        ("element_ids", Ids, REQUIRED, "elements"),
        ("key", str | Literal["none"], REQUIRED, "keynote key (list_keynotes), or 'none' to clear"),
        (
            "scope",
            Literal["element", "type", "material"],
            "element",
            "element keynote, type keynote or material keynote",
        ),
        ("material", Ref | None, None, "with scope material: the material"),
    ],
    "get_element_geometry": [
        ("element_ids", Ids, REQUIRED, "elements"),
        (
            "detail",
            list[Literal["box", "centroid", "area", "volume", "solids", "vertices", "complexity"]],
            ["box", "centroid"],
            "what to compute",
        ),
        ("view", Ref | None, None, "box: relative to this view (default: model)"),
        ("detail_level", Literal["coarse", "medium", "fine"], "fine", "geometry detail level"),
        ("include_transform", bool, False, "box: also the element's transform"),
        ("vertices_limit", int, 200, "vertices: at most this many points per element"),
    ],
    "measure_distance": [
        ("from_ref", int | list[float], REQUIRED, "element id or point [x, y, z] mm"),
        ("to_ref", int | list[float], REQUIRED, "element id or point [x, y, z] mm"),
        (
            "method",
            Literal["geometry", "bounding_box", "location"],
            "geometry",
            "shortest distance between solids, boxes or location curves/points",
        ),
    ],
    "find_elements_in_volume": [
        ("min_mm", Point | None, None, "box corner [x, y, z] mm (or use room)"),
        ("max_mm", Point | None, None, "opposite box corner"),
        ("room", Ref | None, None, "use the bounding box of this room"),
        ("categories", list[str] | None, None, "only these categories"),
        (
            "mode",
            Literal["intersects", "inside"],
            "intersects",
            "elements intersecting the box, or fully inside",
        ),
    ]
    + PAGE,
    "find_overlapping_elements": [
        ("category", str, REQUIRED, "category name"),
        ("view", Ref | None, None, "only what this view shows"),
        ("tolerance_mm", float, 1.0, "boxes closer than this count as overlapping"),
        (
            "method",
            Literal["bounding_box", "solids"],
            "bounding_box",
            "box intersection, or solid intersection of the box candidates",
        ),
    ]
    + PAGE,
    "find_clashes": [
        ("category_a", str, REQUIRED, "first category"),
        ("category_b", str, REQUIRED, "second category"),
        ("view", Ref | None, None, "only what this view shows"),
        ("element_ids_a", Ids | None, None, "restrict the first set"),
        ("element_ids_b", Ids | None, None, "restrict the second set"),
        ("tolerance_mm", float, 0.0, "ignore intersections thinner than this"),
        (
            "method",
            Literal["solids", "bounding_box"],
            "solids",
            "solid intersection (box pre-filter), or boxes only",
        ),
        ("budget_s", int, 30, "stop after this many seconds; coverage says partial"),
    ]
    + PAGE,
    "cast_ray": [
        ("origin_mm", Point, REQUIRED, "origin [x, y, z] mm"),
        ("direction", list[float], REQUIRED, "direction [dx, dy, dz] (normalised by the tool)"),
        ("view", Ref | None, None, "a 3D view (default: the first 3D view)"),
        ("categories", list[str] | None, None, "only hits on these categories"),
        ("max_distance_mm", float | None, None, "ignore hits beyond this distance"),
        ("limit", int, 10, "nearest hits returned"),
    ],
    "list_worksets": [
        (
            "kind",
            Literal["user", "all"],
            "user",
            "user worksets, or every kind (views, families, standards)",
        ),
        ("include_counts", bool, False, "count the elements of each workset"),
    ],
    "list_phases": [],
    "list_groups": [
        ("kind", Literal["all", "model", "detail", "attached"], "all", "group kind"),
        (
            "group",
            Ref | None,
            None,
            "one group instance id or type name: its members are listed, paged",
        ),
        ("include_members", bool, False, "member ids of every group (capped by limit)"),
    ]
    + PAGE,
    "list_assemblies": [
        (
            "assembly",
            Ref | None,
            None,
            "one assembly instance id or type name: its members are listed, paged",
        ),
        ("include_members", bool, False, "member ids of every assembly (capped by limit)"),
    ]
    + PAGE,
    "list_selection_sets": [
        (
            "set",
            Ref | None,
            None,
            "one saved selection id or name: its element ids are listed, paged",
        ),
    ]
    + PAGE,
    "save_selection_set": [
        ("name", str, REQUIRED, "name of the saved selection"),
        ("element_ids", Ids | None, None, "elements (default: the current Revit selection)"),
        ("overwrite", bool, False, "replace a saved selection of that name"),
    ],
    "get_selection": [
        ("include_parameters", bool, False, "also return the parameters of each selected element"),
    ]
    + PAGE,
    "list_revisions": [
        ("include_sheets", bool, True, "sheets each revision is assigned to"),
    ]
    + PAGE,
    "create_revision": [
        ("description", str, REQUIRED, "revision description"),
        ("date", str | None, None, "revision date, free text"),
        ("issued_by", str | None, None, "issued by"),
        ("issued_to", str | None, None, "issued to"),
        (
            "numbering",
            Literal["numeric", "alphanumeric", "none"],
            "numeric",
            "numbering (Revit 2022+: numbering sequence)",
        ),
        (
            "visibility",
            Literal["cloud_and_tag", "tag", "hidden"],
            "cloud_and_tag",
            "revision cloud visibility",
        ),
    ],
    "set_sheet_revisions": [
        ("sheets", Refs, REQUIRED, "sheet numbers, names or ids"),
        ("add", Refs | None, None, "revisions to assign (id, sequence number or description)"),
        (
            "remove",
            Refs | None,
            None,
            "revisions to remove (only those assigned by hand, not by clouds)",
        ),
    ],
    "set_project_info": [
        (
            "fields",
            dict[str, Any] | None,
            None,
            "{name, number, client, address, status, issue_date, author, building_name, "
            "organization_name, organization_description}: only the keys given change",
        ),
        (
            "parameters",
            list[dict[str, Any]] | None,
            None,
            "[{parameter, value}] other Project Information parameters",
        ),
    ],
    "get_project_coordinates": [
        (
            "link",
            Ref | None,
            None,
            "a Revit or CAD link: its instance and total transforms and its origins in host "
            "coordinates",
        ),
        ("include_locations", bool, True, "named project locations (sites)"),
    ],
    "set_project_base_point": [
        ("point", Literal["base", "survey"], "base", "project base point or survey point"),
        ("east_mm", float | None, None, "E/W"),
        ("north_mm", float | None, None, "N/S"),
        ("elevation_mm", float | None, None, "elevation"),
        ("angle_to_true_north_deg", float | None, None, "base point only"),
        ("clipped", bool | None, None, "clipped state"),
    ],
    "get_model_statistics": [
        (
            "categories",
            list[str] | None,
            None,
            "only these categories (default: every model and annotation category with elements)",
        ),
        ("include_types", bool, False, "also count types per category"),
        ("include_views", bool, True, "views, sheets, schedules, families, warnings totals"),
    ],
    "create_view": [
        (
            "view_type",
            Literal[
                "floor_plan",
                "ceiling_plan",
                "area_plan",
                "structural_plan",
                "section",
                "elevation",
                "drafting",
                "3d",
            ],
            REQUIRED,
            "view kind (legend is refused: duplicate an existing legend with run_modify)",
        ),
        ("name", str | None, None, "view name (default: Revit's)"),
        ("level", Ref | None, None, "plans: the level"),
        ("scheme", Ref | None, None, "area_plan: the area scheme"),
        ("template", Ref | None, None, "view template applied after creation"),
        ("scale", int | None, None, "scale denominator (e.g. 50 for 1:50)"),
        ("type", Ref | None, None, "view family type id or name (default: the first of the kind)"),
        (
            "section_box",
            dict[str, Any] | None,
            None,
            "section: {from_mm: [x, y, z], to_mm: [x, y, z], depth_mm, bottom_mm, top_mm}; it cuts "
            "on the line and looks to the left of from -> to, depth_mm far",
        ),
        ("elevation_at_mm", Point | None, None, "elevation: marker position"),
        (
            "direction",
            Literal["north", "south", "east", "west"],
            "south",
            "elevation: which marker index/direction to create",
        ),
        ("perspective", bool, False, "3d: perspective instead of isometric"),
    ],
    "create_callout": [
        ("parent_view", Ref, REQUIRED, "parent plan, section or elevation"),
        ("min_mm", Point, REQUIRED, "callout rectangle corner [x, y] mm in the parent's plane"),
        ("max_mm", Point, REQUIRED, "opposite corner"),
        ("name", str | None, None, "callout view name"),
        (
            "type",
            Literal["same", "detail", "drafting"],
            "same",
            "same kind as the parent, a detail view, or a reference to a drafting view",
        ),
        ("template", Ref | None, None, "view template applied after creation"),
    ],
    "set_view_properties": [
        ("views", Refs, REQUIRED, "view ids or names"),
        ("scale", int | None, None, "scale denominator"),
        (
            "crop",
            dict[str, Any] | None,
            None,
            "{enabled, visible, min_mm: [x, y], max_mm: [x, y]} or {fit_element_ids: [...], "
            "padding_mm}",
        ),
        ("phase", Ref | None, None, "phase id or name"),
        ("phase_filter", Ref | None, None, "phase filter id or name"),
        ("detail_level", Literal["coarse", "medium", "fine"] | None, None, "detail level"),
        (
            "discipline",
            Literal[
                "architectural",
                "structural",
                "mechanical",
                "electrical",
                "plumbing",
                "coordination",
            ]
            | None,
            None,
            "discipline",
        ),
        (
            "display_style",
            Literal[
                "wireframe",
                "hidden_line",
                "shading",
                "shading_with_edges",
                "consistent_colors",
                "realistic",
            ]
            | None,
            None,
            "visual style",
        ),
        ("name", str | None, None, "rename (one view only)"),
        ("title_on_sheet", str | None, None, "title on sheet"),
    ],
    "duplicate_sheet": [
        ("sheet", Ref, REQUIRED, "sheet number, name or id"),
        ("number", str, REQUIRED, "new sheet number"),
        ("name", str | None, None, "new sheet name (default: same name)"),
        (
            "views",
            Literal["none", "references", "duplicates", "with_detailing"],
            "none",
            "viewports: none, the same views when placeable, duplicated views, or duplicated with "
            "detailing",
        ),
        ("include_schedules", bool, True, "copy schedule placements"),
        ("include_parameters", bool, True, "copy the sheet's and title block's parameter values"),
    ],
    "get_sheet_layout": [
        ("sheet", Ref, REQUIRED, "sheet number, name or id"),
    ]
    + PAGE,
    "arrange_viewports": [
        ("sheet", Ref, REQUIRED, "sheet number, name or id"),
        (
            "positions",
            list[dict[str, Any]] | None,
            None,
            "[{viewport or view, x_mm, y_mm}] centre positions on the sheet",
        ),
        (
            "align",
            Literal["left", "right", "top", "bottom", "center_x", "center_y", "center"] | None,
            None,
            "align viewports to the reference viewport instead",
        ),
        ("reference", Ref | None, None, "align: the viewport or view that does not move"),
        (
            "viewports",
            Refs | None,
            None,
            "align: the viewports or views to move (default: every other viewport)",
        ),
        (
            "box_type",
            Literal["box", "model"],
            "box",
            "align on the viewport box or on the model extents",
        ),
    ],
    "create_sheet_set": [
        ("name", str, REQUIRED, "name of the view/sheet set"),
        ("views", Refs, REQUIRED, "sheet numbers, view ids or names"),
        ("overwrite", bool, False, "replace a set of that name"),
    ],
    "list_export_setups": [
        (
            "kind",
            Literal["all", "print", "sheet_set", "dwg", "dgn", "dwf"],
            "all",
            "print settings, view/sheet sets, or export setups",
        ),
    ]
    + PAGE,
    "analyze_view_names": [
        (
            "scope",
            list[Literal["views", "sheets", "levels", "grids"]],
            ["views", "sheets"],
            "what to analyse",
        ),
        (
            "pattern",
            str | None,
            None,
            "a naming rule given by the user (regular expression); default: the dominant pattern "
            "inferred",
        ),
        ("suggest", bool, False, "propose a corrected name for each outlier"),
    ]
    + PAGE,
    "set_material_properties": [
        ("material", Ref, REQUIRED, "material id or name"),
        (
            "identity",
            dict[str, Any] | None,
            None,
            "{description, class, comments, manufacturer, model, cost, url, keywords, mark}: only "
            "the keys given change",
        ),
        ("color", str | list[int] | None, None, "#RRGGBB or [r, g, b] (shading)"),
        ("transparency", int | None, None, "0-100"),
        ("shininess", int | None, None, "0-128"),
        ("smoothness", int | None, None, "0-100"),
        (
            "surface_pattern",
            dict[str, Any] | None,
            None,
            "{foreground, background, foreground_color, background_color} fill pattern names or "
            "ids",
        ),
        ("cut_pattern", dict[str, Any] | None, None, "same keys for the cut pattern"),
        ("use_render_appearance", bool | None, None, "shading follows the rendering appearance"),
    ],
    "set_material_assets": [
        ("material", Ref, REQUIRED, "material id or name"),
        (
            "thermal",
            dict[str, Any] | None,
            None,
            "{from_asset?, name?, conductivity_w_mk, density_kg_m3, specific_heat_j_kgk, "
            "emissivity, permeability, porosity, reflectivity, resistivity}: created when "
            "missing, only the keys given change",
        ),
        (
            "structural",
            dict[str, Any] | None,
            None,
            "{from_asset?, name?, class: generic|concrete|wood|metal|plastic|gas|liquid, "
            "young_modulus_mpa, poisson, shear_modulus_mpa, density_kg_m3, "
            "thermal_expansion_per_c, yield_mpa, tensile_mpa}",
        ),
    ],
    "get_material_quantities": [
        ("materials", Refs | None, None, "material ids or names (default: every material used)"),
        ("contains", str | None, None, "material name filter"),
        ("categories", list[str] | None, None, "only these categories"),
        ("view", Ref | None, None, "only what this view shows"),
        (
            "group_by",
            Literal["material", "category", "material_category", "element"],
            "material_category",
            "aggregation",
        ),
    ]
    + PAGE,
    "get_element_relationships": [
        ("element_ids", Ids, REQUIRED, "elements"),
        (
            "relations",
            list[
                Literal[
                    "host",
                    "hosted",
                    "group",
                    "assembly",
                    "owner_view",
                    "design_option",
                    "nested",
                    "joined",
                    "dependents",
                    "tags",
                    "dimensions",
                    "schedules",
                    "links",
                    "workset",
                    "phase",
                ]
            ]
            | None,
            None,
            "relations to read (default: all)",
        ),
        ("limit", int, 100, "ids kept per relation"),
    ],
    "audit_families": [
        (
            "sections",
            list[
                Literal[
                    "unused",
                    "in_place",
                    "duplicates",
                    "oversized",
                    "nested",
                    "shared",
                    "missing_types",
                    "non_standard_names",
                ]
            ]
            | None,
            None,
            "sections to compute (default: all)",
        ),
        ("category", str | None, None, "only families of this category"),
        ("limit_per_section", int, 200, "rows kept per section"),
        ("offset", int, 0, "rows skipped in every section"),
        ("budget_s", int, 60, "stop after this many seconds; coverage says partial"),
    ],
    "import_cad": [
        (
            "path",
            str,
            REQUIRED,
            "absolute path of a .dwg, .dxf, .dgn, .sat or .skp file (read by Revit)",
        ),
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("link", bool, True, "link the file (default) rather than import it"),
        ("placement", Literal["origin", "center", "shared", "base_point"], "origin", "positioning"),
        ("unit", Literal["auto", "mm", "cm", "m", "inch", "foot"], "auto", "source units"),
        ("colors", Literal["preserve", "black_white", "invert"], "preserve", "colour mode"),
        ("layers", Literal["all", "visible"], "all", "layers imported"),
        ("this_view_only", bool, False, "visible in the view only (2D)"),
    ],
    "list_links": [
        (
            "kind",
            Literal["all", "revit", "cad"],
            "all",
            "Revit links, CAD links and imports, or both",
        ),
        (
            "link",
            Ref | None,
            None,
            "one link type or instance: its instances, state, path, workset, position",
        ),
    ]
    + PAGE,
    "acquire_shared_coordinates": [
        (
            "link",
            Ref,
            REQUIRED,
            "Revit or CAD link instance id or name whose shared coordinates the host takes",
        ),
    ],
    "create_column": [
        ("type", Ref, REQUIRED, "column type id or name"),
        ("family", Ref | None, None, "family, to disambiguate a type name"),
        ("at_mm", Point, REQUIRED, "base point [x, y] mm"),
        ("level", Ref, REQUIRED, "base level"),
        ("top_level", Ref | None, None, "top level (default: the level above, else height_mm)"),
        ("height_mm", float | None, None, "height when no top level"),
        ("base_offset_mm", float, 0.0, "base offset"),
        ("top_offset_mm", float, 0.0, "top offset"),
        ("rotation_deg", float, 0.0, "rotation"),
        ("structural", bool, True, "structural column (false: architectural column family)"),
        ("slanted_to_mm", Point | None, None, "slanted column: top point [x, y, z]"),
    ],
    "create_beam": [
        ("type", Ref, REQUIRED, "structural framing type id or name"),
        ("family", Ref | None, None, "family, to disambiguate a type name"),
        ("from_mm", Point, REQUIRED, "start [x, y, z] mm"),
        ("to_mm", Point, REQUIRED, "end [x, y, z] mm"),
        ("level", Ref | None, None, "reference level (default: nearest below)"),
        (
            "usage",
            Literal["beam", "brace", "girder", "joist", "purlin", "other"],
            "beam",
            "structural usage",
        ),
        (
            "z_justification",
            Literal["top", "center", "origin", "bottom"],
            "top",
            "vertical justification",
        ),
        ("rotation_deg", float, 0.0, "cross-section rotation"),
    ],
    "create_foundation": [
        (
            "kind",
            Literal["isolated", "wall", "slab"],
            REQUIRED,
            "isolated footing, wall foundation or foundation slab",
        ),
        ("type", Ref | None, None, "foundation type id or name (default: the first of the kind)"),
        ("at_mm", Point | None, None, "isolated: point [x, y, z] mm"),
        ("under_column", int | None, None, "isolated: place under this column instead"),
        ("wall", int | None, None, "wall: the wall id"),
        ("boundary_mm", Points | None, None, "slab: closed polygon [[x, y], ...] mm"),
        ("level", Ref | None, None, "level (default: lowest level, or the wall's base level)"),
        ("rotation_deg", float, 0.0, "isolated: rotation"),
    ],
    "create_rebar": [
        ("host", int, REQUIRED, "concrete host element id"),
        ("bar_type", Ref | None, None, "rebar bar type id or name (default: the first)"),
        (
            "shape",
            Literal["straight", "stirrup"] | str,
            "straight",
            "straight bar, closed stirrup, or a rebar shape name",
        ),
        (
            "layout",
            Literal[
                "single",
                "fixed_number",
                "maximum_spacing",
                "number_with_spacing",
                "minimum_clear_spacing",
            ],
            "single",
            "layout rule",
        ),
        ("count", int | None, None, "number of bars"),
        ("spacing_mm", float | None, None, "spacing"),
        ("cover_mm", float | None, None, "cover (default: the host's cover)"),
        (
            "plane",
            Literal["along_length", "along_width", "section"],
            "along_length",
            "placement plane relative to the host",
        ),
        ("hook_start", Ref | None, None, "hook type at start"),
        ("hook_end", Ref | None, None, "hook type at end"),
    ],
    "list_rebar": [
        ("host", int | None, None, "only rebar of this host"),
        ("view", Ref | None, None, "only what this view shows"),
        ("bar_type", Ref | None, None, "only this bar type"),
    ]
    + PAGE,
    "list_structural_loads": [
        ("host", int | None, None, "only loads on this element"),
        ("kind", Literal["all", "point", "line", "area"], "all", "load kind"),
        ("load_case", Ref | None, None, "only this load case"),
    ]
    + PAGE,
    "set_structural_load": [
        ("load", int, REQUIRED, "load element id"),
        (
            "force_kn",
            list[float] | None,
            None,
            "[fx, fy, fz] kN (point) or kN/m (line) or kN/m2 (area)",
        ),
        ("moment_knm", list[float] | None, None, "[mx, my, mz] kN.m"),
        ("load_case", Ref | None, None, "load case id or name"),
        ("is_reaction", bool | None, None, "reaction flag"),
    ],
    "get_structural_joins": [
        ("element_ids", Ids | None, None, "framing and columns to audit (default: all)"),
        ("unjoined_only", bool, False, "only elements whose ends touch nothing"),
    ]
    + PAGE,
    "list_mep_systems": [
        ("domain", Literal["all", "mechanical", "piping", "electrical"], "all", "system domain"),
        (
            "system",
            Ref | None,
            None,
            "one system id or name: members, terminals, base equipment, open connectors",
        ),
        (
            "include_members",
            bool,
            False,
            "member ids (paged with limit/offset when system is given)",
        ),
    ]
    + PAGE,
    "get_mep_connectors": [
        ("element_ids", Ids, REQUIRED, "MEP elements"),
    ],
    "find_mep_disconnects": [
        ("domain", Literal["all", "mechanical", "piping", "electrical"], "all", "domain"),
        ("view", Ref | None, None, "only what this view shows"),
        ("categories", list[str] | None, None, "only these categories"),
    ]
    + PAGE,
    "create_mep_segment": [
        ("kind", Literal["duct", "pipe", "cable_tray", "conduit"], REQUIRED, "what to create"),
        ("from_mm", Point | None, None, "start [x, y, z] mm (or use from_connector)"),
        (
            "from_connector",
            Connector | None,
            None,
            "start at an open connector {element_id, index?}; size and system type follow it",
        ),
        ("to_mm", Point, REQUIRED, "end [x, y, z] mm"),
        ("type", Ref | None, None, "duct/pipe/tray/conduit type id or name (default: the first)"),
        (
            "system_type",
            Ref | None,
            None,
            "duct or piping system type (default: the first of the domain)",
        ),
        ("level", Ref | None, None, "reference level (default: nearest below)"),
        ("diameter_mm", float | None, None, "round duct, pipe, conduit"),
        ("width_mm", float | None, None, "rectangular duct, cable tray"),
        ("height_mm", float | None, None, "rectangular duct, cable tray"),
        ("connect", bool, True, "connect to an open connector found at either end"),
    ],
    "create_mep_fitting": [
        ("kind", Literal["elbow", "tee", "union", "cross", "transition"], REQUIRED, "fitting kind"),
        (
            "connectors",
            list[Connector],
            REQUIRED,
            "[{element_id, index?}] connectors joined by the fitting (2 for "
            "elbow/union/transition, 3 tee, 4 cross)",
        ),
    ],
    "connect_mep_elements": [
        ("from_connector", Connector, REQUIRED, "{element_id, index?}"),
        ("to_connector", Connector, REQUIRED, "{element_id, index?}; same domain required"),
    ],
    "set_mep_system": [
        ("element_ids", Ids, REQUIRED, "MEP elements"),
        (
            "system",
            Ref | None,
            None,
            "existing duct or piping system to add them to (default: only report their current "
            "systems)",
        ),
        (
            "system_type",
            Ref | None,
            None,
            "change the system classification of elements that have none",
        ),
    ],
    "get_panel_schedule": [
        ("panel", Ref, REQUIRED, "electrical panel id or name"),
    ]
    + PAGE,
}
