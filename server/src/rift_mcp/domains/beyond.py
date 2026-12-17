# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``beyond`` (ADR-043): what sits above single tools. Snapshots of a model state and
their comparison, one tool run over several files, declarative rules checked against the model,
putting a model back to a snapshot, and prompts that chain tools for whole jobs.

The long code lives in ``domains/_beyond_*.py`` (helpers, not fragments), imported inside each
handler
(import rule of ADR-043). The model is always read through typed tools; files are written by the
server in folders the user chose; changes go through the typed write path (``batch``) or the
document operations, with Heimdall's dry run and agreement.
"""

from __future__ import annotations

from typing import Any, Literal

from ..fragment import (
    PAGE,
    REQUIRED,
    Fragment,
    Ids,
    Op,
    Ref,
    SelftestCheck,
    SelftestContext,
    Served,
    operation,
    prompt,
    read,
    served,
)
from ._beyond_recipes import RECIPES

# -- handlers (thin: the code is in the _beyond_* helpers) -------------------------------------


async def _snapshot_model(client: Any, **kwargs: Any) -> dict[str, Any]:
    from ._beyond_served import snapshot_model

    return await snapshot_model(client, **kwargs)


async def _compare_snapshots(client: Any, **kwargs: Any) -> dict[str, Any]:
    from ._beyond_served import compare_snapshots

    return await compare_snapshots(client, **kwargs)


async def _revert_to_snapshot(client: Any, **kwargs: Any) -> dict[str, Any]:
    from ._beyond_served import revert_to_snapshot

    return await revert_to_snapshot(client, **kwargs)


async def _for_each_document(client: Any, **kwargs: Any) -> dict[str, Any]:
    from ._beyond_fleet import for_each_document

    return await for_each_document(client, **kwargs)


async def _check_rules(client: Any, **kwargs: Any) -> dict[str, Any]:
    from ._beyond_rules import check_rules

    return await check_rules(client, **kwargs)


# -- selftest ----------------------------------------------------------------------------------


async def _snapshot_page(ctx: SelftestContext) -> str:
    """One page of one element described for a snapshot, read-only."""
    from ..tools import typed

    out = await typed.call_typed(
        ctx.client, "snapshot_elements", False, {"limit": 1, "parameters": ["Comments"]}
    )
    page = out["result"]
    assert isinstance(page, dict) and "elements" in page and "total" in page, page
    for row in page["elements"]:
        assert row.get("unique_id") and "parameters" in row, row
    return f"{page['total']} element(s) with a category, read one page at a time"


async def _rules_on_views(ctx: SelftestContext) -> str:
    """A rule on views (the names of views on sheets are not empty), read-only."""
    from ._beyond_rules import check_rules

    out = await check_rules(
        ctx.client,
        rules=[
            {
                "id": "named",
                "target": "views",
                "where": {"field": "sheet", "op": "has_value"},
                "require": {"field": "name", "op": "has_value"},
            }
        ],
        limit=1,
    )
    assert out["ok"] and out["rules"][0]["rule"] == "named", out
    return f"{out['rules'][0]['checked']} view(s) on sheets checked"


# -- arguments --------------------------------------------------------------------------------

_SCOPE = [
    ("categories", list[str] | None, None, "only elements of these categories (names or OST_)"),
    ("view", Ref | None, None, "only what this view shows (id or name)"),
    ("level", Ref | None, None, "only elements on this level (id or name)"),
    ("element_ids", Ids | None, None, "only these elements"),
]
_PARAMETERS = (
    "parameters",
    list[str] | None,
    None,
    "parameter names to record (default: every parameter; [] records none)",
)
_DOCUMENT = (
    "expected_document",
    str | None,
    None,
    "refuse unless this document (path or title) is the one read; any open document",
)
_TIMEOUT = ("timeout_s", int, 120, "deadline of each read the tool makes, s")
_BUDGET = ("budget_s", int, 600, "stop reading after this many seconds (1-3600) and say so")


FRAGMENT = Fragment(
    domain="beyond",
    title="beyond single tools: snapshots and comparisons, several documents, rules, revert",
    tools=(
        read(
            "snapshot_elements",
            "history",
            "One page of the elements (or element types) of a scope described for a snapshot: "
            "unique id, category, type, level, location and bounding box in mm, and parameters "
            "(all, or the names asked) with raw and displayed values; paged in id order.",
        ),
        served(
            "snapshot_model",
            "history",
            "Record the state of the model (or of a scope: categories, a view, a level, elements, "
            "the selection) as a JSON file in a folder the user chose: elements and types by "
            "UniqueId with parameters, location and bounding box in mm, views, sheets, schedule "
            "definitions, project parameters, warnings. Bounded (max_elements, budget_s); "
            "reads the model only.",
        ),
        served(
            "compare_snapshots",
            "history",
            "What changed between two snapshots, or between a snapshot and the live model: "
            "elements and types added, removed and changed (fields, parameters, distance moved) "
            "grouped by category, one page at a time, plus views, sheets, schedules, project "
            "parameters and warnings. Reads only (save_to writes the full comparison).",
        ),
        served(
            "revert_to_snapshot",
            "history",
            "Put the model back to a snapshot as far as the API allows: parameter values of "
            "elements and types present in both states, and with delete_added the elements added "
            "since (Heimdall asks). One batch: dry run by default, one undo entry. Removed "
            "elements and moves are reported, not restored.",
            risk="never_auto",
            destructive=True,
        ),
        served(
            "for_each_document",
            "documents",
            "Run one typed tool (or snapshot_model, check_rules) over several files the user "
            "named: each is opened in the background, read or changed, saved only when asked, "
            "and closed again; files already open stay open. Writes are dry-run in each file "
            "first and Heimdall asks once for the whole list; mode upgrade opens and saves files "
            "of an older Revit year.",
            risk="never_auto",
            destructive=True,
        ),
        operation(
            "open_background_document",
            "documents",
            "Open a .rvt, .rte or .rfa in the background for a run over several files (not "
            "shown; a workshared file only detached); returns a handle. A file already open is "
            "reported, never opened twice.",
            "fleet.open",
        ),
        operation(
            "close_background_document",
            "documents",
            "Close a document that open_background_document opened, without saving; refused for "
            "any other document, one shown in Revit, or one with unsaved changes unless "
            "discard_changes.",
            "fleet.close",
            # It closes nothing the user opened (the add-in refuses any other handle): the
            # generated permission list allows it, in every profile.
            client_allow=True,
        ),
        operation(
            "get_activity",
            "history",
            "What the user did in Revit since a cursor: changes (added, modified, deleted counts "
            "by category, element ids, Revit's undo names), undo and redo, documents opened, "
            "closing, saved or synchronised, views activated, selections. RIFT's own work is "
            "never listed. Ids, categories and counts only, kept in memory (bounded); off when "
            "config.json says watch_activity false. Pass back the answer's cursor next time.",
            "activity.read",
            risk="auto",
            read_only=True,
        ),
        served(
            "check_rules",
            "lint",
            "Check declarative rules (JSON data, a closed set of operators, no code) against the "
            "model: every door has a fire rating, rooms are numbered and enclosed, views on "
            "sheets follow a pattern, nothing on a workset... Violations paged with element "
            "ids; a rule set can be saved to or loaded from a file the user chose.",
        ),
    ),
    args={
        "snapshot_elements": [
            (
                "kind",
                Literal["instances", "types"],
                "instances",
                "instances: placed elements; types: element types",
            ),
            *_SCOPE,
            _PARAMETERS,
            ("geometry", bool, True, "record location and bounding box in mm (instances)"),
        ]
        + PAGE,
    },
    ops={
        "open_background_document": Op(
            "fleet.open",
            [
                ("path", str, REQUIRED, "absolute path of a .rvt, .rte or .rfa the user named"),
                (
                    "detach",
                    bool,
                    False,
                    "a workshared file opens detached from its central (worksets kept); it can "
                    "then only be saved under another name",
                ),
            ],
            timeout_s=1800,
        ),
        "close_background_document": Op(
            "fleet.close",
            [
                ("handle", str, REQUIRED, "the handle open_background_document returned"),
                (
                    "discard_changes",
                    bool,
                    False,
                    "close even if changes were kept and not saved (they are dropped)",
                ),
            ],
            timeout_s=600,
        ),
        "get_activity": Op(
            "activity.read",
            [
                ("since", int, 0, "cursor of the previous answer (0: everything still kept)"),
                ("limit", int, 200, "at most this many entries (1-500)"),
            ],
            timeout_s=30,
        ),
    },
    served={
        "snapshot_model": Served(
            _snapshot_model,
            [
                ("folder", str, REQUIRED, "absolute folder the user chose (created when missing)"),
                ("name", str | None, None, "file name without .json (default: title and time)"),
                *_SCOPE,
                ("selection", bool, False, "only the elements selected in Revit"),
                _PARAMETERS,
                (
                    "sections",
                    list[str] | None,
                    None,
                    "elements, types, views, sheets, schedules, project_parameters, warnings "
                    "(default: all)",
                ),
                ("geometry", bool, True, "record location and bounding box in mm"),
                ("max_elements", int, 20000, "elements (and types) read at most, 1-100000"),
                _BUDGET,
                ("overwrite", bool, False, "replace a file of that name"),
                _DOCUMENT,
                _TIMEOUT,
            ],
        ),
        "compare_snapshots": Served(
            _compare_snapshots,
            [
                ("before", str, REQUIRED, "absolute path of a snapshot file (the earlier state)"),
                (
                    "after",
                    str | None,
                    None,
                    "absolute path of a later snapshot (default: the live model, read with the "
                    "scope of before)",
                ),
                ("categories", list[str] | None, None, "only changes of these categories"),
                (
                    "kinds",
                    list[str] | None,
                    None,
                    "only these kinds of change: added, removed, changed",
                ),
                ("tolerance_mm", float, 0.5, "moves and size changes below this are ignored"),
                (
                    "ignore_parameters",
                    list[str] | None,
                    None,
                    "parameter names left out of the comparison",
                ),
                ("limit", int, 100, "changes returned in this page (1-5000)"),
                ("offset", int, 0, "changes to skip before the first one returned"),
                (
                    "save_to",
                    str | None,
                    None,
                    "absolute folder: also write the whole comparison there as JSON",
                ),
                ("overwrite", bool, False, "replace a comparison file of that name"),
                ("max_elements", int | None, None, "live model: elements read at most"),
                _BUDGET,
                _DOCUMENT,
                _TIMEOUT,
            ],
        ),
        "revert_to_snapshot": Served(
            _revert_to_snapshot,
            [
                ("snapshot", str, REQUIRED, "absolute path of the snapshot to go back to"),
                ("expected_document", str, REQUIRED, "path or title of the document to change"),
                (
                    "dry_run",
                    bool,
                    True,
                    "roll back and return the receipt (default); Heimdall keeps only after the "
                    "same dry run",
                ),
                ("restore_parameters", bool, True, "set changed parameter values back"),
                (
                    "delete_added",
                    bool,
                    False,
                    "also delete the elements added since the snapshot (Heimdall asks)",
                ),
                ("categories", list[str] | None, None, "only elements of these categories"),
                _BUDGET,
                ("timeout_s", int, 300, "deadline of each read and of the batch, s"),
            ],
        ),
        "for_each_document": Served(
            _for_each_document,
            [
                (
                    "files",
                    list[str],
                    REQUIRED,
                    "absolute paths of the .rvt, .rte or .rfa files the user named",
                ),
                (
                    "tool",
                    str | None,
                    None,
                    "the typed tool to run in each file (or snapshot_model, check_rules); none "
                    "for mode upgrade",
                ),
                (
                    "arguments",
                    dict[str, Any] | None,
                    None,
                    "the tool's arguments, the same for every file (no expected_document, "
                    "dry_run, timeout_s)",
                ),
                (
                    "mode",
                    Literal["run", "upgrade"],
                    "run",
                    "run: the tool in each file; upgrade: open and save each file in this Revit "
                    "year",
                ),
                (
                    "save",
                    bool,
                    False,
                    "a write tool: keep the change and save each file (false: dry runs only)",
                ),
                (
                    "save_to",
                    str | None,
                    None,
                    "absolute folder: save each file there under its own name instead of over "
                    "itself (required by upgrade unless overwrite)",
                ),
                (
                    "overwrite",
                    bool,
                    False,
                    "replace existing files in save_to, or (upgrade) the sources themselves",
                ),
                (
                    "detach_workshared",
                    bool,
                    False,
                    "open workshared files detached from their central (saved only to save_to)",
                ),
                (
                    "on_error",
                    Literal["stop", "continue"],
                    "stop",
                    "stop at the first file that fails, or continue with the next",
                ),
                ("max_documents", int, 20, "refuse a longer list (1-50)"),
                (
                    "results_folder",
                    str | None,
                    None,
                    "absolute folder: write each file's result there as JSON",
                ),
                ("timeout_s", int, 600, "deadline of each step in each file, s"),
            ],
        ),
        "check_rules": Served(
            _check_rules,
            [
                (
                    "rules",
                    dict[str, Any] | list[dict[str, Any]] | None,
                    None,
                    "the rule set: {name, rules: [{id, title, target: elements|types|views|"
                    "sheets, categories, where, require, severity}]}; conditions {field or "
                    "parameter, op, value} combined with all, any, not; ops equals, not_equals, "
                    "contains, not_contains, begins_with, ends_with, matches, not_matches, "
                    "greater, greater_or_equal, less, less_or_equal, has_value, has_no_value, "
                    "in, not_in",
                ),
                ("rules_file", str | None, None, "or: absolute path of a rule set .json"),
                (
                    "save_rules_to",
                    str | None,
                    None,
                    "absolute .json path: also save the checked rule set there",
                ),
                ("overwrite", bool, False, "replace the file at save_rules_to"),
                ("limit", int, 200, "violations returned in this page (1-5000)"),
                ("offset", int, 0, "violations to skip before the first one returned"),
                ("max_elements", int, 50000, "elements read per rule at most"),
                _BUDGET,
                _DOCUMENT,
                _TIMEOUT,
            ],
        ),
    },
    prompts=(
        prompt(
            "model_diff",
            "What changed in the model since a moment, a file or a change: snapshots, then "
            "compare_snapshots, summarised by category.",
            """Find out what changed in the Revit model: {scope}

Reads only; nothing is changed.
1. Find the earlier state. "Since this file": ask the user for the snapshot file, or take one of
   that file with for_each_document (tool snapshot_model, the file in files) or open it in the
   background. "Since yesterday / this morning": a snapshot taken then (ask where the user keeps
   them). "After my change": take snapshot_model now, before the change, in a folder the user
   chose, with the scope of the change (categories, view, level or selection).
2. compare_snapshots with before = that file and no after (the live model, read with the same
   scope), or after = a later snapshot. For a large model take snapshot_model of the current state
   and compare the two files instead of reading the live model again for each page.
3. Read summary first (counts by category: added, removed, changed, moved), then the document
   section (views, sheets, schedules, project parameters, warnings), then the changes page by page
   (next_offset). Mention warnings: a snapshot that stopped on its budget or max_elements does not
   see everything.
4. Answer in the user's words: what was added, removed, moved (distance in mm), which parameters
   changed (before -> after), grouped by category; give element ids so that the user can select
   them (show_element).
5. If the user wants a change undone, offer revert_to_snapshot (dry run first; it restores
   parameter values and can delete added elements, never recreates removed ones).""",
        ),
        prompt(
            "rules_check",
            "Check the model against rules the user states: write them as a rule set, run "
            "check_rules, report violations, save the rule set for next time.",
            """Check the Revit model against these rules: {scope}

Reads only (the rule set may be saved to a file the user chose).
1. Write each rule as data for check_rules, never as a script: target elements (with their
   categories), types, views or sheets; an optional where (which ones the rule applies to) and a
   require (what each must meet). Conditions name a field or a parameter, an op among equals,
   not_equals, contains, not_contains, begins_with, ends_with, matches, not_matches, greater,
   greater_or_equal, less, less_or_equal, has_value, has_no_value, in, not_in, and a value;
   combine them with all, any, not. Lengths in mm.
   Examples: every door has a fire rating = Doors, require parameter "Fire Rating" has_value;
   rooms numbered and enclosed = Rooms, require all of Number has_value and Area greater 0;
   views on sheets follow a pattern = views, where sheet has_value, require name matches
   "^A-\\d{{3}}"; nothing on workset X = the categories concerned, require parameter Workset
   not_equals X.
2. Show the user the rule set in plain words and ask whether it says what they mean.
3. check_rules with the rules (or rules_file); if the user wants to keep them, save_rules_to an
   absolute .json path they choose.
4. Report rule by rule: checked, violations, severity; then the violations page by page with ids
   and the values found. A rule listed in incomplete_rules did not read every element
   (max_elements or budget_s): say so.
5. Offer fixes only as a separate step, through typed write tools with their dry run.""",
        ),
        prompt(
            "model_from_brief",
            "Model from a written brief step by step: levels, grids, walls, floors, rooms, views, "
            "sheets, with a check of each step before the next.",
            """Model this brief in Revit: {scope}

Before anything: get_context (it shows the working mode; if none, ask the user Heimdall or Loki
and choose_mode), confirm the document.
Take snapshot_model of the empty state in a folder the user chose (to compare and revert later).
Each step: dry run, read the receipt, keep (Heimdall), record_change the reason, then check:
list_levels, get_view_elements or find_elements; if capture_view is available, look at a plan
or a 3D view and compare it with the brief before going on.
1. Levels: create_level (names and elevations in mm from the brief).
2. Grids: create_grid (lines in mm), checked against the brief's spacing.
3. Walls: create_wall by level (type, height, location line); walls joined at corners.
4. Floors (create_floor) and ceilings or roofs where the brief asks (create_ceiling,
   create_roof).
5. Doors and windows: place_family_instance in their host walls.
6. Rooms: create_room in each enclosed space, named and numbered; list_rooms shows each one with
   an area (an area of 0 means not enclosed: fix the boundary first).
7. Views: create_view (plans per level, sections, a 3D view), apply_view_template if the
   project has templates.
8. Sheets: create_sheet with the title block, place_view_on_sheet, arrange_viewports.
At the end compare_snapshots against the first snapshot to list what was built, and
get_warnings_summary to report warnings left.""",
        ),
        prompt(
            "issue_package",
            "Prepare an issue: pre-issue checks, revision, sheet set, then PDF and DWG export, "
            "with what changed since the last issue.",
            """Prepare this issue: {scope}

1. Checks (reads): get_warnings_summary; find_untagged_elements and find_empty_tags on the views
   placed on the sheets; get_titleblock_parameters of each sheet; check_rules with the office's
   rule set if the user has one (rules_file). If the last issue left a snapshot,
   compare_snapshots against it to list what changed since.
2. Report what blocks the issue and fix only what the user agrees to, through typed writes (dry
   run first).
3. Revision: create_revision (date, description, issued to/by), then set_sheet_revisions on the
   sheets of the issue.
4. Sheet set: create_sheet_set with those sheets (or reuse the one the user names).
5. Export: export_pdf (combine or not, as the user wants) and export_dwg with the setup the user
   names, to a folder the user chose; never overwrite without overwrite true.
6. Take snapshot_model of the issued state next to the exports, so that the next issue can say
   what changed. record_change the reason of each kept change.""",
        ),
        prompt(
            "template_migration",
            "Move standards from one document to another (view templates, filters, parameters, "
            "types) with a comparison before and after.",
            """Migrate standards between these documents: {scope}

1. Name the source and the target with the user (both open, or the source opened in the
   background with open_background_document). Never change the source.
2. Before: snapshot_model of the target (sections types, views, schedules, project_parameters)
   in a folder the user chose; audit_template on both documents (pass expected_document) and
   compare the lists (view templates, filters, project parameters, line and fill patterns).
3. Agree with the user on what moves (a table: element, source, target, action).
4. Move it: if a transfer-of-standards tool is available (domain settings), use it with a dry run
   first; otherwise rebuild what is missing in the target with typed writes
   (duplicate_view_template, create_view_filter, set_filter_overrides,
   create_project_parameter, bind_shared_parameter, duplicate_family_type,
   set_type_parameters), each dry-run, kept, recorded (record_change).
5. After: compare_snapshots with the snapshot of step 2 and no after: report what was added
   and changed in the target, and anything that did not come across.
6. Several targets: the same tool over the list with for_each_document (dry runs first; save
   only when the user asks).""",
        ),
        *RECIPES,
    ),
    selftest=(
        SelftestCheck("snapshot_elements_page", _snapshot_page),
        SelftestCheck("rules_on_views", _rules_on_views),
    ),
    to_check_in_revit=(
        "snapshot_elements on a project of a few hundred elements: total equals the elements "
        "with a category; a wall has unique_id, type, level, curve_mm (ends in mm as in Revit), "
        "bbox_mm, and its Comments and Unconnected Height parameters with u: mm; a page of 200 "
        "elements with every parameter stays inline (no result_ref) and takes under 10 s.",
        "snapshot_model then move one wall 1000 mm and change a door's Mark: compare_snapshots "
        "(no after) reports exactly that wall moved_mm 1000.0 and that door's Mark before -> "
        "after, nothing else under Walls and Doors.",
        "revert_to_snapshot on that state: the dry run lists one value to set (the Mark) and the "
        "wall's move under not_revertable; kept, it is one undo entry and the Mark is back.",
        "open_background_document on a closed .rvt of an older Revit year: upgraded true, "
        "saved_in_version is the old year, no window opens, no dialog stays open; "
        "close_background_document closes it; a document shown in Revit is refused.",
        "for_each_document with tool get_warnings_summary on two closed files: each opened and "
        "closed (closed true), Revit's open documents afterwards are the same as before.",
        "for_each_document upgrade of two files of an older year to a save_to folder: two new "
        "files in the current year (BasicFileInfo), sources untouched; saving an upgraded file "
        "in place (overwrite, no save_to) succeeds with Document.Save().",
        "for_each_document set_element_parameters with save in Heimdall: dry runs of every file "
        "first, one question (form or CONFIRM_IN_CHAT) listing the files, then each file kept and "
        "saved, none asked again.",
        "check_rules with a Workset rule on a workshared copy: the Workset parameter is compared "
        "by its displayed workset name; a rule on Rooms Area greater 0 flags an unenclosed room.",
    ),
)
