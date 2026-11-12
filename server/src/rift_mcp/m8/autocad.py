# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``autocad`` (ADR-043, ADR-044): guarded writes in AutoCAD.

AutoCAD gets the promise RIFT keeps in Revit: a change is named, dry-run by default, kept as one
undo entry with a change receipt (added, modified and erased objects by class and by layer, with
sample handles), refused without a working mode, and Heimdall asks the user before deleting,
closing a drawing or changing external references. The typed tools are scripts of
``addin/src/Rift.Scripting/Tools/AutoCad/`` run under the AutoCAD write guard
(``Rift.AutoCAD/Guard/AcadWriteGuard.cs``); drawing life cycle, plotting and external references
are C# operations of ``Rift.AutoCAD/Ops/`` (they run outside any transaction AutoCAD could undo).
"""

from __future__ import annotations

import re
from typing import Any, Literal

from ..fragment import (
    PAGE,
    REQUIRED,
    Fragment,
    Op,
    SelftestCheck,
    SelftestContext,
    SkipCheck,
    operation,
    read,
    write,
)

ACAD = ("autocad",)
TOOLSET = "autocad"

Handles = list[str]
XY = list[float]

_SPACE = (
    "space",
    Literal["model", "paper"],
    "model",
    "model space, or the paper space of layout",
)
_LAYOUT = ("layout", str | None, None, "with space paper: the layout's name (acad_list_layouts)")
_HANDLES = ("handles", Handles, REQUIRED, "handles of the objects (hexadecimal, from a read)")


def _r(name: str, description: str) -> Any:
    return read(name, TOOLSET, "AutoCAD: " + description, hosts=ACAD)


def _w(name: str, description: str, **kw: bool) -> Any:
    return write(name, TOOLSET, "AutoCAD: " + description, hosts=ACAD, **kw)


async def _acad_reads(ctx: SelftestContext) -> str:
    """The new reads answer on the active drawing (AutoCAD only)."""
    from ..tools import typed

    host = getattr(getattr(ctx.client, "instance", None), "host", "revit")
    if host != "autocad":
        raise SkipCheck("AutoCAD tools: run the selftest against an AutoCAD instance")
    ext = await typed.call_typed(ctx.client, "acad_get_extents", False, {})
    assert "computed" in ext["result"], ext["result"]
    styles = await typed.call_typed(
        ctx.client, "acad_list_styles", False, {"kind": "linetypes", "limit": 5}
    )
    page = styles["result"]
    assert "total" in page and "next_offset" in page, sorted(page)
    return f"{len(ext['result']['computed'])} space(s) with objects, {page['total']} linetype(s)"


FRAGMENT = Fragment(
    domain="autocad",
    title="guarded writes in AutoCAD: dry run, one undo entry, receipts by class and layer",
    tools=(
        # -- reads the writes need
        _r(
            "acad_get_entities",
            "the properties of objects given by handle: class, layer, colour, linetype, "
            "lineweight, extents, space and layout, and their geometry (points, radius, angles "
            "in degrees, text, block attributes, dimension measurement).",
        ),
        _r(
            "acad_find_text",
            "texts that contain a string (single-line and multiline text, attribute values, "
            "dimension overrides) in model and paper spaces, with handle, layer and layout; paged.",
        ),
        _r(
            "acad_list_styles",
            "text styles, dimension styles, linetypes or page setups (named setups and each "
            "layout's plotter, paper and plot style table); paged.",
        ),
        _r(
            "acad_get_selection",
            "the objects the user selected before the call (pickfirst set), with handle, class, "
            "layer and layout; the selection is not changed.",
        ),
        _r(
            "acad_get_extents",
            "the drawing's extents: the header values and those computed from the objects of "
            "each space, with the units.",
        ),
        # -- writes (dry run by default, one undo entry when kept)
        _w(
            "acad_edit_layers",
            "create layers, rename them, or set colour, linetype, lineweight, on/off, frozen, "
            "locked, plottable, description. Removing an unused layer is acad_purge.",
            overwrites=True,
        ),
        _w(
            "acad_create_entities",
            "draw lines, polylines, circles, arcs, texts, mtexts, hatches and dimensions from "
            "points in drawing units, in model space or a layout's paper space.",
        ),
        _w(
            "acad_transform_entities",
            "move, copy, rotate, scale or mirror objects given by handle (drawing units, degrees).",
            overwrites=True,
        ),
        _w(
            "acad_set_entity_properties",
            "change the layer, colour, linetype or lineweight of objects given by handle.",
            overwrites=True,
        ),
        _w(
            "acad_erase_entities",
            "erase objects given by handle; Heimdall asks the user before keeping.",
            deletes=True,
        ),
        _w(
            "acad_insert_block",
            "insert a block defined in the drawing at a point, with scale, rotation and "
            "attribute values.",
        ),
        _w(
            "acad_set_block_attributes",
            "set attribute values of block references, by handle or by block and layout (title "
            "blocks); a missing tag is skipped, not fatal.",
            overwrites=True,
        ),
        _w(
            "acad_edit_layouts",
            "create or rename a layout, or add a viewport to one (centre, size, model view "
            "centre, scale).",
            overwrites=True,
        ),
        _w(
            "acad_replace_text",
            "find and replace a string in texts, mtexts, attributes and dimension overrides; the "
            "dry run lists every change (old and new) before anything is kept.",
            overwrites=True,
        ),
        _w(
            "acad_purge",
            "remove unused layers, blocks, linetypes, text and dimension styles that AutoCAD "
            "says can be purged; the dry run lists them; Heimdall asks before keeping.",
            deletes=True,
        ),
        # -- operations outside any transaction AutoCAD could undo
        operation(
            "acad_edit_xrefs",
            TOOLSET,
            "AutoCAD: attach or overlay a .dwg as an external reference, detach, reload, unload, "
            "or change one's path. Outside undo, no dry run: Heimdall asks the user first.",
            "acadxref.edit",
            risk="never_auto",
            destructive=True,
            hosts=ACAD,
        ),
        operation(
            "acad_open_drawing",
            TOOLSET,
            "AutoCAD: open a .dwg or .dxf drawing the user named (it becomes active); a template "
            "is never opened.",
            "acaddoc.open",
            hosts=ACAD,
        ),
        operation(
            "acad_save_drawing",
            TOOLSET,
            "AutoCAD: save the drawing named by expected_document, or save it as a new .dwg. "
            "Needs a working mode; saved at once.",
            "acaddoc.save",
            risk="never_auto",
            destructive=True,
            hosts=ACAD,
        ),
        operation(
            "acad_close_drawing",
            TOOLSET,
            "AutoCAD: close the drawing named by expected_document (the active one included), "
            "saving it or not. In Heimdall the user agrees first.",
            "acaddoc.close",
            risk="never_auto",
            destructive=True,
            hosts=ACAD,
        ),
        operation(
            "acad_export_pdf",
            TOOLSET,
            "AutoCAD: plot layouts to PDF or DWF files, one per layout, in a folder the user "
            "chose, with each layout's page setup; the drawing does not change.",
            "acadplot.export",
            hosts=ACAD,
        ),
    ),
    args={
        "acad_get_entities": [_HANDLES],
        "acad_find_text": [
            ("find", str, REQUIRED, "the string to look for (literal, not a pattern)"),
            ("match_case", bool, False, "match upper and lower case exactly"),
            ("layer", str | None, None, "only on layers matching this name (wildcards * ?)"),
            ("space", Literal["model", "paper", "all"], "all", "model space, paper spaces or both"),
        ]
        + PAGE,
        "acad_list_styles": [
            (
                "kind",
                Literal["text_styles", "dim_styles", "linetypes", "page_setups"],
                REQUIRED,
                "which resource",
            ),
            ("name_like", str | None, None, "only names matching (wildcards * and ?)"),
        ]
        + PAGE,
        "acad_get_selection": list(PAGE),
        "acad_get_extents": [],
        "acad_edit_layers": [
            ("operation", Literal["create", "rename", "set"], REQUIRED, "what to do"),
            (
                "items",
                list[dict[str, Any]],
                REQUIRED,
                "layers: {name, new_name (rename), color (1-255, ByLayer, ByBlock or [r,g,b]), "
                "linetype, lineweight (hundredths of mm, ByLayer, Default), on, frozen, locked, "
                "plottable, description}",
            ),
        ],
        "acad_create_entities": [
            (
                "items",
                list[dict[str, Any]],
                REQUIRED,
                "objects: {kind: line|polyline|circle|arc|text|mtext|hatch|dimension, points, "
                "center, radius, start_angle, end_angle, point, text, height, width, rotation, "
                "closed, bulges, pattern, scale, line_point, style, layer, color}",
            ),
            _SPACE,
            _LAYOUT,
        ],
        "acad_transform_entities": [
            (
                "operation",
                Literal["move", "copy", "rotate", "scale", "mirror"],
                REQUIRED,
                "the transformation",
            ),
            _HANDLES,
            ("vector", XY | None, None, "move/copy: displacement [dx, dy] or [dx, dy, dz]"),
            ("base_point", XY | None, None, "rotate/scale: the fixed point"),
            ("angle", float | None, None, "rotate: degrees, counter-clockwise"),
            ("factor", float | None, None, "scale: factor > 0"),
            ("line", list[XY] | None, None, "mirror: two points of the mirror line"),
            ("erase_source", bool, False, "mirror: replace the originals instead of copying"),
        ],
        "acad_set_entity_properties": [
            _HANDLES,
            ("layer", str | None, None, "an existing, unlocked layer"),
            ("color", int | str | list[int] | None, None, "1-255, ByLayer, ByBlock or [r, g, b]"),
            ("linetype", str | None, None, "a loaded linetype, ByLayer or ByBlock"),
            (
                "lineweight",
                int | str | None,
                None,
                "hundredths of mm (25 = 0.25 mm), ByLayer, ByBlock, Default",
            ),
        ],
        "acad_erase_entities": [_HANDLES],
        "acad_insert_block": [
            ("block", str, REQUIRED, "name of a block defined in the drawing"),
            ("point", XY, REQUIRED, "insertion point [x, y] or [x, y, z], drawing units"),
            ("scale", float, 1.0, "uniform scale"),
            ("rotation", float, 0.0, "degrees, counter-clockwise"),
            ("attributes", dict[str, str] | None, None, "attribute tag -> value"),
            ("layer", str | None, None, "layer of the reference"),
            _SPACE,
            _LAYOUT,
        ],
        "acad_set_block_attributes": [
            (
                "items",
                list[dict[str, Any]],
                REQUIRED,
                "{handle} or {block, layout?}, with values {tag: value}",
            ),
        ],
        "acad_edit_layouts": [
            ("operation", Literal["create", "rename", "add_viewport"], REQUIRED, "what to do"),
            ("name", str | None, None, "create/rename: the layout"),
            ("new_name", str | None, None, "rename: the new name"),
            ("layout", str | None, None, "add_viewport: the layout that receives it"),
            ("center", XY | None, None, "add_viewport: centre on the paper"),
            ("width", float | None, None, "add_viewport: width, paper units"),
            ("height", float | None, None, "add_viewport: height, paper units"),
            ("view_center", XY | None, None, "add_viewport: model point shown at its centre"),
            ("scale", float, 1.0, "add_viewport: paper units per model unit (0.01 = 1:100)"),
            ("layer", str | None, None, "add_viewport: layer of the viewport"),
        ],
        "acad_replace_text": [
            ("find", str, REQUIRED, "the string to replace (literal)"),
            ("replace", str, "", "the replacement"),
            ("match_case", bool, False, "match upper and lower case exactly"),
            ("layer", str | None, None, "only on layers matching this name (wildcards * ?)"),
            ("space", Literal["model", "paper", "all"], "all", "model space, paper spaces or both"),
            (
                "include",
                list[Literal["text", "mtext", "attributes", "dimensions"]] | None,
                None,
                "which texts (default: all four)",
            ),
            ("limit_listed", int, 500, "changes listed in the answer (all are counted)"),
        ],
        "acad_purge": [
            (
                "kinds",
                list[Literal["layers", "blocks", "linetypes", "text_styles", "dim_styles"]] | None,
                None,
                "what to purge (default: all five)",
            ),
            ("names", list[str] | None, None, "only names matching one of these (wildcards)"),
        ],
    },
    ops={
        "acad_edit_xrefs": Op(
            "acadxref.edit",
            [
                (
                    "operation",
                    Literal["attach", "overlay", "detach", "reload", "unload", "repath"],
                    REQUIRED,
                    "what to do",
                ),
                ("path", str | None, None, "attach/overlay/repath: absolute .dwg path"),
                ("name", str | None, None, "attach/overlay: block name (default: file name)"),
                ("names", list[str] | None, None, "detach/reload/unload/repath: xref names"),
                ("point", XY | None, None, "attach/overlay: insertion point in model space"),
                ("scale", float, 1.0, "attach/overlay: uniform scale"),
            ],
            timeout_s=300,
            document="required",
            changes="agreement",
        ),
        "acad_open_drawing": Op(
            "acaddoc.open",
            [
                ("path", str, REQUIRED, "absolute path of a .dwg or .dxf file the user named"),
                ("read_only", bool, False, "open read-only"),
            ],
            timeout_s=300,
        ),
        "acad_save_drawing": Op(
            "acaddoc.save",
            [
                ("save_as", str | None, None, "absolute .dwg path to save under instead"),
                ("overwrite", bool, False, "replace an existing file at save_as"),
            ],
            timeout_s=300,
            document="required",
            changes="kept",
        ),
        "acad_close_drawing": Op(
            "acaddoc.close",
            [("save", bool, False, "save the drawing to its file before closing")],
            timeout_s=120,
            document="required",
            changes="agreement",
        ),
        "acad_export_pdf": Op(
            "acadplot.export",
            [
                ("folder", str, REQUIRED, "absolute folder the user chose (created when missing)"),
                ("layouts", list[str] | None, None, "layout names (default: every paper layout)"),
                ("format", Literal["pdf", "dwf"], "pdf", "file format"),
                ("name", str | None, None, "file name prefix (default: the drawing's name)"),
                ("overwrite", bool, False, "replace files of that name already in the folder"),
            ],
            timeout_s=900,
            document="optional",
        ),
    },
    deletes=frozenset({"acad_erase_entities", "acad_purge"}),
    excluded={
        "rift:acad_audit": "the AutoCAD .NET API has no drawing audit (only DBObject.Audit with "
        "an AuditInfo it cannot create); the AUDIT command would have to be sent with "
        "SendStringToExecute, which RIFT refuses (ADR-039 §4)",
        "rift:acad_capture_view": "no image of an AutoCAD view without a shared rendering "
        "mechanism; proposed for the integrator (ADR-044)",
    },
    lint_rules=(
        (
            "E070",
            "error",
            re.compile(
                r"\b(SendStringToExecute|SendCommand|ExecuteInApplicationContext"
                r"|ExecuteInCommandContextAsync)\b"
            ),
            "commands sent to AutoCAD run after the run and its guard (ADR-039 §4): use the acad_ "
            "tools",
        ),
        (
            "E071",
            "error",
            re.compile(
                r"\b(AttachXref|OverlayXref|DetachXref|ReloadXrefs|UnloadXrefs|BindXrefs"
                r"|XBindXrefs|ResolveXrefs)\b"
            ),
            "external references change outside the run's transaction: use acad_edit_xrefs",
        ),
        (
            "E072",
            "error",
            re.compile(r"\b(StartOpenCloseTransaction|OpenCloseTransaction|WblockCloneObjects)\b"),
            "this writes outside the run's transaction, which a dry run could not take back "
            "(ADR-044)",
        ),
        (
            "E073",
            "error",
            re.compile(r"\b(DocumentManager|CloseAndSave|CloseAndDiscard|ReadDwgFile|DxfOut)\b"),
            "scripts do not open, save, close or export drawings: use acad_open_drawing, "
            "acad_save_drawing, acad_close_drawing, acad_export_pdf",
        ),
        (
            "E074",
            "error",
            re.compile(r"\b(PlotFactory|PlotEngine)\b"),
            "plotting is not available to scripts: use acad_export_pdf",
        ),
    ),
    guard_rules=frozenset({"E070", "E071", "E072", "E073", "E074"}),
    selftest=(SelftestCheck("acad_reads", _acad_reads),),
    to_check_in_revit=(
        "AutoCAD (copie jetable d'un dessin) : acad_edit_layers create puis keep, un seul U "
        "efface le calque ; la ligne « RIFT kept » apparaît sur la ligne de commande.",
        "AutoCAD : un essai à blanc de chaque écriture (dry_run true) ne laisse aucune entrée "
        "EXECUTEFUNCTION dans la liste d'annulation et acad_describe_drawing reste identique.",
        "AutoCAD : le reçu d'acad_create_entities (3 lignes sur un calque) donne added 3, "
        "by_category LINE 3, by_layer <calque> 3 et des échantillons avec handle.",
        "AutoCAD : run_modify (une fois run_modify multi-hôte) qui ouvre et valide une "
        "transaction imbriquée est gardé ; s'il est condamné « outside_transaction », noter le "
        "cas (les événements d'objet partiraient à la validation imbriquée).",
        "AutoCAD : acad_export_pdf de deux présentations écrit deux PDF, BACKGROUNDPLOT revient "
        "à sa valeur, aucune fenêtre de progression ne reste ouverte.",
        "AutoCAD : acad_edit_xrefs reload et detach sur une copie jetable ; acad_close_drawing "
        "save false sur un second dessin ouvert.",
    ),
)
