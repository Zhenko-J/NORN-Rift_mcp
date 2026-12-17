# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``settings_schedules_worksharing_documents`` (ADR-043): special schedules and their
layout, project settings and standards (styles, patterns, units, annotation types, location,
phase filters, global parameters), transfer of standards between open documents, worksharing, and
document files (new, save as, open with options, file header, print).

Typed scripts in ``addin/src/Rift.Scripting/Tools/`` (one per read or write); the operations that
Revit runs outside its undo are C# handlers ``WorksharingOp`` (``workshare.*``), ``DocumentFileOp``
(``docfile.*``) and ``PrintOp`` (``printing.*``) in ``addin/src/Rift.Revit/Ops/``, their path and
argument rules in ``addin/src/Rift.Scripting/Documents/``.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from ..fragment import (
    PAGE,
    REQUIRED,
    Fragment,
    Ids,
    Op,
    Ref,
    Refs,
    SelftestCheck,
    SelftestContext,
    operation,
    read,
    write,
)

_SCHEDULE = ("schedule", Ref, REQUIRED, "schedule id or name")

STANDARD_KINDS = Literal[
    "line_styles",
    "line_patterns",
    "fill_patterns",
    "object_styles",
    "line_weights",
    "units",
    "text_types",
    "dimension_types",
    "arrowheads",
    "phase_filters",
    "global_parameters",
    "browser_organization",
    "project_location",
    "starting_view",
]

TRANSFER_KINDS = (
    "view_templates, filters, line_styles, line_patterns, fill_patterns, text_types, "
    "dimension_types, filled_region_types, materials, family_types, schedules, legends, "
    "drafting_views"
)


async def _standards_units(ctx: SelftestContext) -> str:
    """The project units, one page: every modifiable spec has a unit."""
    from ..tools import typed

    out = await typed.call_typed(
        ctx.client, "get_project_standards", False, {"kind": "units", "limit": 5}
    )
    page = out["result"]
    assert page.get("kind") == "units" and "items" in page and "total" in page, sorted(page)
    assert all(row.get("unit") for row in page["items"]), page["items"]
    return f"{page['total']} unit spec(s), decimal symbol {page.get('decimal_symbol')}"


async def _worksharing_state(ctx: SelftestContext) -> str:
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "get_worksharing_info", False, {"limit": 1})
    page = out["result"]
    assert "workshared" in page and "elements" in page, sorted(page)
    return "workshared" if page["workshared"] else "not workshared"


# Integration (phase 2): minimal arguments for ``rift-mcp selftest --tools`` (dry runs on a SANDBOX
# copy; ``$<name>`` is found by the probe of ``selftest_tools.py``). Tools left out need what the
# probe cannot supply without guessing at the model's content (listed in 00-status.md).
_STX, _STY = 400_000.0, 400_000.0
_ST_SQUARE = [[_STX, _STY], [_STX + 3000, _STY], [_STX + 3000, _STY + 3000], [_STX, _STY + 3000]]
_ST_NAME = "RIFT selftest {stamp}"
_ST_DEPENDS = ("SCRIPT_ERROR", "BAD_REQUEST")

_SELFTEST_ARGS: dict[str, dict[str, Any]] = {
    "get_project_standards": {"kind": "line_styles"},
    "create_special_schedule": {"kind": "sheet_list", "name": _ST_NAME},
    "edit_key_schedule": {
        "_skip": "needs a key schedule and rows that match its key parameters (model content)"
    },
    "add_schedule_calculated_field": {
        "schedule": "$schedule",
        "kind": "combined",
        "heading": _ST_NAME,
        "parts": [{"parameter": "$schedule_field"}],
        "_expect": _ST_DEPENDS,
    },
    "set_schedule_appearance": {"schedule": "$schedule", "show_title": True},
    "remove_schedule_field": {"schedule": "$schedule", "fields": ["$schedule_field"]},
    "duplicate_schedule": {"schedule": "$schedule", "new_name": _ST_NAME},
    "split_schedule": {"schedule": "$schedule", "segments": 2},
    "set_line_style": {"name": _ST_NAME, "weight": 3},
    "create_line_pattern": {
        "name": _ST_NAME,
        "segments": [{"kind": "dash", "length_mm": 5.0}, {"kind": "space", "length_mm": 2.0}],
    },
    "create_fill_pattern": {"name": _ST_NAME, "spacing_mm": 3.0},
    "set_object_style": {"items": [{"category": "Walls", "projection_weight": 2}]},
    "set_project_units": {"decimal_symbol": "dot"},
    "set_annotation_type": {"kind": "text", "type": "$text_type", "new_name": _ST_NAME},
    "set_project_location": {"place_name": _ST_NAME},
    "set_starting_view": {"view": "$plan"},
    "set_phase_filter": {"name": _ST_NAME, "new": "by_category"},
    "set_global_parameter": {"name": _ST_NAME, "spec": "Length", "value": 1000.0},
    "transfer_standards": {
        "_skip": "needs a second document open in Revit to copy from; selftest uses one"
    },
    "edit_worksets": {"operation": "rename", "workset": "$workset", "new_name": _ST_NAME},
}


FRAGMENT = Fragment(
    selftest_args=_SELFTEST_ARGS,
    domain="settings_schedules_worksharing_documents",
    title="schedules, project settings and standards, worksharing, document files",
    tools=(
        # -- reads
        read(
            "get_project_standards",
            "settings",
            "The project's standards, one kind at a time, paged: line styles, line patterns, fill "
            "patterns (grids in mm), object styles, the line weight numbers in use, project units, "
            "text, dimension and arrowhead types, phase filters, global parameters, browser "
            "organisation, project location (true north, named sites, site) or starting view. "
            "Revit's API exposes neither the Line Weights table nor the snaps (UI settings).",
        ),
        read(
            "get_worksharing_info",
            "worksharing",
            "Worksharing state of the document (central path, active workset, whether it has every "
            "change from central) and, for the elements given, creator, owner, last editor, "
            "checkout status, whether they are current with central, and their workset. Borrows "
            "nothing.",
        ),
        # -- schedules
        write(
            "create_special_schedule",
            "schedules",
            "Create a key schedule, material takeoff, sheet list, view list, note block, keynote "
            "legend, or the revision schedule of a title block family (in that family document), "
            "with fields. create_schedule makes a schedule of a category.",
        ),
        write(
            "edit_key_schedule",
            "schedules",
            "Fill and use a key schedule: add key rows with values, change rows, or give "
            "elements a "
            "key (or clear it).",
            overwrites=True,
        ),
        write(
            "add_schedule_calculated_field",
            "schedules",
            "Add a combined parameter column to a schedule (several parameters in one column). "
            "No formula, no percentage: Revit's API cannot create a calculated value, so these "
            "two kinds are always refused (kind api_limit) with what to do instead; do not retry.",
        ),
        write(
            "set_schedule_appearance",
            "schedules",
            "Grand totals (title, count), title, headers, grid lines, filter by sheet, linked "
            "files, "
            "striped rows, text types, grouped column headers and column styles of a schedule. "
            "Conditional formatting is not in Revit's API (refused, with what to do instead).",
            overwrites=True,
        ),
        write(
            "remove_schedule_field",
            "schedules",
            "Remove fields (columns) from a schedule, with the sorting and filters that use them; "
            "the parameters stay on the elements. In Heimdall the user agrees before it is kept.",
            deletes=True,
        ),
        write(
            "duplicate_schedule",
            "schedules",
            "Duplicate a schedule with its fields, sorting, filters and formatting.",
        ),
        write(
            "split_schedule",
            "schedules",
            "Split a schedule into segments (a count or heights in mm) and place segments on "
            "sheets "
            "(place_view_on_sheet places a whole schedule).",
            overwrites=True,
        ),
        # -- project settings
        write(
            "set_line_style",
            "settings",
            "Create a line style (a subcategory of Lines) or set its weight, colour and pattern.",
            overwrites=True,
        ),
        write(
            "create_line_pattern",
            "settings",
            "Create a line pattern from dash, dot and space segments in mm, or redefine one "
            "(overwrite).",
            overwrites=True,
        ),
        write(
            "create_fill_pattern",
            "settings",
            "Create a drafting or model fill pattern: parallel lines, a crosshatch, or grids given "
            "as data like the lines of a .pat definition (never read from a file); or redefine "
            "one.",
            overwrites=True,
        ),
        write(
            "set_object_style",
            "settings",
            "Object Styles: projection and cut line weights, colour, line patterns and material of "
            "categories and subcategories; create subcategories.",
            overwrites=True,
        ),
        write(
            "set_project_units",
            "settings",
            "Project Units: the unit, rounding, symbol, zeros, spaces and digit grouping of each "
            "spec, and the decimal symbol.",
            overwrites=True,
        ),
        write(
            "set_annotation_type",
            "settings",
            "Text, dimension and arrowhead types beyond duplication: font, size, width factor, "
            "bold/italic/underline, colour, line weight, background, leader arrowhead or tick "
            "mark, "
            "prefix/suffix and units format of a dimension type, arrowhead size and fill; "
            "new_name duplicates first.",
            overwrites=True,
        ),
        write(
            "set_project_location",
            "settings",
            "Angle from project north to true north, the active named site (created when missing, "
            "or renamed), and the site's place, latitude, longitude and time zone.",
            overwrites=True,
        ),
        write(
            "set_starting_view",
            "settings",
            "The view Revit opens the project on (or Last Viewed).",
            overwrites=True,
        ),
        write(
            "set_phase_filter",
            "settings",
            "Create a phase filter or set what it shows for new, existing, demolished and "
            "temporary "
            "elements. Revit's API cannot create a phase nor set the phase graphic overrides.",
            overwrites=True,
        ),
        write(
            "set_global_parameter",
            "settings",
            "Global parameters: create one, set its value (lengths in mm) or formula, reporting, "
            "label dimensions with it, associate or dissociate element parameters.",
            overwrites=True,
        ),
        write(
            "transfer_standards",
            "settings",
            "Transfer of project standards from another open document into this one (view "
            "templates, filters, styles, patterns, annotation and filled region types, materials, "
            "family types, schedules, legends, drafting views with content), with a policy for "
            "names that exist (skip, use_destination, rename). The source is only read; the dry "
            "run lists what would be copied.",
        ),
        # -- worksharing
        write(
            "edit_worksets",
            "worksharing",
            "User worksets: create, rename, set visible by default, or set their visibility in "
            "views and templates (undone with the run).",
            overwrites=True,
        ),
        operation(
            "enable_worksharing",
            "worksharing",
            "Turn worksharing on (two worksets: levels and grids, and the rest). IRREVERSIBLE: "
            "Revit "
            "cannot turn it off; only a detached copy without worksets goes back. No dry run; in "
            "Heimdall the user agrees first. Then save_document_as as_central.",
            "workshare.enable",
            risk="never_auto",
            destructive=True,
        ),
        operation(
            "worksharing_operation",
            "worksharing",
            "Exchanges with the central model, outside Revit's undo: reload_latest, borrow "
            "(elements or worksets), relinquish, or sync with options (comment, compact, what to "
            "relinquish, save the local file). No dry run; in Heimdall the user agrees first.",
            "workshare.central",
            risk="never_auto",
            destructive=True,
        ),
        operation(
            "set_active_workset",
            "worksharing",
            "Set the active workset (where new elements go). Not on Revit's undo stack; kept at "
            "once.",
            "workshare.active",
            risk="never_auto",
        ),
        # -- documents
        operation(
            "new_document",
            "documents",
            "Create a new project (or project template, .rte) from a template file or with no "
            "template (metric or imperial), save it to the path the user named (never over a file) "
            "and open it. create_family makes families.",
            "docfile.new",
        ),
        operation(
            "save_document_as",
            "documents",
            "Save an open document under a new path with options: compact, number of backups, as "
            "the central model of a workshared document; replaces a file only with overwrite. In "
            "Heimdall the user agrees first (the document then lives at the new path).",
            "docfile.saveas",
            risk="never_auto",
            destructive=True,
        ),
        operation(
            "open_document_with_options",
            "documents",
            "Open a .rvt, .rte or .rfa with options open_document does not take: detach from "
            "central (keeping or discarding worksets), audit, which worksets to open (all, none, "
            "last viewed, or named ones), in the background or shown.",
            "docfile.open",
        ),
        operation(
            "get_file_info",
            "documents",
            "Read a Revit file's header without opening it: version saved in, worksharing "
            "(central, "
            "local, central path, whether every local change reached central), last saved by, "
            "size, "
            "and its user worksets.",
            "docfile.info",
            read_only=True,
        ),
        operation(
            "print_sheets",
            "documents",
            "Print views and sheets (a list, or a view/sheet set) to a named printer, with a print "
            "setting and copies, or to a file with a printer that prints to a file (a virtual PDF "
            "printer that asks for the file name in a dialog is refused: export_pdf). Produces "
            "paper that cannot be called back: no dry run; in Heimdall the user agrees first.",
            "printing.submit",
            risk="never_auto",
            destructive=True,
        ),
    ),
    args={
        "get_project_standards": [
            ("kind", STANDARD_KINDS, REQUIRED, "what to read"),
            ("name", str | None, None, "only items whose name contains this text (case ignored)"),
            ("category", str | None, None, "object_styles, line_weights: only this category"),
        ]
        + PAGE,
        "get_worksharing_info": [
            ("elements", Ids | None, None, "element ids whose owner and status to read"),
        ]
        + PAGE,
        "create_special_schedule": [
            (
                "kind",
                Literal[
                    "key",
                    "material_takeoff",
                    "sheet_list",
                    "view_list",
                    "note_block",
                    "keynote_legend",
                    "revision_schedule",
                ],
                REQUIRED,
                "kind of schedule",
            ),
            ("category", str | None, None, "key, material_takeoff: the category"),
            ("family", Ref | None, None, "note_block: a generic annotation family"),
            ("name", str | None, None, "schedule name (default: Revit's)"),
            ("fields", list[str] | None, None, "names of schedulable fields to add"),
            ("key_parameter", str | None, None, "key: name of the key parameter"),
        ],
        "edit_key_schedule": [
            _SCHEDULE,
            ("operation", Literal["add_rows", "set_rows", "assign"], REQUIRED, "what to do"),
            (
                "rows",
                list[dict[str, Any]] | None,
                None,
                "add_rows, set_rows: [{key, values {parameter: value}}]",
            ),
            ("elements", Ids | None, None, "assign: the elements"),
            ("key", str | int | None, None, "assign: the key name (or id); null clears it"),
        ],
        "add_schedule_calculated_field": [
            _SCHEDULE,
            (
                "kind",
                Literal["percentage", "combined", "formula"],
                REQUIRED,
                "combined only: formula and percentage are always refused (Revit's API cannot "
                "create a calculated value; add it in Revit)",
            ),
            ("heading", str | None, None, "column heading"),
            ("percentage_of", str | None, None, "percentage: the field to take a share of"),
            ("percentage_by", str | None, None, "percentage: the grouping field (default: total)"),
            (
                "parts",
                list[dict[str, Any]] | None,
                None,
                "combined: [{parameter, prefix, suffix, separator}]",
            ),
            ("index", int | None, None, "column position (default: last)"),
        ],
        "set_schedule_appearance": [
            _SCHEDULE,
            ("grand_totals", dict[str, Any] | None, None, "{show, title, count, title_text}"),
            ("show_title", bool | None, None, "show the title"),
            ("show_headers", bool | None, None, "show the column headers"),
            ("grid_lines", bool | None, None, "grid lines in the body"),
            ("filter_by_sheet", bool | None, None, "show only the elements of the sheet"),
            ("include_links", bool | None, None, "include elements of linked files"),
            ("striped_rows", bool | None, None, "striped rows"),
            ("text_types", dict[str, Any] | None, None, "{title, header, body}: text type names"),
            (
                "group_headers",
                list[dict[str, Any]] | None,
                None,
                "[{from, to, caption}] fields whose headers get a common caption",
            ),
            (
                "field_styles",
                list[dict[str, Any]] | None,
                None,
                "[{field, bold, italic, underline, text_color, background_color, font, size_mm}]",
            ),
            (
                "conditional_formats",
                list[dict[str, Any]] | None,
                None,
                "not in Revit's API: refused with what to do instead",
            ),
        ],
        "remove_schedule_field": [
            _SCHEDULE,
            ("fields", list[str], REQUIRED, "field names or column headings"),
        ],
        "duplicate_schedule": [
            _SCHEDULE,
            ("new_name", str | None, None, "name of the copy (default: Revit's)"),
        ],
        "split_schedule": [
            _SCHEDULE,
            ("segments", int | None, None, "split into this many equal segments (2-50)"),
            (
                "heights_mm",
                list[float] | None,
                None,
                "or the height of each segment but the last, mm",
            ),
            (
                "place",
                list[dict[str, Any]] | None,
                None,
                "[{segment (0-based), sheet, x_mm, y_mm}] segments to place on sheets",
            ),
        ],
        "set_line_style": [
            ("name", str, REQUIRED, "line style name"),
            ("create", bool, True, "create it when missing"),
            ("weight", int | None, None, "line weight number 1-16"),
            ("color", str | list[int] | None, None, "#RRGGBB or [r, g, b]"),
            ("pattern", str | None, None, "line pattern name, or Solid"),
        ],
        "create_line_pattern": [
            ("name", str, REQUIRED, "pattern name"),
            (
                "segments",
                list[dict[str, Any]],
                REQUIRED,
                "[{kind: dash|dot|space, length_mm}], alternating dash or dot and space",
            ),
            ("overwrite", bool, False, "redefine a pattern of that name"),
        ],
        "create_fill_pattern": [
            ("name", str, REQUIRED, "pattern name"),
            ("target", Literal["drafting", "model"], "drafting", "drafting or model pattern"),
            ("kind", Literal["lines", "crosshatch", "grids"], "lines", "how it is defined"),
            ("angle_deg", float, 0.0, "lines, crosshatch: angle"),
            ("spacing_mm", float | None, None, "lines, crosshatch: spacing"),
            ("spacing2_mm", float | None, None, "crosshatch: second spacing"),
            (
                "grids",
                list[dict[str, Any]] | None,
                None,
                "grids: [{angle_deg, origin_mm [u, v], shift_mm, offset_mm, segments_mm}]",
            ),
            (
                "orientation",
                Literal["to_view", "to_host", "as_text"],
                "to_view",
                "drafting: orientation in host layers",
            ),
            ("overwrite", bool, False, "redefine a pattern of that name and target"),
        ],
        "set_object_style": [
            (
                "items",
                list[dict[str, Any]],
                REQUIRED,
                "[{category ('Doors' or 'Doors: Frame/Mullion'), create_subcategory, "
                "projection_weight, cut_weight, color, projection_pattern, cut_pattern, material}]",
            ),
        ],
        "set_project_units": [
            (
                "units",
                list[dict[str, Any]] | None,
                None,
                "[{spec, unit, accuracy, symbol, suppress_trailing_zeros, suppress_leading_zeros, "
                "suppress_spaces, plus_prefix, digit_grouping}]",
            ),
            ("decimal_symbol", Literal["dot", "comma"] | None, None, "decimal symbol"),
        ],
        "set_annotation_type": [
            ("kind", Literal["text", "dimension", "arrowhead"], REQUIRED, "type family"),
            ("type", Ref, REQUIRED, "type id or name"),
            ("new_name", str | None, None, "duplicate under this name first"),
            ("font", str | None, None, "font name"),
            ("size_mm", float | None, None, "text size on paper, mm"),
            ("width_factor", float | None, None, "width factor"),
            ("bold", bool | None, None, "bold"),
            ("italic", bool | None, None, "italic"),
            ("underline", bool | None, None, "underline"),
            ("color", str | list[int] | None, None, "#RRGGBB or [r, g, b]"),
            ("line_weight", int | None, None, "line weight number"),
            ("background", Literal["opaque", "transparent"] | None, None, "text background"),
            (
                "arrowhead",
                str | None,
                None,
                "text: leader arrowhead; dimension: tick mark (arrowhead type name, or None)",
            ),
            ("prefix", str | None, None, "dimension: prefix"),
            ("suffix", str | None, None, "dimension: suffix"),
            (
                "units",
                dict[str, Any] | None,
                None,
                "dimension: {use_project, unit, accuracy, suppress_trailing_zeros}",
            ),
            ("arrow_size_mm", float | None, None, "arrowhead: size"),
            ("arrow_filled", bool | None, None, "arrowhead: filled"),
            ("parameters", dict[str, Any] | None, None, "other parameters {name: value}"),
        ],
        "set_project_location": [
            ("site", str | None, None, "named location to make active (created when missing)"),
            ("rename_site", str | None, None, "new name of the active named location"),
            ("angle_to_true_north_deg", float | None, None, "angle to true north"),
            ("latitude_deg", float | None, None, "site latitude"),
            ("longitude_deg", float | None, None, "site longitude"),
            ("place_name", str | None, None, "site place name"),
            ("time_zone", float | None, None, "hours from UTC"),
        ],
        "set_starting_view": [
            ("view", Ref | None, None, "view id or name; null: Last Viewed"),
        ],
        "set_phase_filter": [
            ("name", str, REQUIRED, "phase filter name"),
            ("create", bool, True, "create it when missing"),
            *[
                (
                    status,
                    Literal["by_category", "overridden", "not_displayed"] | None,
                    None,
                    f"how {status} elements show",
                )
                for status in ("new", "existing", "demolished", "temporary")
            ],
        ],
        "set_global_parameter": [
            ("name", str, REQUIRED, "global parameter name"),
            ("spec", str | None, None, "when creating: Length, Area, Number, Int.Integer, ..."),
            ("value", float | int | str | None, None, "value (lengths in mm)"),
            ("formula", str | None, None, "formula"),
            ("reporting", bool | None, None, "reporting (true) or driving (false)"),
            ("label_dimensions", Ids | None, None, "dimensions to label with it"),
            (
                "associate",
                list[dict[str, Any]] | None,
                None,
                "[{element, parameter}] that follow it",
            ),
            ("dissociate", list[dict[str, Any]] | None, None, "[{element, parameter}] to free"),
        ],
        "transfer_standards": [
            ("source", str, REQUIRED, "title or path of the open document to copy from"),
            (
                "items",
                list[dict[str, Any]],
                REQUIRED,
                f"[{{kind, names}}]; kind: {TRANSFER_KINDS}; names default to all",
            ),
            (
                "duplicates",
                Literal["skip", "use_destination", "rename"],
                "skip",
                "names that exist in this document",
            ),
            ("rename_suffix", str, " (transferred)", "rename: suffix of the copy"),
            ("with_content", bool, True, "legends and drafting views: copy their content"),
        ],
        "edit_worksets": [
            (
                "operation",
                Literal["create", "rename", "default_visibility", "view_visibility"],
                REQUIRED,
                "what to do",
            ),
            ("names", list[str] | None, None, "create: workset names"),
            ("workset", str | int | None, None, "the user workset (name or id)"),
            ("new_name", str | None, None, "rename: new name"),
            (
                "visible",
                bool | str | None,
                None,
                "default_visibility: true|false; view_visibility: visible|hidden|use_global",
            ),
            ("views", Refs | None, None, "view_visibility: views or templates"),
        ],
    },
    ops={
        "enable_worksharing": Op(
            "workshare.enable",
            [
                (
                    "levels_grids_workset",
                    str,
                    "Shared Levels and Grids",
                    "workset of levels and grids",
                ),
                ("default_workset", str, "Workset1", "workset of everything else"),
            ],
            timeout_s=900,
            document="required",
            changes="agreement",
        ),
        "worksharing_operation": Op(
            "workshare.central",
            [
                (
                    "operation",
                    Literal["reload_latest", "borrow", "relinquish", "sync"],
                    REQUIRED,
                    "what to do with central",
                ),
                ("elements", Ids | None, None, "borrow: element ids"),
                ("worksets", list[str] | None, None, "borrow: user worksets (names or ids)"),
                ("comment", str | None, None, "sync: comment"),
                ("compact", bool, False, "sync: compact the central model"),
                ("save_local", bool, True, "sync: save the local file before and after"),
                (
                    "relinquish",
                    dict[str, bool] | bool | None,
                    None,
                    "sync, relinquish: true (all, default), false (nothing) or {borrowed_elements, "
                    "user_worksets, view_worksets, family_worksets, standard_worksets}",
                ),
            ],
            timeout_s=1800,
            document="required",
            changes="agreement",
        ),
        "set_active_workset": Op(
            "workshare.active",
            [("workset", str, REQUIRED, "user workset name or id")],
            timeout_s=60,
            document="required",
            changes="kept",
        ),
        "new_document": Op(
            "docfile.new",
            [
                ("save_to", str, REQUIRED, "absolute .rvt (project) or .rte (template) path"),
                ("template", str | None, None, "absolute .rte to start from (default: none)"),
                (
                    "units",
                    Literal["metric", "imperial"] | None,
                    None,
                    "without a template: metric (default) or imperial",
                ),
                ("activate", bool, True, "open the new document and show it"),
            ],
            timeout_s=600,
        ),
        "save_document_as": Op(
            "docfile.saveas",
            [
                ("path", str, REQUIRED, "absolute .rvt/.rte (project) or .rfa (family) path"),
                ("overwrite", bool, False, "replace an existing file at path"),
                ("compact", bool, False, "compact the file"),
                ("max_backups", int, 3, "backups kept, 1-999"),
                ("as_central", bool, False, "workshared: save as the central model"),
            ],
            timeout_s=1800,
            document="required",
            changes="agreement",
        ),
        "open_document_with_options": Op(
            "docfile.open",
            [
                ("path", str, REQUIRED, "absolute path of a .rvt, .rte or .rfa"),
                (
                    "detach",
                    Literal["none", "preserve_worksets", "discard_worksets"],
                    "none",
                    "detach from central",
                ),
                ("audit", bool, False, "audit while opening"),
                (
                    "worksets",
                    Literal["all", "none", "last_viewed", "these"],
                    "last_viewed",
                    "which worksets to open",
                ),
                ("open_worksets", list[str] | None, None, "worksets 'these': names to open"),
                ("background", bool, False, "open without showing it"),
            ],
            timeout_s=1800,
        ),
        "get_file_info": Op(
            "docfile.info",
            [
                ("path", str, REQUIRED, "absolute path of a .rvt, .rte or .rfa"),
                ("worksets", bool, True, "list the user worksets of a workshared file"),
            ],
            timeout_s=120,
        ),
        "print_sheets": Op(
            "printing.submit",
            [
                ("views", Refs | None, None, "views or sheets (ids, names, sheet numbers)"),
                ("sheet_set", str | None, None, "or a view/sheet set name"),
                ("printer", str | None, None, "printer name (default: the document's)"),
                ("print_setting", str | None, None, "print setting name"),
                ("copies", int, 1, "copies, 1-20"),
                ("combined", bool, True, "one file or job for all"),
                ("to_file", str | None, None, "absolute .pdf/.prn/.xps path: print to a file"),
                ("overwrite", bool, False, "to_file: replace an existing file"),
            ],
            timeout_s=1800,
            document="required",
            changes="agreement",
        ),
    },
    deletes=frozenset({"remove_schedule_field"}),
    lint_rules=(
        (
            "E060",
            "error",
            re.compile(r"\.(EnableWorksharing|ReloadLatest)\s*\("),
            "enabling worksharing or reloading from central cannot be undone with the run: use "
            "enable_worksharing or worksharing_operation (Heimdall asks the user first)",
        ),
        (
            "W061",
            "warning",
            re.compile(r"\bSubmitPrint\s*\("),
            "printing produces paper that cannot be called back: use print_sheets (Heimdall asks "
            "the user first)",
        ),
    ),
    guard_rules=frozenset({"E060"}),
    selftest=(
        SelftestCheck("project_units", _standards_units),
        SelftestCheck("worksharing_state", _worksharing_state),
    ),
    to_check_in_revit=(
        "get_project_standards: every kind answers a page on a project; units match Manage > "
        "Project Units; line_styles match Manage > Additional Settings > Line Styles (weight, "
        "colour, pattern); fill_patterns grids in mm match a known .pat pattern.",
        "create_special_schedule: key (Rooms) with key_parameter, material_takeoff (Walls), "
        "sheet_list, view_list, note_block (a generic annotation family), keynote_legend; "
        "revision_schedule inside a title block family opened in the background.",
        "edit_key_schedule add_rows adds exactly one row per key (InsertRow on the body section "
        "at LastRowNumber + 1), its Key Name is set; assign gives rooms the key and their keyed "
        "values follow.",
        "add_schedule_calculated_field: combined of Number and Name with a separator (no trailing "
        "separator); kinds formula and percentage are refused before anything changes.",
        "set_schedule_appearance: grand totals with count and title; group_headers groups the two "
        "columns' headers (header section last row); a field style in bold red shows in the "
        "schedule and on the sheet.",
        "remove_schedule_field asks in Heimdall (CONFIRM_IN_CHAT), removes the column and its "
        "sorting; duplicate_schedule copies fields, sorting and filters.",
        "split_schedule segments 3, then place segment 1 on another sheet: segments listed with "
        "their heights in mm; ScheduleSheetInstance.Create with a segment index.",
        "set_line_style creates a style under Lines (weight 3, red, Dash) visible in Line Styles; "
        "create_line_pattern and create_fill_pattern (lines, crosshatch, grids from a .pat line) "
        "appear in their dialogs with the lengths given (drafting on paper, model real size).",
        "set_object_style: Walls cut weight and a new subcategory of Doors, as Object Styles "
        "shows; set_project_units Length in m with 0.01 and the symbol; decimal comma.",
        "set_annotation_type: text type duplicated, font, 2.5 mm, bold, colour; the dimension "
        "'tick mark' is DIM_LEADER_ARROWHEAD (check the parameter label reported); units format "
        "of a dimension type in cm.",
        "set_project_location: angle to true north 30 deg on a new named site; latitude and "
        "longitude show in Manage > Location; set_starting_view and set_phase_filter (Phase "
        "Filters dialog).",
        "set_global_parameter: Length created, value 3000 mm, formula, labels a dimension, a wall "
        "parameter associated follows the value.",
        "transfer_standards between two open projects: dry run lists copy/skip/rename; kept, view "
        "templates, filters, text types and a drafting view with its content arrive; rename keeps "
        "the destination's name on its own element; the source document shows no change "
        "(not modified, nothing to save); check whether line styles copy (GraphicsStyle ids).",
        "edit_worksets on a workshared copy: create two, rename, default visibility off, hidden "
        "in one view; Revit's undo removes them.",
        "enable_worksharing on a SANDBOX copy: asks in Heimdall, two worksets exist, then "
        "save_document_as as_central writes a central model.",
        "worksharing_operation on a central/local pair: borrow elements and a workset (owner shown "
        "by get_worksharing_info), relinquish, sync with comment and compact, reload_latest.",
        "set_active_workset changes the active workset shown in the status bar; refused for a "
        "closed workset.",
        "new_document with a template and with none (metric): the file is written, closed, then "
        "opened and shown; refused over an existing file.",
        "save_document_as with compact and max_backups 1, and over an existing file only with "
        "overwrite after agreement.",
        "open_document_with_options: detach preserve_worksets, audit, worksets these; the "
        "document opens detached with only those worksets open.",
        "get_file_info on a central model of an older version: version, central path, worksets, "
        "without opening it.",
        "print_sheets to a virtual PDF printer (to_file or not) is refused with a pointer to "
        "export_pdf, nothing is printed and the session printer is back as it was; an "
        "unreachable printer answers an error. Never on a real printer in tests.",
    ),
)
