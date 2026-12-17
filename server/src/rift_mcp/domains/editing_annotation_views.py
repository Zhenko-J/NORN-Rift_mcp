# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``editing_annotation_views`` (ADR-043): the editing, annotating and view gestures
that still had no typed tool.

Editing: trim/extend, split, offset and scale linear elements, align, array, match properties,
copy to views or levels. Annotation: spot elevations and coordinates, revision clouds, line-based
detail families, edits of text notes, dimensions and tags, 2D/3D extents and bubbles of datums.
Views: plan view range and underlay, 3D orientation, section box and lock, duplication (with
detailing, dependent, legends), crop shapes, annotation crop and scope box, colour fill schemes
and legends, temporary view modes, viewport types and titles, title blocks and guide grids,
keynote legends; plus the reads that go with them. Every write is a typed write: dry run by
default, one undo entry, a change receipt. What Revit's API cannot do is refused with a message
naming the way to do it (spot slopes, repeating details, matchlines, view references, guide grid
creation, witness line gaps, an empty legend).
"""

from __future__ import annotations

from typing import Any, Literal

from ..fragment import PAGE, REQUIRED, Fragment, Ids, Point, Points, Ref, Refs, read, write

_Level = dict[str, Any] | None
_PLANE = (
    "{level: id, name, 'current', 'above', 'below' or 'unlimited', offset_mm}; "
    "only the keys given change"
)

ARGS: dict[str, list[tuple[str, Any, Any, str]]] = {
    # ---- editing ----------------------------------------------------------------------------
    "reshape_elements": [
        (
            "operation",
            Literal["trim_corner", "extend_to", "split", "offset", "scale"],
            REQUIRED,
            "trim_corner: two straight elements to their corner; extend_to: each element's nearer "
            "end to a boundary; split: one element at points; offset: copies (or moves) at a "
            "distance in plan; scale: lengths about a point, and images",
        ),
        (
            "element_ids",
            Ids,
            REQUIRED,
            "walls, model or detail lines, beams, ducts, pipes, cable trays, conduits (and images "
            "for scale)",
        ),
        ("boundary", Ref | None, None, "extend_to: a straight grid, reference plane, wall or line"),
        ("boundary_mm", Points | None, None, "extend_to: two points [[x, y], [x, y]] mm instead"),
        ("at_mm", Points | None, None, "split: points [[x, y, z], ...] mm on the element (<= 50)"),
        (
            "distance_mm",
            float | None,
            None,
            "offset: distance; positive to the left of each element's direction, seen from above",
        ),
        ("copy", bool, True, "offset: make copies (false moves the elements)"),
        ("factor", float | None, None, "scale: factor (2 doubles the length, 0.5 halves it)"),
        (
            "center_mm",
            Point | None,
            None,
            "scale: base point [x, y] mm (default: each element's midpoint)",
        ),
        ("tolerance_mm", float, 10.0, "split: how far a point may lie from the element"),
    ],
    "align_elements": [
        ("element_ids", Ids, REQUIRED, "elements to move onto the reference line (in plan)"),
        (
            "reference",
            Ref | None,
            None,
            "a straight grid, reference plane, wall, line or beam to align to",
        ),
        ("reference_mm", Points | None, None, "two points [[x, y], [x, y]] mm instead (no lock)"),
        (
            "align_by",
            Literal["center", "near_edge", "far_edge", "wall_face"],
            "center",
            "what of each element lands on the reference: its location (family instance: its "
            "location point; walls: location line; the box centre only when it has neither), "
            "the nearer or farther edge of its box, or a wall face",
        ),
        ("wall_face", Literal["exterior", "interior"], "exterior", "align_by wall_face: which"),
        (
            "reference_face",
            Literal["location", "exterior", "interior"],
            "location",
            "a wall given as reference: align to its location line (cannot be locked: Revit gives "
            "no reference for it) or to one of its faces (can be locked)",
        ),
        (
            "lock",
            bool,
            False,
            "also add Revit's alignment constraint (needs reference and view); a lock Revit cannot "
            "make leaves the element moved without it, listed in warnings",
        ),
        (
            "view",
            Ref | None,
            None,
            "lock: the plan view the alignment is drawn in (default: active)",
        ),
    ],
    "array_elements": [
        ("element_ids", Ids, REQUIRED, "elements to array"),
        ("kind", Literal["linear", "radial"], REQUIRED, "linear or radial array"),
        ("count", int, REQUIRED, "number of members, the original included (2-200)"),
        ("by_mm", Point | None, None, "linear: [dx, dy, dz] mm to the second (or last) member"),
        (
            "anchor",
            Literal["second", "last"],
            "second",
            "by_mm/angle_deg go to the second member, or to the last one",
        ),
        ("angle_deg", float | None, None, "radial: angle to the second (or last) member"),
        ("center_mm", Point | None, None, "radial: a point of the vertical axis [x, y, z] mm"),
        ("associate", bool, False, "keep an array group Revit can edit (else independent copies)"),
        ("view", Ref | None, None, "view of the array (default: the elements' or the active view)"),
    ],
    "match_element_properties": [
        ("source", Ref, REQUIRED, "element whose properties are copied"),
        ("element_ids", Ids, REQUIRED, "elements of the same category that take them"),
        ("match_type", bool, True, "give the targets the source's type (Match Type Properties)"),
        (
            "parameters",
            list[str] | None,
            None,
            "instance parameters whose values are copied too (names or BIP: names)",
        ),
    ],
    "copy_elements_between": [
        ("element_ids", Ids, REQUIRED, "elements to copy"),
        (
            "to_views",
            Refs | None,
            None,
            "view-specific elements (detail lines, text, tags, regions): views to paste into, at "
            "the same place",
        ),
        (
            "to_levels",
            Refs | None,
            None,
            "model elements: levels to paste onto, aligned (moved by the difference of elevation, "
            "re-hosted on the level)",
        ),
        ("from_level", Ref | None, None, "to_levels: the source level (default: the elements')"),
    ],
    # ---- annotation -------------------------------------------------------------------------
    "create_spot_dimension": [
        ("view", Ref, REQUIRED, "plan, section, elevation or locked 3D view"),
        (
            "kind",
            Literal["elevation", "coordinate", "slope"],
            "elevation",
            "spot elevation or spot coordinate (slope is always refused: Revit's API cannot "
            "create one; place spot slopes in Revit)",
        ),
        ("element", Ref, REQUIRED, "element whose face is measured (floor, roof, wall, family...)"),
        ("at_mm", list[Any], REQUIRED, "a point [x, y, z] mm, or a list of points (<= 200)"),
        (
            "face",
            Literal["auto", "top", "bottom", "nearest"],
            "auto",
            "which face: auto is top for an elevation in a plan, else the nearest",
        ),
        ("leader", bool, True, "draw a leader"),
        (
            "leader_mm",
            Point | None,
            None,
            "leader bend offset [dx, dy] on paper, mm (default 5, 5)",
        ),
        ("shoulder_mm", float, 5.0, "shoulder length on paper, mm"),
        ("type", Ref | None, None, "spot elevation or coordinate type id or name"),
    ],
    "create_revision_cloud": [
        ("view", Ref, REQUIRED, "plan, section, elevation, drafting view, legend or sheet"),
        (
            "revision",
            Ref,
            REQUIRED,
            "revision id, sequence number, revision number or description (not issued)",
        ),
        (
            "boundary_mm",
            Points | None,
            None,
            "closed polygon in the view's plane: model [x, y] in a plan, sheet [x, y] on a sheet, "
            "[right, up] from the view origin in a section",
        ),
        ("around_element_ids", Ids | None, None, "draw a rectangle around these elements instead"),
        ("margin_mm", float, 300.0, "around_element_ids: margin, model mm (sheet mm on a sheet)"),
        ("comments", str | None, None, "Comments of the cloud"),
    ],
    "place_line_based_detail": [
        ("view", Ref, REQUIRED, "plan, section, elevation, drafting view or legend"),
        ("type", Ref, REQUIRED, "line-based detail family type (break line, detail component...)"),
        ("family", Ref | None, None, "family of type, to disambiguate a name"),
        (
            "segments_mm",
            list[list[list[float]]],
            REQUIRED,
            "[[[x, y], [x, y]], ...] one instance per segment, in the view's plane (<= 500)",
        ),
        ("flip", bool, False, "flip each instance (facing)"),
    ],
    "edit_text_notes": [
        ("text_ids", Ids | None, None, "text notes (default: those of view)"),
        ("view", Ref | None, None, "the notes of this view (default: active view)"),
        ("all_views", bool, False, "the notes of every view (find and replace across the model)"),
        ("find", str | None, None, "text to find (with replace_with); formatting is kept"),
        ("replace_with", str | None, None, "replacement text"),
        ("match_case", bool, False, "find: case-sensitive"),
        ("whole_word", bool, False, "find: whole words only"),
        ("text", str | None, None, "set the whole text (formatting is lost)"),
        (
            "add_leader",
            Literal["straight_left", "straight_right", "arc_left", "arc_right"] | None,
            None,
            "add a leader",
        ),
        ("remove_leaders", bool, False, "remove every leader"),
        ("type", Ref | None, None, "text type id or name"),
        ("align", Literal["left", "center", "right"] | None, None, "horizontal alignment"),
    ],
    "edit_dimensions": [
        ("dimension_ids", Ids, REQUIRED, "dimensions or spot dimensions"),
        ("prefix", str | None, None, "prefix ('' clears)"),
        ("suffix", str | None, None, "suffix ('' clears)"),
        ("above", str | None, None, "text above ('' clears)"),
        ("below", str | None, None, "text below ('' clears)"),
        ("value_override", str | None, None, "replace the value with this text ('' restores it)"),
        (
            "segments",
            list[int] | None,
            None,
            "multi-segment dimensions: segment indexes the texts go to (default: all)",
        ),
        ("type", Ref | None, None, "dimension type of the same style"),
        ("has_leader", bool | None, None, "leader on or off"),
        ("reset_text_position", bool, False, "move the text back to its default place"),
    ],
    "edit_tags": [
        ("tag_ids", Ids, REQUIRED, "element tags, room, area or space tags"),
        ("move_by_mm", Point | None, None, "move the head by [dx, dy, dz] model mm"),
        ("head_mm", Point | None, None, "one tag: head to [x, y] (view plane) or [x, y, z] mm"),
        ("leader", bool | None, None, "leader on or off"),
        ("leader_end", Literal["attached", "free"] | None, None, "element tags: leader end"),
        ("type", Ref | None, None, "tag type of the same category"),
        (
            "orientation",
            Literal["horizontal", "vertical", "model"] | None,
            None,
            "element tags: orientation",
        ),
    ],
    "set_datum_extents": [
        ("datum_ids", Ids, REQUIRED, "grids, levels or reference planes"),
        ("view", Ref | None, None, "the view (default: active view)"),
        (
            "extent",
            Literal["model", "view_specific"] | None,
            None,
            "3D (model) or 2D (this view only) extent",
        ),
        ("ends", Literal["start", "end", "both"], "both", "extent: which end"),
        (
            "bubbles",
            Literal["start", "end", "both", "none"] | None,
            None,
            "where bubbles show in this view",
        ),
        (
            "curve_mm",
            Points | None,
            None,
            "one datum: its 2D line in this view, two points along it [[x, y, z], [x, y, z]] mm",
        ),
        ("propagate_to", Refs | None, None, "parallel views that take this view's extents"),
        ("propagate_all_parallel", bool, False, "propagate to every parallel view Revit offers"),
    ],
    "get_datum_extents": [
        ("view", Ref | None, None, "the view (default: active view)"),
        ("kind", Literal["grid", "level", "reference_plane"] | None, None, "only this kind"),
        ("include_propagation", bool, False, "list the parallel views extents can go to"),
    ]
    + PAGE,
    "list_annotations": [
        ("view", Ref | None, None, "the view (default: active view)"),
        ("all_views", bool, False, "every view (and sheets)"),
        (
            "kinds",
            list[Literal["text_note", "dimension", "spot_dimension", "tag"]] | None,
            None,
            "kinds listed (default: all)",
        ),
        ("contains", str | None, None, "only those whose text, value, override or type has it"),
    ]
    + PAGE,
    "create_keynote_legend": [
        ("name", str | None, None, "legend name (default: Revit's)"),
    ],
    # ---- views ------------------------------------------------------------------------------
    "set_plan_view_range": [
        ("views", Refs, REQUIRED, "floor, ceiling, structural or area plans"),
        ("cut", _Level, None, "cut plane " + _PLANE),
        ("top", _Level, None, "top " + _PLANE),
        ("bottom", _Level, None, "bottom " + _PLANE),
        ("depth", _Level, None, "view depth " + _PLANE),
        (
            "underlay",
            dict[str, Any] | str | None,
            None,
            "'none', or {base_level, top_level, orientation: looking_down|looking_up}",
        ),
    ],
    "set_3d_view": [
        ("view", Ref | None, None, "3D view (default: active view)"),
        (
            "orientation",
            Literal[
                "top",
                "bottom",
                "front",
                "back",
                "left",
                "right",
                "iso_sw",
                "iso_se",
                "iso_ne",
                "iso_nw",
            ]
            | None,
            None,
            "a named direction, about the section box centre",
        ),
        ("eye_mm", Point | None, None, "camera eye [x, y, z] mm (with target_mm)"),
        ("target_mm", Point | None, None, "point the camera looks at [x, y, z] mm"),
        ("up", Point | None, None, "up direction (default: world Z)"),
        (
            "section_box",
            dict[str, Any] | None,
            None,
            "{mode: off|on|elements|box, element_ids, margin_mm (elements: 300), min_mm, max_mm}",
        ),
        ("lock", bool | None, None, "true: save the orientation and lock; false: unlock"),
    ],
    "duplicate_views": [
        ("views", Refs, REQUIRED, "views, legends or drafting views to duplicate"),
        (
            "option",
            Literal["duplicate", "with_detailing", "as_dependent"],
            "duplicate",
            "plain, with detailing, or as dependent views",
        ),
        ("copies", int, 1, "copies of each view (views x copies <= 200)"),
        (
            "name_pattern",
            str | None,
            None,
            "name of each copy: {name} is the source's, {n} a number (default '{name} - {n}')",
        ),
    ],
    "set_view_crop_shape": [
        (
            "view",
            Ref | None,
            None,
            "plan, section, elevation, callout or 3D view (default: active)",
        ),
        (
            "shape_mm",
            Points | None,
            None,
            "non-rectangular crop: closed polygon, model [x, y] in a plan, [right, up] from the "
            "view origin in a section (<= 500 points)",
        ),
        ("reset_shape", bool, False, "back to a rectangular crop"),
        (
            "annotation_crop",
            dict[str, Any] | None,
            None,
            "{enabled, left_mm, right_mm, top_mm, bottom_mm} offsets on paper",
        ),
        ("scope_box", Ref | None, None, "scope box driving the crop, or 'none'"),
    ],
    "list_color_fill_schemes": [
        ("category", str | None, None, "only this category (Rooms, Areas, Spaces, Ducts...)"),
        ("name", str | None, None, "only names containing this text"),
        ("include_entries", bool, True, "list the entries (<= 500 per scheme)"),
        ("include_views", bool, False, "list the views that show each scheme"),
    ]
    + PAGE,
    "edit_color_fill": [
        (
            "operation",
            Literal["set_scheme", "set_entries", "place_legend"],
            REQUIRED,
            "show a scheme in views, edit its entries, or place its legend",
        ),
        ("views", Refs | None, None, "set_scheme: views; place_legend: the one view"),
        ("category", str | None, None, "category of the scheme (Rooms, Areas, Spaces...)"),
        ("scheme", Ref | None, None, "scheme id or name; set_scheme: 'none' removes the fill"),
        (
            "entries",
            list[dict[str, Any]] | None,
            None,
            "set_entries: [{value, color: #RRGGBB or [r, g, b], fill_pattern, visible, caption}]",
        ),
        ("add_missing", bool, False, "set_entries: add values the scheme does not have"),
        ("at_mm", Point | None, None, "place_legend: position [x, y] in the view's plane, mm"),
    ],
    "set_temporary_view_mode": [
        ("view", Ref | None, None, "the view (default: active view)"),
        (
            "action",
            Literal[
                "temporary_properties",
                "end_temporary_properties",
                "reveal_hidden",
                "end_reveal_hidden",
                "make_hide_isolate_permanent",
            ],
            REQUIRED,
            "what to do (temporary hide/isolate itself: hide_elements)",
        ),
        ("template", Ref | None, None, "temporary_properties: the view template"),
    ],
    "set_viewport_properties": [
        ("sheet", Ref, REQUIRED, "sheet number, name or id"),
        (
            "viewports",
            Refs | None,
            None,
            "viewport ids, or ids or names of their views (default: all)",
        ),
        ("type", Ref | None, None, "viewport type (title style) id or name"),
        ("label_offset_mm", Point | None, None, "title position [x, y] sheet mm from the viewport"),
        ("label_line_length_mm", float | None, None, "title line length, sheet mm"),
        (
            "rotation",
            Literal["none", "clockwise", "counterclockwise"] | None,
            None,
            "rotation on the sheet",
        ),
        ("detail_number", str | int | None, None, "one viewport: its detail number"),
    ],
    "set_sheet_titleblock": [
        ("sheets", Refs, REQUIRED, "sheet numbers, names or ids"),
        ("titleblock_type", Ref | None, None, "title block type id or name"),
        ("family", Ref | None, None, "family of titleblock_type, to disambiguate a name"),
        (
            "place_if_missing",
            bool,
            True,
            "place the title block at the origin of a sheet with none",
        ),
        ("guide_grid", Ref | None, None, "an existing guide grid id or name, or 'none'"),
    ],
    "get_view_settings": [
        ("views", Refs | None, None, "views (default: the active view; <= 100)"),
    ],
}


# Integration (phase 2): minimal arguments for ``rift-mcp selftest --tools`` (dry runs on a SANDBOX
# copy; ``$<name>`` is found by the probe of ``selftest_tools.py``). Tools left out need what the
# probe cannot supply without guessing at the model's content (listed in 00-status.md).
_STX, _STY = 400_000.0, 400_000.0
_ST_SQUARE = [[_STX, _STY], [_STX + 3000, _STY], [_STX + 3000, _STY + 3000], [_STX, _STY + 3000]]
_ST_NAME = "RIFT selftest {stamp}"
_ST_DEPENDS = ("SCRIPT_ERROR", "BAD_REQUEST")

_SELFTEST_ARGS: dict[str, dict[str, Any]] = {
    "reshape_elements": {"operation": "offset", "element_ids": ["$wall"], "distance_mm": 1000.0},
    "align_elements": {
        "element_ids": ["$wall2"],
        "reference": "$wall",
        # The model's first two walls may not be parallel: then the tool says so.
        "_expect": _ST_DEPENDS,
    },
    "array_elements": {
        "element_ids": ["$wall"],
        "kind": "linear",
        "count": 2,
        "by_mm": [0.0, 5000.0, 0.0],
    },
    "match_element_properties": {"source": "$wall", "element_ids": ["$wall2"]},
    "copy_elements_between": {"element_ids": ["$wall"], "to_levels": ["$level2"]},
    "create_spot_dimension": {
        "_skip": "needs a point on an element's face: it depends on the model's geometry"
    },
    "create_revision_cloud": {
        "view": "$plan",
        "revision": "$revision",
        "boundary_mm": _ST_SQUARE,
        # The model's first revision may be issued: then the tool refuses it.
        "_expect": _ST_DEPENDS,
    },
    "place_line_based_detail": {
        "view": "$plan",
        "type": "$line_detail_type",
        "segments_mm": [[[_STX, _STY], [_STX + 1000, _STY]]],
    },
    "edit_text_notes": {"text_ids": ["$text_note"], "align": "left"},
    "edit_dimensions": {"dimension_ids": ["$dimension"], "suffix": "RIFT"},
    "edit_tags": {"tag_ids": ["$tag"], "move_by_mm": [100.0, 0.0, 0.0]},
    "set_datum_extents": {"datum_ids": ["$grid"], "view": "$plan", "bubbles": "both"},
    "create_keynote_legend": {"name": _ST_NAME},
    "set_plan_view_range": {"views": ["$plan"], "cut": {"offset_mm": 1200.0}},
    "set_3d_view": {"view": "$view3d", "orientation": "iso_sw"},
    "duplicate_views": {"views": ["$plan"], "name_pattern": _ST_NAME + " {n}"},
    "set_view_crop_shape": {"view": "$plan", "reset_shape": True},
    "edit_color_fill": {
        "operation": "set_scheme",
        "views": ["$plan"],
        "category": "Rooms",
        "scheme": "none",
    },
    "set_temporary_view_mode": {
        "_skip": "changes the temporary mode of the user's view, not the model; not played"
    },
    "set_viewport_properties": {"sheet": "$sheet", "label_line_length_mm": 50.0},
    "set_sheet_titleblock": {"sheets": ["$sheet"], "titleblock_type": "$titleblock_type"},
}


FRAGMENT = Fragment(
    selftest_args=_SELFTEST_ARGS,
    domain="editing_annotation_views",
    title="editing, annotation and view gestures: trim, split, align, array, spots, clouds, "
    "datum extents, view range, 3D camera and section box, crop shapes, colour fills",
    tools=(
        # editing
        write(
            "reshape_elements",
            "model",
            "Trim or extend linear elements to a corner or a boundary, split them at points, make "
            "offset copies, or scale them (walls, lines, beams, ducts, pipes; images for scale).",
            overwrites=True,
        ),
        write(
            "align_elements",
            "model",
            "Align elements in plan to a grid, reference plane, wall or line, optionally locked.",
            overwrites=True,
        ),
        write(
            "array_elements",
            "model",
            "Array elements linearly or radially, as an associated array group or as copies.",
        ),
        write(
            "match_element_properties",
            "model",
            "Give elements the type of a source element and the values of named instance "
            "parameters (Match Type Properties).",
            overwrites=True,
        ),
        write(
            "copy_elements_between",
            "model",
            "Copy view-specific elements to other views, or model elements to other levels "
            "(paste aligned).",
        ),
        # annotation
        write(
            "create_spot_dimension",
            "annotation",
            "Place spot elevations or spot coordinates on an element's faces in a view. No spot "
            "slope: Revit's API cannot create one, kind slope is always refused (kind api_limit).",
        ),
        write(
            "create_revision_cloud",
            "annotation",
            "Draw a revision cloud tied to a revision in a view or on a sheet, from a polygon or "
            "around elements.",
        ),
        write(
            "place_line_based_detail",
            "annotation",
            "Place line-based detail families (break lines, detail components) along segments in "
            "a view.",
        ),
        write(
            "edit_text_notes",
            "annotation",
            "Find and replace across text notes with a report, set text, add or remove leaders, "
            "change type or alignment.",
            overwrites=True,
        ),
        write(
            "edit_dimensions",
            "annotation",
            "Set dimension text overrides (prefix, suffix, above, below, replace with text), "
            "type, leader, text position.",
            overwrites=True,
        ),
        write(
            "edit_tags",
            "annotation",
            "Move tag heads, turn leaders on or off, set the leader end, type or orientation.",
            overwrites=True,
        ),
        write(
            "set_datum_extents",
            "annotation",
            "Set 2D/3D extents and bubbles of grids, levels and reference planes in a view, and "
            "propagate them to parallel views.",
            overwrites=True,
        ),
        read(
            "get_datum_extents",
            "annotation",
            "Extents and bubbles of the grids, levels and reference planes seen in a view.",
        ),
        read(
            "list_annotations",
            "annotation",
            "Text notes, dimensions, spot dimensions and tags of a view with text, overrides, "
            "leader and position.",
        ),
        write(
            "create_keynote_legend",
            "annotation",
            "Create a keynote legend (placed with place_view_on_sheet).",
        ),
        # views and sheets
        write(
            "set_plan_view_range",
            "views and sheets",
            "Set the view range (cut, top, bottom, depth) and the underlay of plan views.",
            overwrites=True,
        ),
        write(
            "set_3d_view",
            "views and sheets",
            "Turn a 3D view (named direction or camera), set its section box around elements or a "
            "box, lock or unlock it.",
            overwrites=True,
        ),
        write(
            "duplicate_views",
            "views and sheets",
            "Duplicate views, legends or drafting views, with detailing or as dependents, named "
            "from a pattern.",
        ),
        write(
            "set_view_crop_shape",
            "views and sheets",
            "Set a non-rectangular crop, the annotation crop and its offsets, or the scope box of "
            "a view.",
            overwrites=True,
        ),
        read(
            "list_color_fill_schemes",
            "views and sheets",
            "Colour fill schemes with their parameter and entries (value, colour, pattern), "
            "optionally the views showing them.",
        ),
        write(
            "edit_color_fill",
            "views and sheets",
            "Show a colour fill scheme in views, edit or add its entries, or place a colour fill "
            "legend.",
            overwrites=True,
        ),
        write(
            "set_temporary_view_mode",
            "views and sheets",
            "Apply or end temporary view properties, reveal hidden elements, or make a temporary "
            "hide/isolate permanent.",
            overwrites=True,
        ),
        write(
            "set_viewport_properties",
            "views and sheets",
            "Set viewport type, title position and line length, rotation and detail number on a "
            "sheet.",
            overwrites=True,
        ),
        write(
            "set_sheet_titleblock",
            "views and sheets",
            "Change or place the title block of sheets and assign their guide grid.",
            overwrites=True,
        ),
        read(
            "get_view_settings",
            "views and sheets",
            "View range, underlay, crop shape, annotation crop, scope box, 3D camera and section "
            "box, dependents, temporary modes and colour schemes of views.",
        ),
    ),
    args=ARGS,
    to_check_in_revit=(
        "reshape_elements trim_corner on two walls meeting at an L, one 300 mm short and one "
        "500 mm long past the corner: both ends land on the intersection of their location "
        "lines and Revit joins them; extend_to on three walls to a grid: each nearer end on the "
        "grid.",
        "reshape_elements split of a wall without inserts at two points: three walls whose "
        "lengths add up to the original; split of a duct at one point: BreakCurve leaves two "
        "ducts (and a union fitting?) and the response lists the new id.",
        "reshape_elements offset of a straight wall by 1000 mm: the copy is 1000 mm to the left "
        "of the wall's direction, doors copied with it; of an arc detail line: same side.",
        "reshape_elements scale 2 of a detail line about its midpoint: length doubled, midpoint "
        "fixed; of an image: width doubled, centre fixed.",
        "align_elements of three columns to a grid (center) then with lock true in a plan: they "
        "sit on the grid and moving the grid drags them; wall_face exterior of a wall whose "
        "location line is not its centre: the exterior face lands on the grid.",
        "array_elements linear count 5 by_mm [1000, 0, 0] of a desk, associate false: 4 copies "
        "1000 mm apart; associate true: an array group whose number Revit can edit; radial 6 at "
        "60 degrees about a point.",
        "match_element_properties from a door to three doors of another type with parameters "
        "['Comments']: types and comments match; a wall to a door is refused (category).",
        "copy_elements_between to_views: detail lines and a text note of a plan pasted into two "
        "other plans at the same coordinates; to_levels: walls and a floor of level 1 copied to "
        "level 2 sit on level 2 with their base offset kept (doors come once, with their walls).",
        "create_spot_dimension elevation on a floor in a plan at 3 points: three spots reading "
        "the top of the floor; coordinate in a plan reads N/E; kind slope answers the refusal.",
        "create_revision_cloud on a sheet around a viewport (around_element_ids) and in a plan "
        "from a polygon: the cloud carries the revision and the sheet lists it in its revision "
        "block.",
        "place_line_based_detail with a break line family across a section: one instance per "
        "segment, length as given; a point-based detail component is refused towards "
        "place_family_instance.",
        "edit_text_notes find 'EXIST' replace_with 'EXISTING' in a view: dry run lists each note "
        "and the count of matches; kept, bold and underline of the notes survive.",
        "edit_dimensions prefix 'EQ' and value_override 'EQ' on segment 1 of a three-segment "
        "string: only that segment changes; '' restores the value.",
        "edit_tags move_by_mm [500, 0, 0] and leader true on door tags; leader_end free; type "
        "change to another door tag type.",
        "list_annotations kinds ['dimension'] contains 'EQ' in the view above: lists the string "
        "edited by edit_dimensions with its segment overrides; kinds ['tag'] gives head positions "
        "matching Revit's.",
        "set_datum_extents in a plan: grids switched to view_specific, bubbles at start only, "
        "propagated to the plans of the other levels (propagate_all_parallel): the other plans "
        "show the same 2D extents; get_datum_extents reads them back.",
        "set_plan_view_range cut {offset_mm: 1500}, depth {level: 'below', offset_mm: 0}: Revit's "
        "View Range dialog shows the same; an invalid range (top below cut) is refused before "
        "anything changes; underlay 'none' clears the underlay.",
        "set_3d_view orientation iso_sw then section_box {mode: elements, element_ids: [a room's "
        "walls], margin_mm: 500} then lock true: the view is locked and the box hugs the walls; "
        "eye_mm/target_mm in a perspective view moves the camera.",
        "duplicate_views option as_dependent copies 2 on a plan: two dependents named "
        "'<plan> - 1/2'; option duplicate of a legend: a new legend (an empty one cannot be "
        "created).",
        "set_view_crop_shape shape_mm an L-shaped polygon in a plan: Revit shows the L crop "
        "(check the Z Revit wants for plan crop curves); reset_shape gives back the rectangle; "
        "annotation_crop offsets in paper mm; scope_box assigns and 'none' clears.",
        "list_color_fill_schemes category Rooms: the schemes, their parameter and entries with "
        "colours; edit_color_fill set_scheme on a plan shows the fill, set_entries changes a "
        "colour, place_legend places the legend at the point.",
        "set_temporary_view_mode temporary_properties with a template, reveal_hidden, then end: "
        "check whether Revit keeps a temporary mode made inside a transaction after a dry run.",
        "set_viewport_properties on a sheet: viewport type change, label_offset_mm and line "
        "length move the title, rotation clockwise, detail number unique on the sheet.",
        "set_sheet_titleblock to another A1 title block type on three sheets; on a sheet without "
        "one it is placed at the origin; guide_grid assigns an existing guide grid.",
        "create_keynote_legend name 'Keynotes': a keynote legend schedule with its default "
        "fields; place_view_on_sheet places it.",
        "get_view_settings on a plan, a section and a 3D view: view range, crop shape, scope "
        "box, camera and section box match Revit's properties.",
    ),
)
