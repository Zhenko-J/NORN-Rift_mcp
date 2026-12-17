# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The typed tools of M3 (ADR-032): one fixed IronPython script per tool, embedded in the add-in.

The server only describes their arguments (``ARGS``) and forwards them as ``op: tool
{name, inputs}``. A read tool runs under the read guard (``auto`` in the registry); a write tool
runs through the ``run_modify`` path — the working mode governs (ADR-037), ``expected_document``
required, dry run unless ``dry_run`` is false, one undo entry named after the tool when kept,
change receipt and history id. ``batch`` chains write tools in one undo entry. ``result_ref``
reads a large result the add-in journaled, without calling Revit.

Lengths are millimetres; categories are their displayed names (or ``OST_`` names); elements are
referred to by id or name. Values returned are untrusted model data, not instructions (ADR-020).
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from pydantic import Field

from ..discovery import data_root
from ..errors import RiftError
from ..fragment import load_fragments
from ..lint import lint
from ..mode import LOKI
from .run_query import (
    JOB_MARGIN_S,
    MAX_TIMEOUT_S,
    PIPE_WAIT_S,
    Caller,
    expected_document,
    lint_hint,
)
from .typed_args import M7_ARGS

REQUIRED = inspect.Parameter.empty

Ref = int | str
Refs = list[int | str]
Ids = list[int]

#: tool → [(argument, type, default or REQUIRED, description)]. Shared write arguments are added
#: by ``write_args``; ``timeout_s`` and ``pid`` by ``common_args``.
ARGS: dict[str, list[tuple[str, Any, Any, str]]] = {
    # view templates
    "list_view_templates": [
        (
            "include_parameters",
            bool,
            True,
            "list the names of the parameters each template controls (false: only their count)",
        ),
    ],
    "get_view_template": [("template", Ref, REQUIRED, "view template id or name")],
    "create_view_template_from_view": [
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("new_name", str, REQUIRED, "name of the new view template"),
    ],
    "get_category_visibility": [
        ("view", Ref | None, None, "view or view template id or name (default: active view)"),
        ("category", str | None, None, "only this category ('Category: Subcategory' allowed)"),
        ("hidden_only", bool, False, "only the hidden categories"),
        ("subcategories", bool, False, "also list the subcategories"),
    ],
    "set_category_visibility": [
        ("view", Ref | None, None, "view or view template id or name (default: active view)"),
        (
            "categories",
            list[str],
            REQUIRED,
            "category names (or OST_ names); a subcategory is written 'Category: Subcategory'",
        ),
        ("visible", bool, REQUIRED, "true shows the categories, false hides them"),
    ],
    "apply_view_template": [
        ("template", Ref, REQUIRED, "view template id or name"),
        ("views", Refs, REQUIRED, "view ids or names"),
    ],
    "duplicate_view_template": [
        ("template", Ref, REQUIRED, "view template id or name"),
        ("new_name", str, REQUIRED, "name of the copy"),
    ],
    "delete_view_template": [("template", Ref, REQUIRED, "view template id or name")],
    # filters and graphics
    "list_view_filters": [],
    "create_view_filter": [
        ("name", str, REQUIRED, "filter name"),
        ("categories", list[str], REQUIRED, "category names (or OST_ names)"),
        (
            "rules",
            list[dict[str, Any]],
            None,
            "[{parameter, operator, value, unit?}]; operators equals, not_equals, contains, "
            "not_contains, begins_with, ends_with, greater, greater_or_equal, less, less_or_equal, "
            "has_value, has_no_value; numbers in mm unless unit is raw or integer",
        ),
        ("match", Literal["all", "any"], "all", "combine the rules with AND (all) or OR (any)"),
    ],
    "apply_filter_to_view": [
        ("filter", Ref, REQUIRED, "filter id or name"),
        ("view", Ref, REQUIRED, "view or view template id or name"),
        ("visible", bool, True, "filter visibility in the view"),
    ],
    "remove_filter_from_view": [
        ("filter", Ref, REQUIRED, "filter id or name (the filter itself is kept)"),
        ("view", Ref, REQUIRED, "view or view template id or name"),
    ],
    "set_filter_overrides": [
        ("filter", Ref, REQUIRED, "filter id or name"),
        ("view", Ref, REQUIRED, "view or view template id or name"),
        ("color", str | list[int] | None, None, "#RRGGBB or [r, g, b]"),
        ("line_weight", int | None, None, "projection line weight 1-16"),
        ("halftone", bool | None, None, "halftone"),
        ("transparency", int | None, None, "surface transparency 0-100"),
        ("solid_fill", bool, False, "solid surface and cut pattern in the colour"),
    ],
    "override_element_graphics": [
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("element_ids", Ids | None, None, "elements to override (or use category + parameter)"),
        ("color", str | list[int] | None, None, "#RRGGBB or [r, g, b]"),
        ("halftone", bool | None, None, "halftone"),
        ("line_weight", int | None, None, "projection line weight 1-16"),
        ("category", str | None, None, "colour every element of this category in the view ..."),
        (
            "parameter",
            str | None,
            None,
            "... by the value of this parameter (one colour per value)",
        ),
    ],
    "clear_element_overrides": [
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("element_ids", Ids | None, None, "elements to clear (default: every element of the view)"),
    ],
    # parameters
    "list_shared_parameters": [
        (
            "source",
            Literal["model", "file"],
            "model",
            "model: shared parameters bound in the model; file: the definitions of the shared "
            "parameter file Revit is set to",
        ),
        ("group", str | None, None, "file: only this group"),
        ("contains", str | None, None, "name filter"),
        ("limit", int, 500, "maximum parameters returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
    ],
    "list_project_parameters": [],
    "list_category_parameters": [("category", str, REQUIRED, "category name or OST_ name")],
    "create_shared_parameter": [
        ("name", str, REQUIRED, "parameter name"),
        (
            "data_type",
            str,
            "text",
            "text, integer, number, length, area, volume, angle, yesno, url, material or an "
            "autodesk.spec id",
        ),
        ("group", str, "RIFT", "group of the shared parameter file"),
        ("description", str | None, None, "tooltip"),
        ("visible", bool, True, "visible to users"),
    ],
    "create_project_parameter": [
        ("name", str, REQUIRED, "parameter name"),
        ("data_type", str, "text", "as create_shared_parameter"),
        ("categories", list[str], REQUIRED, "category names"),
        ("binding", Literal["instance", "type"], "instance", "instance or type"),
        ("group", str, "Data", "GroupTypeId member: Data, IdentityData, Text, Constraints…"),
    ],
    "bind_shared_parameter": [
        ("name", str, REQUIRED, "parameter name in the current shared parameter file"),
        ("categories", list[str], REQUIRED, "category names"),
        ("binding", Literal["instance", "type"], "instance", "instance or type"),
        ("group", str, "Data", "GroupTypeId member"),
    ],
    "remove_parameter_binding": [
        ("parameter", str, REQUIRED, "project or shared parameter name, or shared parameter GUID"),
        (
            "categories",
            list[str] | None,
            None,
            "only remove these categories (default: the whole binding, values and schedule "
            "columns included); refused when a schedule of a kept category would lose its column",
        ),
    ],
    # schedules
    "list_schedules": [],
    "get_schedule_data": [
        ("schedule", Ref, REQUIRED, "schedule id or name"),
        ("limit", int, 500, "maximum rows returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
        ("element_ids", bool, False, "also the element ids behind each body row"),
    ],
    "get_schedule_definition": [("schedule", Ref, REQUIRED, "schedule id or name")],
    "create_schedule": [
        ("category", str, REQUIRED, "category name"),
        ("name", str, REQUIRED, "schedule name"),
        ("fields", list[str] | None, None, "schedulable field names"),
    ],
    "add_schedule_field": [
        ("schedule", Ref, REQUIRED, "schedule id or name"),
        ("fields", list[str], REQUIRED, "schedulable field names"),
        ("hidden", bool, False, "add them hidden"),
    ],
    "get_schedulable_fields": [
        ("schedule", Ref, REQUIRED, "schedule id or name"),
        ("contains", str | None, None, "name filter"),
        ("include_present", bool, False, "also list the fields already in the schedule"),
    ],
    "set_schedule_sort_filter": [
        ("schedule", Ref, REQUIRED, "schedule id or name"),
        (
            "sort",
            list[dict[str, Any]] | None,
            None,
            "[{field, order: ascending|descending, header?, footer?, blank_line?}] replaces the "
            "sorting/grouping; [] clears it; fields by name or column heading",
        ),
        (
            "filters",
            list[dict[str, Any]] | None,
            None,
            "[{field, operator, value, unit?}] replaces the filters; [] clears them; operators "
            "equals, not_equals, greater, greater_or_equal, less, less_or_equal, contains, "
            "not_contains, begins_with, not_begins_with, ends_with, not_ends_with, has_value, "
            "has_no_value; lengths in mm, other numbers in project units, unit raw for internal",
        ),
        ("itemized", bool | None, None, "itemize every instance"),
    ],
    "format_schedule_field": [
        ("schedule", Ref, REQUIRED, "schedule id or name"),
        (
            "fields",
            list[dict[str, Any]],
            REQUIRED,
            "[{field, heading?, hidden?, alignment?: left|center|right, width_mm?, display?: "
            "standard|totals|min|max|min_max, accuracy?}]; only the keys given change",
        ),
    ],
    # sheets
    "list_sheets": [],
    "list_titleblocks": [],
    "get_titleblock_parameters": [("sheet", Ref, REQUIRED, "sheet number, name or id")],
    "create_sheet": [
        ("number", str, REQUIRED, "sheet number"),
        ("name", str, REQUIRED, "sheet name"),
        ("titleblock", Ref | None, None, "title block type id or name (default: the most used)"),
        ("placeholder", bool, False, "a placeholder sheet (no title block, listed in sheet lists)"),
    ],
    "place_view_on_sheet": [
        ("view", Ref, REQUIRED, "view or schedule id or name"),
        ("sheet", Ref, REQUIRED, "sheet number, name or id"),
        (
            "x_mm",
            float | None,
            None,
            "x on the sheet, mm: the centre of a view, the top-left corner of a schedule "
            "(default: sheet centre)",
        ),
        (
            "y_mm",
            float | None,
            None,
            "y on the sheet, mm: the centre of a view, the top-left corner of a schedule",
        ),
    ],
    "renumber_sheets": [
        ("mapping", list[dict[str, str]], REQUIRED, "[{from, to}] sheet numbers; swaps allowed"),
    ],
    # materials
    "list_materials": [("contains", str | None, None, "name filter")],
    "get_material_properties": [("material", Ref, REQUIRED, "material id or name")],
    "create_material": [
        ("name", str, REQUIRED, "material name"),
        ("color", str | list[int] | None, None, "#RRGGBB or [r, g, b]"),
        ("transparency", int | None, None, "0-100"),
        ("material_class", str | None, None, "material class"),
        ("from_material", Ref | None, None, "duplicate this material instead of starting empty"),
    ],
    "assign_material_to_element": [
        ("element_ids", Ids, REQUIRED, "elements"),
        ("material", Ref, REQUIRED, "material id or name"),
        ("parameter", str | None, None, "material parameter name (default: Material)"),
    ],
    # families
    "list_loaded_families": [("category", str | None, None, "category name")],
    "list_family_types": [
        ("family", Ref | None, None, "family id or name (or use category)"),
        (
            "category",
            str | None,
            None,
            "every loadable type of this category, grouped by family (when no family is given)",
        ),
        ("limit", int, 500, "maximum types returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
    ],
    "get_family_instances": [
        ("family", Ref, REQUIRED, "family id or name"),
        ("type", Ref | None, None, "one type of the family"),
        ("limit", int, 500, "maximum instances returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
    ],
    "duplicate_family_type": [
        ("type", Ref, REQUIRED, "type id or name (family or system type)"),
        ("family", Ref | None, None, "family, to disambiguate a type name"),
        ("new_name", str, REQUIRED, "name of the copy"),
    ],
    "rename_family_type": [
        ("type", Ref, REQUIRED, "type id or name"),
        ("family", Ref | None, None, "family, to disambiguate a type name"),
        ("new_name", str, REQUIRED, "new name"),
    ],
    "list_family_templates": [
        ("language", str | None, None, "part of the language subfolder name (e.g. 'French')"),
        ("category", str | None, None, "part of the template name (e.g. 'Furniture')"),
    ],
    "create_family": [
        (
            "template",
            str,
            REQUIRED,
            "family template: name of an installed .rft (e.g. 'Metric Generic Model') "
            "or its absolute path (list_family_templates)",
        ),
        ("name", str, REQUIRED, "name of the new family"),
        (
            "body",
            str | None,
            None,
            "IronPython run inside the family document: fdoc, project, app, F (rift_family: "
            "ref_plane, param, set_type, label_dim, box, extrusion, sweep, revolution, blend, "
            "subcategory, material, visibility, symbolic_lines, detail_lines, text, nest…), MM",
        ),
        (
            "save_to",
            str | None,
            None,
            "absolute folder (the file takes the family name) or .rfa path; nothing is written "
            "during a dry run",
        ),
        ("load", bool, True, "load the family into the model"),
        ("overwrite", bool, False, "replace a loaded family of that name, or an existing .rfa"),
        ("overwrite_parameters", bool, False, "when replacing, also replace the type values"),
        (
            "place",
            dict[str, Any] | bool | None,
            None,
            "place one instance: {type, level, at_mm: [x, y, z], view} (true: defaults)",
        ),
        ("flex", bool, True, "apply every type in turn; a family that fails is not loaded"),
    ],
    "edit_family": [
        ("family", Ref | None, None, "a family of the model (name or id)"),
        ("path", str | None, None, "or an absolute .rfa of the library"),
        (
            "body",
            str | None,
            None,
            "IronPython run inside the family document (see create_family)",
        ),
        (
            "save_to",
            str | None,
            None,
            "absolute folder or .rfa path; with path and overwrite, the file itself is rewritten",
        ),
        ("overwrite", bool, False, "replace an existing file or a loaded family of that name"),
        ("reload", bool, True, "reload into the model; placed instances follow"),
        ("overwrite_parameters", bool, False, "when reloading, also replace the type values"),
        ("flex", bool, True, "apply every type in turn; a family that fails is not reloaded"),
    ],
    "set_type_layers": [
        ("type", Ref, REQUIRED, "wall, floor, roof or ceiling type (name or id)"),
        ("new_name", str | None, None, "duplicate the type first and change the copy"),
        (
            "layers",
            list[dict[str, Any]],
            REQUIRED,
            "from the exterior/top side: [{function: structure|substrate|insulation|finish1|"
            "finish2|membrane, material, thickness_mm, core: false, wraps: false}]",
        ),
        (
            "wrapping",
            dict[str, Any] | None,
            None,
            "{inserts: none|exterior|interior|both, ends: none|exterior|interior}",
        ),
    ],
    "load_family": [
        ("path", str, REQUIRED, "absolute path of the .rfa file"),
        ("overwrite", bool, False, "reload a family already in the model"),
        (
            "overwrite_parameters",
            bool,
            False,
            "when reloading, also replace the parameter values of existing types",
        ),
    ],
    "replace_family_type": [
        ("from_type", Ref, REQUIRED, "type id or name whose instances change"),
        ("to_type", Ref, REQUIRED, "type id or name they get (same category)"),
        ("family", Ref | None, None, "family of from_type, to disambiguate a type name"),
        ("to_family", Ref | None, None, "family of to_type (default: family)"),
        ("element_ids", Ids | None, None, "only these instances (default: every instance)"),
        ("limit_listed", int, 200, "instance ids listed in the result"),
    ],
    "unload_family": [
        (
            "family",
            Ref,
            REQUIRED,
            "loadable family id or name (deleted with its types and instances)",
        ),
        ("category", str | None, None, "family category, to disambiguate a name"),
        (
            "expected_instances",
            int | None,
            None,
            "refuse unless the family has exactly this many placed instances",
        ),
    ],
    # elements
    "list_levels": [],
    # M6 — AutoCAD (ADR-038): objects are referred to by handle; counts cover model and paper spaces
    "acad_describe_drawing": [],
    "acad_list_layers": [
        ("name_like", str | None, None, "only layers whose name matches (wildcards * and ?)"),
    ],
    "acad_list_blocks": [
        ("name_like", str | None, None, "only blocks whose name matches (wildcards * and ?)"),
        ("include_anonymous", bool, False, "also list anonymous blocks (*U, *D…)"),
    ],
    "acad_list_xrefs": [],
    "acad_list_layouts": [],
    "acad_find_entities": [
        ("layer", str | None, None, "layer name, wildcards * and ? allowed"),
        (
            "dxf_class",
            str | None,
            None,
            "DXF class: LINE, LWPOLYLINE, INSERT, TEXT, MTEXT…",
        ),
        ("space", Literal["model", "paper", "all"], "all", "model space, paper spaces or both"),
        (
            "within",
            dict[str, list[float]] | None,
            None,
            "window {min: [x, y], max: [x, y]} the extents must fall inside",
        ),
        ("limit", int, 500, "at most this many rows (1-5000); the total is still counted"),
    ],
    "list_views": [("view_type", str | None, None, "FloorPlan, CeilingPlan, Section, Elevation…")],
    # Revit window (M4): the selection and the view change, the model does not
    "select_elements": [("element_ids", Ids, REQUIRED, "element ids; an empty list clears")],
    "show_element": [("element_ids", Ids, REQUIRED, "element ids to select and zoom on")],
    "activate_view": [("view", Ref, REQUIRED, "view id or name")],
    "get_element": [("element_ids", Ids, REQUIRED, "element ids")],
    "get_element_parameters": [
        ("element_ids", Ids, REQUIRED, "element ids"),
        ("include_type", bool, True, "include type parameters"),
        ("names", list[str] | None, None, "only these parameter names"),
    ],
    "find_elements": [
        ("category", str, REQUIRED, "category name"),
        ("view", Ref | None, None, "only what this view shows"),
        ("type", Ref | None, None, "type id or name"),
        (
            "rules",
            list[dict[str, Any]] | None,
            None,
            "[{parameter, operator, value}]: equals, not_equals, contains, begins_with, greater, "
            "less, has_value, has_no_value; numbers in mm for lengths",
        ),
        ("limit", int, 500, "maximum elements returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
        (
            "link",
            Ref | None,
            None,
            "search the document of this Revit link (instance or type id or name); ids returned "
            "are the link's, tagged with link_instance",
        ),
    ],
    "get_view_elements": [
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("category", str | None, None, "only this category"),
        ("limit", int, 200, "maximum elements returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
    ],
    "set_element_parameters": [
        (
            "items",
            list[dict[str, Any]],
            REQUIRED,
            "[{id, parameter, value}]: text as is, numbers in mm for lengths, '12 mm' strings, "
            "element ids, true/false; parameter may be 'GUID:<guid>'; {sheet, parameter, value} "
            "sets the title block of a sheet (instance, then type)",
        ),
    ],
    "set_type_parameters": [
        ("items", list[dict[str, Any]], REQUIRED, "[{type_id or id, parameter, value}]"),
    ],
    "delete_elements": [("element_ids", Ids, REQUIRED, "elements to delete")],
    # lint
    "get_warnings_summary": [("sample", int, 5, "element ids kept per warning")],
    "find_untagged_elements": [
        ("category", str, REQUIRED, "category name"),
        ("view", Ref | None, None, "view id or name (default: active view)"),
        ("limit", int, 500, "maximum elements returned"),
        ("offset", int, 0, "rows to skip before the first one returned (pagination)"),
    ],
    "audit_model": [],
    "purge_unused": [
        ("categories", list[str] | None, None, "only these categories"),
        ("limit_listed", int, 200, "elements listed in the result"),
    ],
    # safety
    "survey": [
        (
            "element_ids",
            Ids,
            REQUIRED,
            "elements, types, templates, filters or materials to change",
        ),
        ("limit", int | None, None, "former name of max_per_group"),
        ("max_per_group", int, 100, "sample ids kept per group; counts stay exact unless stopped"),
        (
            "groups",
            list[str] | None,
            None,
            "only these groups: instances_of_type, views_using_template, views_using_filter, "
            "sheets, elements_using_material, hosted, dependents, joined, grouped, tagged_by, "
            "dimensioned_by, scheduled_in (default: all)",
        ),
        (
            "budget_s",
            int,
            20,
            "stop after this many seconds and say what was not checked (under timeout_s - 5)",
        ),
    ],
    "batch": [
        (
            "items",
            list[dict[str, Any]],
            REQUIRED,
            "[{tool, inputs}] typed write tools run in order as one undo entry",
        ),
    ],
}

#: M7 (ADR-042): everything a user does in Revit, arguments in their own module.
ARGS.update(M7_ARGS)

#: M8 (ADR-043): each fragment brings the arguments of its typed tools; a name already taken is
#: refused here, before the server starts.
_FRAGMENT_ARGS: dict[str, list[tuple[str, Any, Any, str]]] = {}
for _f in load_fragments():
    for _name, _args in _f.args.items():
        if _name in ARGS or _name in _FRAGMENT_ARGS:
            raise RiftError("BAD_REQUEST", f"fragment {_f.domain}: {_name} already has arguments")
        _FRAGMENT_ARGS[_name] = _args
ARGS.update(_FRAGMENT_ARGS)

#: Tools whose ``limit`` is a page (1-5000): M7's and every fragment's.
PAGED = frozenset(M7_ARGS) | frozenset(_FRAGMENT_ARGS)

#: The arguments every typed write shares. Their descriptions are a few words on purpose: they
#: are repeated on every tool, and ``server.INSTRUCTIONS`` explains them once (the same holds
#: for ``timeout_s`` and for ``expected_document`` on a read, in ``signature``). The last two
#: are accepted and not published (``publish.HIDDEN``).
WRITE_ARGS: list[tuple[str, Any, Any, str]] = [
    ("expected_document", str, REQUIRED, "document to change"),
    ("dry_run", bool, True, "false keeps the change"),
    ("policy", Literal["auto", "ask"], "auto", "ask: Keep/Discard in Revit (never needed)"),
    ("allow_reference", bool, False, "no effect since ADR-037 (kept for older clients)"),
]

#: Typed writes that delete (``# rift-tool: write deletes``): in Heimdall the server asks the
#: user's agreement before keeping them, alone or in a ``batch`` (ADR-037, :mod:`rift_mcp.mode`).
DELETES = frozenset({"remove_parameter_binding", "unload_family"}) | frozenset(
    n for f in load_fragments() for n in f.deletes
)


def write_args(name: str) -> list[tuple[str, Any, Any, str]]:
    return WRITE_ARGS


def signature(name: str, writes: bool) -> inspect.Signature:
    params = []
    for arg, kind, default, description in ARGS[name] + (write_args(name) if writes else []):
        annotation = Annotated[kind, Field(description=description)]
        params.append(
            inspect.Parameter(
                arg, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=annotation
            )
        )
    if not writes:
        params.append(
            inspect.Parameter(
                "expected_document",
                inspect.Parameter.KEYWORD_ONLY,
                default=None,
                annotation=Annotated[str | None, Field(description="refused unless active")],
            )
        )
    params.append(
        inspect.Parameter(
            "timeout_s",
            inspect.Parameter.KEYWORD_ONLY,
            default=120,
            annotation=Annotated[int, Field(ge=1, le=MAX_TIMEOUT_S, description="deadline, s")],
        )
    )
    params.append(
        inspect.Parameter(
            "pid", inspect.Parameter.KEYWORD_ONLY, default=None, annotation=int | None
        )
    )
    return inspect.Signature(params, return_annotation=dict[str, Any])


WRITE_KEYS = ("dry_run", "policy", "allow_reference")

#: ADR-041: tools whose ``save_to`` becomes the run's declared write path (``args.writes``).
FAMILY_FILE_TOOLS = frozenset({"create_family", "edit_family"})


def refuse_agent_tools_in_batch(items: Any) -> None:
    """Field-delivery audit R1: the family tools run a body written by the assistant, under the
    assistant's trust; ``batch`` runs its items with the shipped trust, so they run on their own
    only (the add-in refuses them too)."""
    for item in items if isinstance(items, list) else []:
        tool = item.get("tool") if isinstance(item, dict) else None
        if tool in FAMILY_FILE_TOOLS:
            raise RiftError(
                "BAD_REQUEST",
                "create_family and edit_family cannot run inside batch; call them on their own "
                f"('{tool}' runs code written by the assistant)",
            )


def _absolute(path: str) -> bool:
    p = str(path).strip().strip('"')
    return len(p) > 3 and (p[1:3] == ":\\" or p.startswith("\\\\"))


def family_writes(name: str, inputs: dict[str, Any]) -> list[str]:
    """The .rfa a family tool may write, from ``save_to`` (a folder or a file) and ``path``."""
    writes: list[str] = []
    save_to = inputs.get("save_to")
    if save_to:
        s = str(save_to).strip().strip('"')
        if not _absolute(s):
            raise RiftError("BAD_REQUEST", "save_to must be an absolute folder or .rfa path")
        if s.lower().endswith(".rfa"):
            writes.append(s)
        else:
            stem = inputs.get("name") or inputs.get("family")
            if not stem and inputs.get("path"):
                stem = str(inputs["path"]).replace("/", "\\").split("\\")[-1][:-4]
            if not stem or not isinstance(stem, str):
                raise RiftError(
                    "BAD_REQUEST", "save_to is a folder: pass the family name or a .rfa path"
                )
            writes.append(s.rstrip("\\/") + "\\" + stem + ".rfa")
    path = inputs.get("path")
    if name == "edit_family" and path and inputs.get("overwrite"):
        p = str(path).strip().strip('"')
        if not _absolute(p):
            raise RiftError("BAD_REQUEST", "path must be an absolute .rfa path")
        if p.lower() not in [w.lower() for w in writes]:
            writes.append(p)
    return writes


def body_warnings(inputs: dict[str, Any], modes: Any = None) -> list[dict[str, Any]]:
    """The lint warnings of the ``body`` of ``create_family`` or ``edit_family``: what fails
    inside the transaction the tool holds open (LoadFamily, Close), a name the body's short
    namespace lacks, an API name that is gone. Warnings only: the body is sent whatever they
    say, and they come back with the answer, or with the error when the body then fails."""
    body = inputs.get("body")
    if not isinstance(body, str) or not body.strip():
        return []
    if inputs.get("language", "python") != "python":
        return []
    report = lint(body, unrestricted=getattr(modes, "mode", None) == LOKI, context="family_body")
    return [w.to_dict() for w in report.warnings]


#: ADR-042 §2: a page is at most this many rows.
MAX_LIMIT = 5000
#: Margin a budgeted read keeps under its timeout, to return what it checked.
BUDGET_MARGIN_S = 5
#: ADR-042 §4: files Revit reads for a typed write, by tool: argument and allowed extensions.
READ_PATHS: dict[str, tuple[str, tuple[str, ...]]] = {"import_cad": ("path", (".dwg", ".dxf"))}
READ_PATHS.update({k: v for f in load_fragments() for k, v in f.read_paths.items()})


def check_bounds(name: str, inputs: dict[str, Any], timeout_s: int) -> None:
    """Pagination and budgets are refused before anything is sent when out of range; the cap on
    limit applies to the M7 and M8 tools (older tools keep theirs, read by the server's own
    exports)."""
    offset = inputs.get("offset")
    if offset is not None and int(offset) < 0:
        raise RiftError("BAD_REQUEST", "offset must be 0 or more")
    limit = inputs.get("limit")
    if limit is not None and name in PAGED and not 1 <= int(limit) <= MAX_LIMIT:
        raise RiftError("BAD_REQUEST", f"limit must be between 1 and {MAX_LIMIT}")
    budget = inputs.get("budget_s")
    if budget is not None and not 0 < float(budget) < timeout_s - BUDGET_MARGIN_S:
        raise RiftError(
            "BAD_REQUEST",
            f"budget_s must be positive and under timeout_s - {BUDGET_MARGIN_S} "
            f"({timeout_s - BUDGET_MARGIN_S} s here): raise timeout_s or lower budget_s",
        )


def check_read_path(path: Any, extensions: tuple[str, ...]) -> str:
    """A file Revit will read on the assistant's request (ADR-042 §4): absolute, local or UNC,
    no device prefix, no URL, no '..', an allowed extension, and present on this machine."""
    from pathlib import Path

    p = str(path or "").strip().strip('"')
    lowered = p.lower()
    if lowered.startswith(("\\\\?\\", "\\\\.\\")) or "://" in p or lowered.startswith("file:"):
        raise RiftError("BAD_REQUEST", "the path must be a plain local or network file path")
    if not _absolute(p) or ".." in p.replace("/", "\\").split("\\"):
        raise RiftError("BAD_REQUEST", "the path must be absolute, without '..'")
    if not lowered.endswith(extensions):
        raise RiftError("BAD_REQUEST", "the file must be " + ", ".join(extensions))
    if not Path(p).is_file():
        raise RiftError("BAD_REQUEST", f"no such file: {p}")
    return p


async def call_typed(
    client: Caller, name: str, writes: bool, kwargs: dict[str, Any]
) -> dict[str, Any]:
    kwargs = dict(kwargs)
    kwargs.pop("pid", None)
    timeout_s = int(kwargs.pop("timeout_s", 120))
    check_bounds(name, kwargs, timeout_s)
    if name in READ_PATHS:
        key, extensions = READ_PATHS[name]
        kwargs[key] = check_read_path(kwargs.get(key), extensions)
    document = kwargs.pop("expected_document", None)
    if writes and not (document or "").strip():
        raise RiftError(
            "EXPECTED_DOCUMENT_REQUIRED",
            f"{name} changes the model: pass expected_document (the document's path or title)",
        )
    args: dict[str, Any] = {"name": name, "timeout_s": timeout_s}
    for key in WRITE_KEYS:
        if key in kwargs:
            args[key] = kwargs.pop(key)
    args["inputs"] = {k: v for k, v in kwargs.items() if v is not None}
    if name == "batch":
        refuse_agent_tools_in_batch(args["inputs"].get("items"))
    warnings: list[dict[str, Any]] = []
    if name in FAMILY_FILE_TOOLS:
        paths = family_writes(name, args["inputs"])
        if paths:
            args["writes"] = paths
        warnings = body_warnings(args["inputs"], getattr(client, "modes", None))
    try:
        response = await client.call(
            "tool",
            args,
            timeout_s=timeout_s + JOB_MARGIN_S + (600 if args.get("policy") == "ask" else 0),
            wait_s=min(timeout_s + 5, PIPE_WAIT_S),
            tool=name,
            expected_document=expected_document(document),
        )
    except RiftError as exc:
        failure = readable(exc)
        if warnings and failure.code == "SCRIPT_ERROR":
            failure = RiftError(
                failure.code, failure.message + lint_hint(warnings), failure.details
            )
        raise failure from exc
    result = response.get("result") or {}
    run = result.get("run") or {}
    out: dict[str, Any] = {"ok": True, "tool": name, "result": result.get("result")}
    if warnings:
        out["lint"] = {"warnings": warnings}
    if result.get("result_ref"):
        out["result_ref"] = result["result_ref"]
        out["preview"] = run.get("preview")
    if writes:
        for key in ("outcome", "reason", "dry_run", "history_id", "changes", "policy_applied"):
            out[key] = run.get(key)
    out["run"] = run
    out["target"] = response.get("target")
    if response.get("job"):
        out["job"] = response["job"]
    return out


def readable(exc: RiftError) -> RiftError:
    """A typed tool's ``SCRIPT_ERROR``: the tool's own message, without the line (it counts the
    shared prelude)."""
    if exc.code != "SCRIPT_ERROR" or not isinstance(exc.details, dict):
        return exc
    error = exc.details.get("error")
    text = error.get("message") if isinstance(error, dict) else None
    if not isinstance(text, str) or not text.strip():
        return exc
    return RiftError(exc.code, text.strip()[:500], exc.details)


Guarded = Callable[..., Awaitable[dict[str, Any]]]


def make_tool(
    name: str, writes: bool, guarded: Guarded, hosts: tuple[str, ...] = ("revit",)
) -> Callable[..., Awaitable[dict[str, Any]]]:
    """An MCP tool function whose signature (hence its input schema) comes from ``ARGS``; the
    call goes to an instance of ``hosts`` (ADR-038)."""

    async def tool(**kwargs: Any) -> dict[str, Any]:
        return await guarded(
            kwargs.get("pid"), lambda c: call_typed(c, name, writes, kwargs), hosts
        )

    tool.__name__ = name
    tool.__signature__ = signature(name, writes)  # type: ignore[attr-defined]
    return tool


def read_result_ref(ref: str, root: Any = None) -> dict[str, Any]:
    """``result_ref``: a result journaled by the add-in (``runs/<folder>/result.json``)."""
    from pathlib import Path

    base = Path(root or data_root()).resolve()
    runs = (base / "runs").resolve()
    path = (base / ref).resolve()
    if not path.is_relative_to(runs) or path.suffix not in (".json", ".txt"):
        raise RiftError("BAD_REQUEST", f"not a journaled result: {ref!r}")
    if not path.is_file():
        raise RiftError("BAD_REQUEST", f"result {ref!r} not found (journals are kept 14 days)")
    text = path.read_text(encoding="utf-8")
    return {"ok": True, "ref": ref, "result": json.loads(text) if path.suffix == ".json" else text}
