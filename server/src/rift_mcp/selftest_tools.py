# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""``rift-mcp selftest --tools``: every typed tool played once against a SANDBOX copy (M8).

Every typed read is called once; every typed write is called as a **dry run** (its transaction
group rolled back, nothing kept), with the minimal valid arguments of :data:`SELFTEST_ARGS`
(fragments add theirs in ``Fragment.selftest_args``). The report says per tool: ``ok``,
``refused`` (an error the table expects, e.g. a file that does not exist), ``failed`` (with the
error) or ``skipped`` (why: the model has no wall, the tool changes the user's view, no arguments
declared yet).

It cannot keep a change: it refuses to start unless the active document is a SANDBOX copy, every
write goes through :func:`dry_run_call`, which sends ``dry_run: true`` and ``policy: auto`` last
(over anything the table says) and fails the tool if the receipt says it was committed.

Arguments may name things of the model with ``$<name>`` (an element id found by one read-only
query before the tools run: ``$wall``, ``$level``, ``$plan``…, see :data:`PROBE`) and carry
``{stamp}`` (the run's time, so that names are new). Three keys are not arguments: ``_expect``,
the error codes that count as "refused as expected", ``_skip``, why the tool is not played, and
``_needs``, the ``$<name>`` references the model must have for the tool to be played (a tool
without arguments that reads something the model may lack, e.g. its keynote table).
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any

from .errors import RiftError
from .mode import HEIMDALL, ModeState
from .selftest import Check, Report
from .tools.run_query import Caller

#: Where test geometry goes, in mm: far from the model's own elements.
X, Y = 400_000.0, 400_000.0
SQUARE = [[X, Y], [X + 3000, Y], [X + 3000, Y + 3000], [X, Y + 3000]]
NAME = "RIFT selftest {stamp}"

#: Changes the user's own view or selection (not the model): never played.
_UI = "changes the user's active view or selection, not the model; not played by the selftest"

#: Minimal valid arguments per typed tool. Reads without required arguments need no entry.
SELFTEST_ARGS: dict[str, dict[str, Any]] = {
    # ── reads ────────────────────────────────────────────────────────────────────────────
    "get_view_template": {"template": "$template"},
    "list_category_parameters": {"category": "Walls"},
    "get_schedule_data": {"schedule": "$schedule"},
    "get_schedule_definition": {"schedule": "$schedule"},
    "get_schedulable_fields": {"schedule": "$schedule"},
    "get_titleblock_parameters": {"sheet": "$sheet"},
    "get_material_properties": {"material": "$material"},
    "get_family_instances": {"family": "$family"},
    "get_element": {"element_ids": ["$wall"]},
    "get_element_parameters": {"element_ids": ["$wall"]},
    "find_elements": {"category": "Walls"},
    "find_untagged_elements": {"category": "Walls"},
    "survey": {"element_ids": ["$wall"]},
    "get_room_boundaries": {"rooms": ["$room"]},
    "list_areas": {"include_boundaries": True},
    "find_undimensioned_elements": {"category": "Walls"},
    "cast_ray": {"origin_mm": [0.0, 0.0, 1000.0], "direction": [1.0, 0.0, 0.0]},
    "find_clashes": {"category_a": "Walls", "category_b": "Floors", "view": "$plan"},
    "find_elements_in_volume": {
        "min_mm": [-100000.0, -100000.0, -10000.0],
        "max_mm": [100000.0, 100000.0, 50000.0],
    },
    "get_rebar_details": {"rebar_ids": ["$rebar"]},
    "list_family_types": {"category": "Doors"},
    "find_overlapping_elements": {"category": "Walls"},
    "get_element_geometry": {"element_ids": ["$wall"]},
    "measure_distance": {"from_ref": [0.0, 0.0, 0.0], "to_ref": [1000.0, 0.0, 0.0]},
    "get_sheet_layout": {"sheet": "$sheet"},
    "get_element_relationships": {"element_ids": ["$wall"]},
    "get_mep_connectors": {"element_ids": ["$duct"]},
    "get_panel_schedule": {"panel": "$panel"},
    # ── writes, played as dry runs ───────────────────────────────────────────────────────
    "apply_view_template": {"template": "$template", "views": ["$plan"]},
    "duplicate_view_template": {"template": "$template", "new_name": NAME},
    "delete_view_template": {"template": "$template"},
    "create_view_template_from_view": {"view": "$plan", "new_name": NAME},
    "set_category_visibility": {"view": "$plan", "categories": ["Furniture"], "visible": False},
    "create_view_filter": {"name": NAME, "categories": ["Walls"]},
    "apply_filter_to_view": {"filter": "$filter", "view": "$plan"},
    "remove_filter_from_view": {"filter": "$filter", "view": "$plan"},
    "set_filter_overrides": {"filter": "$filter", "view": "$plan", "halftone": True},
    "override_element_graphics": {"view": "$plan", "element_ids": ["$wall"], "halftone": True},
    "clear_element_overrides": {"view": "$plan", "element_ids": ["$wall"]},
    "create_shared_parameter": {"name": NAME},
    "create_project_parameter": {"name": NAME, "categories": ["Walls"]},
    "bind_shared_parameter": {
        "name": NAME,
        "categories": ["Walls"],
        # A name made for this run is in no shared parameter file: the tool says so.
        "_expect": ("SCRIPT_ERROR", "BAD_REQUEST"),
    },
    "remove_parameter_binding": {"parameter": "$project_parameter"},
    "create_schedule": {"category": "Walls", "name": NAME},
    "add_schedule_field": {"schedule": "$schedule", "fields": ["$schedulable_field"]},
    "set_schedule_sort_filter": {"schedule": "$schedule", "itemized": True},
    "format_schedule_field": {
        "schedule": "$schedule",
        "fields": [{"field": "$schedule_field", "hidden": False}],
    },
    "create_sheet": {"number": "RIFT-{stamp}", "name": "selftest"},
    "place_view_on_sheet": {"view": "$schedule", "sheet": "$sheet"},
    "renumber_sheets": {"mapping": [{"from": "$sheet_number", "to": "RIFT-{stamp}"}]},
    "create_material": {"name": NAME},
    "assign_material_to_element": {"element_ids": ["$wall"], "material": "$material"},
    "duplicate_family_type": {"type": "$wall_type", "new_name": NAME},
    "rename_family_type": {"type": "$wall_type", "new_name": NAME},
    "create_family": {"template": "Metric Generic Model", "name": NAME},
    "edit_family": {"family": "$family"},
    "set_type_layers": {
        "type": "$wall_type",
        "layers": [{"function": "structure", "material": "$material", "thickness_mm": 200}],
    },
    "load_family": {
        "path": "C:\\RIFT-selftest\\no-such-family.rfa",
        "_expect": ("BAD_REQUEST", "SCRIPT_ERROR"),
    },
    "replace_family_type": {"from_type": "$wall_type", "to_type": "$wall_type2"},
    "unload_family": {"family": "$family"},
    "set_element_parameters": {
        "items": [{"id": "$wall", "parameter": "ALL_MODEL_INSTANCE_COMMENTS", "value": NAME}]
    },
    "set_type_parameters": {
        "items": [{"type_id": "$wall_type", "parameter": "ALL_MODEL_TYPE_COMMENTS", "value": NAME}]
    },
    "delete_elements": {"element_ids": ["$wall"]},
    "batch": {"items": [{"tool": "create_material", "inputs": {"name": NAME + " batch"}}]},
    "show_element": {"_skip": _UI},
    "select_elements": {"_skip": _UI},
    "activate_view": {"_skip": _UI},
    "change_element_type": {"element_ids": ["$wall"], "to_type": "$wall_type2"},
    "create_ceiling": {"boundary_mm": SQUARE, "level": "$level"},
    "create_floor": {"boundary_mm": SQUARE, "level": "$level"},
    "create_grid": {"from_mm": [X, Y - 2000, 0.0], "to_mm": [X + 5000, Y - 2000, 0.0]},
    "create_group": {"element_ids": ["$wall", "$wall2"]},
    "create_level": {"elevation_mm": 98765.0},
    "create_roof": {"boundary_mm": SQUARE, "level": "$level"},
    "create_wall": {"from_mm": [X, Y, 0.0], "to_mm": [X + 5000, Y, 0.0], "level": "$level"},
    "hide_elements": {
        "element_ids": ["$wall"],
        "action": "hide",
        "view": "$plan",
        # A temporary hide is a view mode, outside any transaction: hide for good, rolled back.
        "temporary": False,
    },
    "join_elements": {"element_ids": ["$wall", "$wall2"]},
    "place_family_instance": {"type": "$family_type", "at_mm": [X, Y, 0.0], "level": "$level"},
    "set_element_phase": {"element_ids": ["$wall"], "phase_demolished": "none"},
    "set_element_workset": {"element_ids": ["$wall"], "workset": "$workset"},
    "transform_elements": {"element_ids": ["$wall"], "operation": "move", "by_mm": [100.0, 0, 0]},
    "create_area": {"view": "$area_plan", "at_mm": [X, Y]},
    "create_room": {"level": "$level", "at_mm": [X, Y]},
    "create_room_separator": {"points_mm": [[X, Y], [X + 1000, Y]], "view": "$plan"},
    "create_detail_lines": {"view": "$plan", "points_mm": [[X, Y], [X + 1000, Y]]},
    "create_dimension": {"view": "$plan", "element_ids": ["$wall", "$wall2"]},
    "create_filled_region": {"view": "$plan", "boundary_mm": [SQUARE]},
    "create_text_note": {"view": "$plan", "at_mm": [X, Y], "text": NAME},
    "set_element_keynote": {"element_ids": ["$wall"], "key": "none"},
    # Recette T6: a project without a (loaded) keynote table is skipped, not failed.
    "list_keynotes": {"_needs": ["$keynote_table"]},
    "tag_elements": {"view": "$plan", "element_ids": ["$wall"]},
    "create_revision": {"description": NAME},
    "save_selection_set": {"name": NAME, "element_ids": ["$wall"]},
    "set_project_base_point": {"point": "base", "elevation_mm": 0.0},
    "set_project_info": {"fields": {"status": NAME}},
    "set_sheet_revisions": {"sheets": ["$sheet"], "add": ["$revision"]},
    "arrange_viewports": {
        "sheet": "$viewport_sheet",
        "positions": [{"viewport": "$viewport", "x_mm": 200.0, "y_mm": 150.0}],
    },
    "create_callout": {"parent_view": "$plan", "min_mm": [X, Y], "max_mm": [X + 3000, Y + 3000]},
    "create_sheet_set": {"name": NAME, "views": ["$sheet"]},
    "create_view": {"view_type": "floor_plan", "level": "$level", "name": NAME},
    "duplicate_sheet": {"sheet": "$sheet", "number": "RIFT-D{stamp}"},
    "set_view_properties": {"views": ["$plan"], "detail_level": "medium"},
    "set_material_assets": {"material": "$material", "thermal": {"conductivity_w_mk": 1.0}},
    "set_material_properties": {"material": "$material", "transparency": 10},
    "import_cad": {
        "path": "C:\\RIFT-selftest\\no-such-drawing.dwg",
        # Checked by the server before anything is sent: the file does not exist.
        "_expect": ("BAD_REQUEST",),
    },
    "acquire_shared_coordinates": {"link": "$link"},
    "create_beam": {
        "type": "$framing_type",
        "from_mm": [X, Y, 3000.0],
        "to_mm": [X + 5000, Y, 3000.0],
        "level": "$level",
    },
    "create_column": {"type": "$column_type", "at_mm": [X, Y], "level": "$level"},
    "create_foundation": {"kind": "isolated", "at_mm": [X, Y], "level": "$level"},
    "create_rebar": {"host": "$floor"},
    "set_structural_load": {"load": "$load", "force_kn": [0.0, 0.0, -1.0]},
    "connect_mep_elements": {
        "from_connector": {"element_id": "$duct"},
        "to_connector": {"element_id": "$duct2"},
    },
    "create_mep_fitting": {
        "kind": "elbow",
        "connectors": [{"element_id": "$duct"}, {"element_id": "$duct2"}],
    },
    "create_mep_segment": {
        "kind": "duct",
        "from_mm": [X, Y, 3000.0],
        "to_mm": [X + 3000, Y, 3000.0],
        "level": "$level",
    },
    "set_mep_system": {"element_ids": ["$duct"]},
}

#: The read-only query that finds what ``$<name>`` stands for (one id or name each, or None).
PROBE = """
from Autodesk.Revit.DB import *
from Autodesk.Revit.DB.Structure import PointLoad, LineLoad, AreaLoad, Rebar

def iid(e):
    return None if e is None else int(e.Id.Value)

def nth(items, n=0, test=None):
    k = 0
    for x in items:
        if test is None or test(x):
            if k == n:
                return x
            k += 1
    return None

def of_class(cls):
    return FilteredElementCollector(doc).OfClass(cls)

def instances(bic):
    return FilteredElementCollector(doc).OfCategory(bic).WhereElementIsNotElementType()

def types(bic):
    return FilteredElementCollector(doc).OfCategory(bic).WhereElementIsElementType()

def usable_schedule(s):
    if s.IsTemplate or s.IsTitleblockRevisionSchedule:
        return False
    return not s.IsInternalKeynoteSchedule

def plan_of(kind):
    return nth(of_class(ViewPlan), 0, lambda v: not v.IsTemplate and v.ViewType == kind)

def other_basic(t):
    return t.Kind == WallKind.Basic and wall_type is not None and t.Id != wall_type.Id

def curve_detail(s):
    return s.Family.FamilyPlacementType == FamilyPlacementType.CurveBasedDetail

plan = plan_of(ViewType.FloorPlan)
area_plan = plan_of(ViewType.AreaPlan)
schedule = nth(of_class(ViewSchedule), 0, usable_schedule)
sheet = nth(of_class(ViewSheet))
viewport = nth(of_class(Viewport))
wall = nth(of_class(Wall))
wall_type = nth(of_class(WallType), 0, lambda t: t.Kind == WallKind.Basic)
it = doc.ParameterBindings.ForwardIterator()
project_parameter = it.Key.Name if it.MoveNext() else None
workset = None
if doc.IsWorkshared:
    workset = nth(FilteredWorksetCollector(doc).OfKind(WorksetKind.UserWorkset))
load = nth(of_class(PointLoad)) or nth(of_class(LineLoad)) or nth(of_class(AreaLoad))
level = nth(of_class(Level))
above = sorted(
    [l for l in of_class(Level) if level is not None and l.Elevation > level.Elevation],
    key=lambda l: l.Elevation,
)
def loadable(t):
    return isinstance(t, FamilySymbol)

def keynote_table():
    table = KeynoteTable.GetKeynoteTable(doc)
    if table is None:
        return None
    try:
        list(table.GetKeyBasedTreeEntries())
    except Exception:
        return None
    return iid(table)

placeable = nth(types(BuiltInCategory.OST_GenericModel), 0, loadable)
if placeable is None:
    placeable = nth(types(BuiltInCategory.OST_Furniture), 0, loadable)
result = {
    "level": iid(level),
    "level2": iid(above[0]) if above else None,
    "plan": iid(plan),
    "area_plan": iid(area_plan),
    "template": iid(nth(of_class(View), 0, lambda v: v.IsTemplate)),
    "sheet": iid(sheet),
    "sheet_number": sheet.SheetNumber if sheet is not None else None,
    "schedule": iid(schedule),
    "wall": iid(wall),
    "wall2": iid(nth(of_class(Wall), 1)),
    "wall_type": iid(wall_type),
    "wall_type2": iid(nth(of_class(WallType), 0, other_basic)),
    "material": iid(nth(of_class(Material))),
    "family": iid(nth(of_class(Family), 0, lambda f: f.IsEditable)),
    "family_type": iid(placeable),
    "framing_type": iid(nth(types(BuiltInCategory.OST_StructuralFraming))),
    "column_type": iid(nth(types(BuiltInCategory.OST_StructuralColumns))),
    "floor": iid(nth(of_class(Floor))),
    "roof": iid(nth(instances(BuiltInCategory.OST_Roofs))),
    "curtain_wall": iid(nth(of_class(Wall), 0, lambda w: w.CurtainGrid is not None)),
    "toposolid": iid(nth(instances(BuiltInCategory.OST_Toposolid))),
    "room": iid(nth(instances(BuiltInCategory.OST_Rooms))),
    "filter": iid(nth(of_class(ParameterFilterElement))),
    "link": iid(nth(of_class(RevitLinkInstance))),
    "revision": iid(nth(of_class(Revision))),
    "project_parameter": project_parameter,
    "workset": workset.Name if workset is not None else None,
    "duct": iid(nth(instances(BuiltInCategory.OST_DuctCurves))),
    "duct2": iid(nth(instances(BuiltInCategory.OST_DuctCurves), 1)),
    "panel": iid(nth(instances(BuiltInCategory.OST_ElectricalEquipment))),
    "load": iid(load),
    "grid": iid(nth(of_class(Grid))),
    "text_note": iid(nth(of_class(TextNote))),
    "text_type": iid(nth(of_class(TextNoteType))),
    "dimension": iid(nth(of_class(Dimension))),
    "tag": iid(nth(of_class(IndependentTag))),
    "view3d": iid(nth(of_class(View3D), 0, lambda v: not v.IsTemplate)),
    "titleblock_type": iid(nth(types(BuiltInCategory.OST_TitleBlocks))),
    "line_detail_type": iid(nth(of_class(FamilySymbol), 0, curve_detail)),
    "pipe": iid(nth(instances(BuiltInCategory.OST_PipeCurves))),
    "duct_type": iid(nth(types(BuiltInCategory.OST_DuctCurves))),
    "duct_placeholder": iid(nth(instances(BuiltInCategory.OST_PlaceHolderDucts))),
    "duct_system": iid(nth(instances(BuiltInCategory.OST_DuctSystem))),
    "duct_system_type": iid(nth(types(BuiltInCategory.OST_DuctSystem))),
    "air_terminal": iid(nth(instances(BuiltInCategory.OST_DuctTerminal))),
    "electrical_fixture": iid(nth(instances(BuiltInCategory.OST_ElectricalFixtures))),
    "circuit": iid(nth(instances(BuiltInCategory.OST_ElectricalCircuit))),
    "beam": iid(nth(instances(BuiltInCategory.OST_StructuralFraming))),
    "truss_type": iid(nth(types(BuiltInCategory.OST_Truss))),
    "rebar": iid(nth(of_class(Rebar))),
    "viewport": iid(viewport),
    "viewport_sheet": int(viewport.SheetId.Value) if viewport is not None else None,
    "analytical_member": iid(nth(instances(BuiltInCategory.OST_AnalyticalMember))),
    "keynote_table": keynote_table(),
}
"""

#: Keys of a table entry that are not arguments.
CONTROL_KEYS = frozenset({"_expect", "_skip", "_needs"})
#: What a write may never carry from the table: :func:`dry_run_call` sets them.
WRITE_CONTROLS = ("dry_run", "policy", "allow_reference", "expected_document")


class Missing(Exception):  # noqa: N818 - a reason to skip, not an error
    """A ``$<name>`` the model does not have."""


def table() -> dict[str, dict[str, Any]]:
    """:data:`SELFTEST_ARGS` and the fragments' ``selftest_args`` (a fragment may not override)."""
    from .fragment import load_fragments

    merged = dict(SELFTEST_ARGS)
    for fragment in load_fragments():
        for name, probe in fragment.selftest_args.items():
            merged.setdefault(name, dict(probe))
    return merged


def resolve(value: Any, refs: Mapping[str, Any], stamp: str) -> Any:
    """``$<name>`` replaced by what the probe found, ``{stamp}`` by the run's stamp."""
    if isinstance(value, str):
        if value.startswith("$"):
            found = refs.get(value[1:])
            if found is None:
                raise Missing(value[1:])
            return found
        return value.replace("{stamp}", stamp)
    if isinstance(value, Mapping):
        return {k: resolve(v, refs, stamp) for k, v in value.items() if k not in WRITE_CONTROLS}
    if isinstance(value, list | tuple):
        return [resolve(v, refs, stamp) for v in value]
    return value


async def dry_run_call(
    client: Caller, name: str, args: dict[str, Any], document: str
) -> dict[str, Any]:
    """The only way this module calls a write: ``dry_run`` true and ``policy`` auto, last, over
    anything in ``args``; a receipt that says committed fails the tool (it cannot happen)."""
    from .tools import typed

    inputs = {k: v for k, v in args.items() if k not in WRITE_CONTROLS}
    inputs.update({"expected_document": document, "dry_run": True, "policy": "auto"})
    out = await typed.call_typed(client, name, True, inputs)
    if out.get("outcome") == "committed" or out.get("dry_run") is False:
        raise AssertionError(f"KEPT: {name} answered {out.get('outcome')!r} to a dry run")
    return out


def _summary(result: Any) -> str:
    if isinstance(result, dict):
        if "total" in result:
            return f"{result['total']} item(s)"
        return f"{len(result)} key(s)"
    if isinstance(result, list):
        return f"{len(result)} item(s)"
    return type(result).__name__


def _receipt(out: dict[str, Any]) -> str:
    changes = out.get("changes") or {}
    counted = ", ".join(f"{k} {v}" for k, v in sorted(changes.items()) if isinstance(v, int) and v)
    head = f"{out.get('outcome')} ({out.get('reason')})"
    return head + (f", receipt {counted}" if counted else "")


async def selftest_tools(
    client: Caller, *, only: Iterable[str] | None = None, stamp: str | None = None
) -> Report:
    """Plays every typed tool (or those of ``only``) on the SANDBOX copy open in Revit."""
    from .registry import TOOLS
    from .tools import typed
    from .tools.typed_args import REQUIRED

    report = Report()
    try:
        context = (await client.call("context", {}, timeout_s=60, tool="selftest")).get("result")
    except RiftError as exc:
        report.checks.append(Check("get_context", "failed", f"{exc.code}: {exc.message}"))
        return report
    doc = (context or {}).get("document") or {}
    report.document = {"title": doc.get("title"), "class": doc.get("class")}
    title = str(doc.get("title") or "")
    if doc.get("class") != "sandbox":
        report.checks.append(
            Check(
                "tools",
                "failed",
                "needs a SANDBOX copy active in Revit: the tools are played on it (dry runs), "
                f"never on '{title or 'no document'}'",
            )
        )
        return report
    held = ((context or {}).get("mode") or {}).get("mode")
    if hasattr(client, "modes"):
        # The add-in holds the mode (ADR-037): follow it; Heimdall when none is chosen yet.
        client.modes = ModeState(mode=held or HEIMDALL, chosen_by="selftest")
    stamp = stamp or time.strftime("%H%M%S")
    refs: dict[str, Any] = {}
    try:
        probe = await client.call(
            "run",
            {"script": PROBE, "mode": "query", "language": "python", "title": "selftest probe"},
            timeout_s=120,
            wait_s=2,
            tool="selftest",
        )
        found = (probe.get("result") or {}).get("result")
        refs = dict(found) if isinstance(found, dict) else {}
        report.checks.append(
            Check("probe", "ok", f"{sum(v is not None for v in refs.values())} reference(s)")
        )
    except RiftError as exc:
        report.checks.append(Check("probe", "failed", f"{exc.code}: {exc.message}"))
    await _schedule_fields(client, refs)

    entries = table()
    wanted = set(only) if only is not None else None
    for spec in sorted(TOOLS, key=lambda t: t.name):
        if spec.status != "implemented" or spec.name not in typed.ARGS:
            continue
        if wanted is not None and spec.name not in wanted:
            continue
        await _play(report, client, spec, entries.get(spec.name), refs, stamp, title, REQUIRED)
    return report


async def _schedule_fields(client: Caller, refs: dict[str, Any]) -> None:
    """``$schedule_field`` and ``$schedulable_field``, read with the schedule tools.

    A script of the probe cannot read them in Heimdall: ``ScheduleDefinition.GetField`` bears the
    name of a reflection member, which the script policy refuses (ADR-036).
    """
    from .tools import typed

    if refs.get("schedule") is None:
        return
    for key, tool in (
        ("schedule_field", "get_schedule_definition"),
        ("schedulable_field", "get_schedulable_fields"),
    ):
        if refs.get(key) is not None:
            continue
        try:
            out = await typed.call_typed(client, tool, False, {"schedule": refs["schedule"]})
        except RiftError:
            continue
        found = out.get("result")
        found = found.get("result") if isinstance(found, dict) and "fields" not in found else found
        fields = found.get("fields") if isinstance(found, dict) else None
        names = [f.get("name") for f in fields or [] if isinstance(f, dict) and f.get("name")]
        refs[key] = names[0] if names else None


async def _play(
    report: Report,
    client: Caller,
    spec: Any,
    entry: Mapping[str, Any] | None,
    refs: Mapping[str, Any],
    stamp: str,
    title: str,
    required: Any,
) -> None:
    from .tools import typed

    name = spec.name
    if "revit" not in spec.hosts:
        report.checks.append(Check(name, "skipped", "an AutoCAD tool: not played against Revit"))
        return
    entry = dict(entry or {})
    if entry.get("_skip"):
        report.checks.append(Check(name, "skipped", str(entry["_skip"])))
        return
    expect = tuple(entry.get("_expect") or ())
    raw = {k: v for k, v in entry.items() if k not in CONTROL_KEYS}
    try:
        resolve(list(entry.get("_needs") or ()), refs, stamp)
        args = resolve(raw, refs, stamp)
    except Missing as missing:
        report.checks.append(Check(name, "skipped", f"the model has no {missing} to play it on"))
        return
    absent = [a[0] for a in typed.ARGS[name] if a[2] is required and a[0] not in args]
    if absent:
        report.checks.append(
            Check(name, "skipped", "no selftest arguments declared for " + ", ".join(absent))
        )
        return
    writes = spec.risk == "never_auto"
    if not writes and name in typed.PAGED and "limit" not in args:
        args["limit"] = 1
    started = time.monotonic()

    def ms() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        if writes:
            out = await dry_run_call(client, name, args, title)
            report.checks.append(Check(name, "ok", "dry run " + _receipt(out), ms()))
        else:
            out = await typed.call_typed(client, name, False, args)
            report.checks.append(Check(name, "ok", _summary(out.get("result")), ms()))
    except RiftError as exc:
        status = "refused" if exc.code in expect else "failed"
        report.checks.append(Check(name, status, f"{exc.code}: {exc.message}"[:500], ms()))
    except (AssertionError, KeyError, TypeError, ValueError) as exc:
        report.checks.append(Check(name, "failed", f"{type(exc).__name__}: {exc}"[:500], ms()))
