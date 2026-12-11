# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``mep_structure`` (ADR-043): circuits, insulation, sizing, systems, zones and
routing for MEP; trusses, beam systems, surface reinforcement, covers, connections, the analytical
model, loads and load cases for structure.

Every tool is a typed tool: its arguments here, its IronPython script in
``addin/src/Rift.Scripting/Tools/<Toolset>/<name>.py``, its tests in
``server/tests/unit/test_domain_mep_structure.py``. Writes are dry runs by default, one undo entry
when kept, lengths in mm; the ones that delete elements or definitions (insulation and lining,
placeholders replaced by real segments, routing rules) are declared as deleting so that Heimdall
asks the user first.
"""

from __future__ import annotations

from typing import Any, Literal

from ..fragment import (
    PAGE,
    REQUIRED,
    Connector,
    Fragment,
    Ids,
    Point,
    Points,
    Ref,
    SelftestCheck,
    SelftestContext,
    read,
    write,
)

_CIRCUIT_KINDS = Literal[
    "power",
    "data",
    "telephone",
    "security",
    "fire_alarm",
    "nurse_call",
    "controls",
    "communication",
]
_ROUTING_GROUPS = Literal[
    "segments",
    "elbows",
    "junctions",
    "crosses",
    "transitions",
    "unions",
    "mechanical_joints",
    "caps",
]
_FORCE = list[float]
_LIMIT_LISTED = ("limit_listed", int, 200, "ids listed in the answer (the count is always exact)")


async def _electrical_settings(ctx: SelftestContext) -> str:
    """The electrical settings answer, with its four lists, on any document."""
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "get_electrical_settings", False, {})
    res = out["result"]
    for key in ("voltage_types", "distribution_systems", "wire_types", "load_classifications"):
        assert key in res, sorted(res)
    return f"{len(res['load_classifications'])} load classification(s)"


async def _structural_settings(ctx: SelftestContext) -> str:
    """Load cases, natures and combinations of the document, one page."""
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "get_structural_settings", False, {"limit": 50})
    res = out["result"]
    assert "load_cases" in res and "load_natures" in res and "total" in res, sorted(res)
    return f"{len(res['load_cases'])} load case(s), {res['total']} combination(s)"


# Integration (phase 2): minimal arguments for ``rift-mcp selftest --tools`` (dry runs on a SANDBOX
# copy; ``$<name>`` is found by the probe of ``selftest_tools.py``). Tools left out need what the
# probe cannot supply without guessing at the model's content (listed in 00-status.md).
_STX, _STY = 400_000.0, 400_000.0
_ST_SQUARE = [[_STX, _STY], [_STX + 3000, _STY], [_STX + 3000, _STY + 3000], [_STX, _STY + 3000]]
_ST_NAME = "RIFT selftest {stamp}"
_ST_DEPENDS = ("SCRIPT_ERROR", "BAD_REQUEST")

_SELFTEST_ARGS: dict[str, dict[str, Any]] = {
    "create_circuit": {"element_ids": ["$electrical_fixture"]},
    "edit_circuit": {"circuit": "$circuit", "operation": "set", "load_name": _ST_NAME},
    "create_panel_schedule": {"panel": "$panel"},
    "set_mep_insulation": {"element_ids": ["$duct"], "operation": "add", "thickness_mm": 25.0},
    "create_mep_flex": {
        "kind": "flex_duct",
        "points_mm": [
            [_STX, _STY, 3000.0],
            [_STX + 1000, _STY, 3000.0],
            [_STX + 2000, _STY + 500, 3000.0],
        ],
        "level": "$level",
    },
    "create_mep_placeholder": {
        "kind": "duct",
        "from_mm": [_STX, _STY, 3000.0],
        "to_mm": [_STX + 3000, _STY, 3000.0],
        "level": "$level",
    },
    "convert_mep_placeholders": {"element_ids": ["$duct_placeholder"]},
    "set_mep_size": {"element_ids": ["$pipe"], "diameter_mm": 50.0},
    "create_mep_system": {
        "kind": "mechanical",
        "system_type": "$duct_system_type",
        "element_ids": ["$air_terminal"],
        # The terminal may already belong to a system of another type: then the tool says so.
        "_expect": _ST_DEPENDS,
    },
    "edit_mep_system_type": {
        "system_type": "$duct_system_type",
        "operation": "duplicate",
        "new_name": _ST_NAME,
    },
    "edit_mep_zone": {
        "operation": "create",
        "level": "$level",
        "name": _ST_NAME,
        # Revit 2027 has no Document.NewZone: the tool refuses create there.
        "_expect": _ST_DEPENDS,
    },
    "get_routing_preferences": {"type": "$duct_type"},
    "set_routing_preference": {
        "type": "$duct_type",
        "operation": "remove",
        "group": "elbows",
        "index": 0,
        # A duct type may have no elbow rule: then the tool says so.
        "_expect": _ST_DEPENDS,
    },
    "edit_mep_network": {
        "operation": "cap",
        "element_ids": ["$duct"],
        # The duct may have no open end: then the tool says so.
        "_expect": _ST_DEPENDS,
    },
    "get_mep_sections": {"system": "$duct_system"},
    "create_truss": {
        "type": "$truss_type",
        "from_mm": [_STX, _STY, 3000.0],
        "to_mm": [_STX + 6000, _STY, 3000.0],
        "level": "$level",
    },
    "create_beam_system": {"boundary_mm": _ST_SQUARE, "level": "$level"},
    "create_surface_reinforcement": {
        "kind": "area",
        "host": "$floor",
        # The first floor may not be a structural concrete floor: then the tool says so.
        "_expect": _ST_DEPENDS,
    },
    "set_rebar_cover": {"hosts": ["$floor"], "cover_mm": 30.0, "_expect": _ST_DEPENDS},
    "set_rebar_visibility": {"rebar_ids": ["$rebar"], "view": "$view3d", "unobscured": True},
    "create_structural_connection": {"element_ids": ["$beam"], "_expect": _ST_DEPENDS},
    "create_analytical_element": {
        "kind": "member",
        "from_mm": [_STX, _STY, 3000.0],
        "to_mm": [_STX + 3000, _STY, 3000.0],
    },
    "create_structural_load": {
        "kind": "line",
        "host": "$analytical_member",
        "force_kn": [0.0, 0.0, -1.0],
    },
    "edit_load_cases": {"operation": "create_nature", "name": _ST_NAME},
    "create_boundary_condition": {"kind": "point", "host": "$analytical_member"},
    "edit_structural_framing": {
        "element_ids": ["$beam"],
        "operation": "set",
        "start_extension_mm": 0.0,
    },
}


FRAGMENT = Fragment(
    selftest_args=_SELFTEST_ARGS,
    domain="mep_structure",
    title="MEP circuits, insulation, sizing, systems and zones; trusses, surface reinforcement, "
    "the analytical model and loads",
    tools=(
        # -- electrical --------------------------------------------------------------------------
        write(
            "create_circuit",
            "mep",
            "Create an electrical circuit (power, data, fire alarm...) from electrical fixtures, "
            "devices or equipment, optionally assigned to a panel, with its load name and rating. "
            "Lighting fixtures go on a power circuit.",
        ),
        write(
            "edit_circuit",
            "mep",
            "Change an electrical circuit: add or remove elements, select or disconnect its "
            "panel, set its load name, rating and wire type, or draw its wires in a plan view. "
            "Removing every element (which would delete the circuit) is refused.",
            overwrites=True,
        ),
        write(
            "create_panel_schedule",
            "mep",
            "Create the panel schedule view of an electrical panel, from a panel schedule "
            "template or Revit's default one (get_panel_schedule reads it).",
        ),
        read(
            "get_electrical_settings",
            "mep",
            "Electrical settings: voltage types, distribution systems, wire types, load "
            "classifications with their demand factor, and demand factor definitions with their "
            "rule and table.",
        ),
        # -- mechanical and piping ---------------------------------------------------------------
        write(
            "set_mep_insulation",
            "mep",
            "Add, change (type, thickness) or remove the insulation of ducts, pipes and their "
            "fittings, or the lining of ducts. Removing deletes the insulation or lining "
            "elements (Heimdall asks first; ADR-051).",
            overwrites=True,
        ),
        write(
            "create_mep_flex",
            "mep",
            "Create a flex duct or a flex pipe through points, connected to the open connectors "
            "found at its two ends (an air terminal, a duct end).",
        ),
        write(
            "create_mep_placeholder",
            "mep",
            "Create a duct or pipe placeholder (a single-line layout segment) between two points.",
        ),
        write(
            "convert_mep_placeholders",
            "mep",
            "Convert duct or pipe placeholders into real ducts or pipes with fittings, from the "
            "routing preferences of their type. The placeholders are deleted and replaced.",
            deletes=True,
        ),
        write(
            "set_mep_size",
            "mep",
            "Set the size (diameter, or width and height) of ducts, pipes, cable trays and "
            "conduits, and the slope of pipes (the end point is moved). Revit's sizing tool has "
            "no API: sizes are given, not computed.",
            overwrites=True,
        ),
        write(
            "create_mep_system",
            "mep",
            "Create a duct or piping system of a system type from terminals, fixtures and "
            "equipment, with an optional base equipment and name.",
        ),
        write(
            "edit_mep_system_type",
            "mep",
            "Duplicate a duct or piping system type, or set its abbreviation, line colour, "
            "material and calculation level.",
            overwrites=True,
        ),
        write(
            "edit_mep_zone",
            "mep",
            "Create an HVAC zone on a level, or add or remove MEP spaces in a zone (spaces are "
            "placed by create_room kind space).",
            overwrites=True,
        ),
        read(
            "get_space_loads",
            "mep",
            "MEP spaces and HVAC zones with their heating and cooling loads, airflows, "
            "occupancy, area and volume (SI units), paged.",
        ),
        read(
            "get_routing_preferences",
            "mep",
            "The routing preferences of a duct or pipe type: for each group (segments, elbows, "
            "junctions...) its rules, part and size range in mm.",
        ),
        write(
            "set_routing_preference",
            "mep",
            "Add a rule (a segment or fitting type, with an optional size range) to a group of "
            "the routing preferences of a duct or pipe type, or remove one.",
            deletes=True,
        ),
        write(
            "edit_mep_network",
            "mep",
            "Network gestures Revit's API offers: connect an air terminal on a duct, break a duct "
            "or pipe at a point, tap a branch onto a main, cap the open ends of a segment, join "
            "placeholders at an elbow or a tee.",
            overwrites=True,
        ),
        read(
            "get_mep_sections",
            "mep",
            "The calculation sections of a duct or piping system: flow, velocity, friction, "
            "pressure loss, length and elements, and the critical path, paged.",
        ),
        # -- structure ---------------------------------------------------------------------------
        write(
            "create_truss",
            "structure",
            "Create a truss of a truss type along a line, on a level or a horizontal plane at the "
            "line's height.",
        ),
        write(
            "create_beam_system",
            "structure",
            "Create a beam system inside a closed boundary on a level, beams parallel to one "
            "edge or to a direction, with an optional beam type.",
        ),
        write(
            "create_surface_reinforcement",
            "structure",
            "Create area reinforcement, path reinforcement, a fabric area or a fabric sheet in a "
            "concrete host (floor, wall, foundation). Revit's default area or path reinforcement "
            "type is created when the document has none.",
        ),
        write(
            "set_rebar_cover",
            "structure",
            "Set the common rebar cover of concrete hosts to a cover type, found by name or by "
            "distance (a cover type of that distance is created when none exists).",
            overwrites=True,
        ),
        write(
            "set_rebar_visibility",
            "structure",
            "Show rebar unobscured in a view, and choose how a rebar set is presented (all bars, "
            "first and last, middle).",
            overwrites=True,
        ),
        read(
            "get_rebar_details",
            "structure",
            "Rebar of a host or by id: covers of the host, constrained handles and their "
            "constraints, couplers at each end, unobscured state in a view, paged.",
        ),
        write(
            "create_structural_connection",
            "structure",
            "Create a structural connection between framing, columns, plates or walls, of a "
            "connection type or generic.",
        ),
        write(
            "create_analytical_element",
            "structure",
            "Create an analytical member (a line) or an analytical panel (a closed boundary), "
            "optionally associated with a physical element.",
        ),
        read(
            "get_analytical_model",
            "structure",
            "Analytical members and panels with their geometry in mm, structural role, end "
            "releases and the physical element they are associated with, paged.",
        ),
        write(
            "create_structural_load",
            "structure",
            "Create a point or line load on an analytical member, or an area load on a panel, "
            "with force and moment in kN, kN/m or kN/m2, in a load case. Without a load type in "
            "the document, Revit's default type is used.",
        ),
        write(
            "edit_load_cases",
            "structure",
            "Create a load nature, a load case of a nature and category, or a load combination of "
            "factored cases.",
        ),
        read(
            "get_structural_settings",
            "structure",
            "Load natures, load cases, load usages and boundary conditions of the document, and "
            "its load combinations with their factors, paged.",
        ),
        write(
            "create_boundary_condition",
            "structure",
            "Create a point, line or area boundary condition on an analytical element: fixed, "
            "released or spring for each translation and rotation.",
        ),
        write(
            "edit_structural_framing",
            "structure",
            "Change structural framing and columns: start/end extensions and level offsets, "
            "justification and usage, end releases of the analytical member, coping, joins at "
            "an end, attach or detach a column top or base.",
            overwrites=True,
        ),
    ),
    args={
        "create_circuit": [
            ("element_ids", Ids, REQUIRED, "electrical fixtures, devices or equipment to circuit"),
            ("kind", _CIRCUIT_KINDS, "power", "circuit type (lighting is power)"),
            ("panel", Ref | None, None, "electrical equipment id or name to assign as the panel"),
            ("load_name", str | None, None, "load name of the circuit"),
            ("rating_a", float | None, None, "rating of the circuit breaker, A"),
        ],
        "edit_circuit": [
            ("circuit", Ref, REQUIRED, "circuit (electrical system) id, or its panel/number"),
            (
                "operation",
                Literal["add", "remove", "select_panel", "disconnect_panel", "set", "wires"],
                REQUIRED,
                "what to change",
            ),
            ("element_ids", Ids | None, None, "add/remove: the elements"),
            ("panel", Ref | None, None, "select_panel: electrical equipment id or name"),
            ("load_name", str | None, None, "set: load name"),
            ("rating_a", float | None, None, "set: rating, A"),
            ("wire_type", Ref | None, None, "set: wire type name or id"),
            ("view", Ref | None, None, "wires: plan view id or name (default: the active view)"),
            ("wiring", Literal["arc", "chamfer"], "arc", "wires: arc or chamfer wiring"),
        ],
        "create_panel_schedule": [
            ("panel", Ref, REQUIRED, "electrical panel id or name"),
            (
                "template",
                Ref | None,
                None,
                "panel schedule template id or name (default: Revit's default for the panel)",
            ),
            ("name", str | None, None, "name of the schedule view"),
        ],
        "get_electrical_settings": [],
        "set_mep_insulation": [
            ("element_ids", Ids, REQUIRED, "ducts, pipes, their fittings and accessories"),
            ("operation", Literal["add", "set", "remove"], REQUIRED, "add, change or remove"),
            ("kind", Literal["insulation", "lining"], "insulation", "lining is for ducts only"),
            ("type", Ref | None, None, "add/set: insulation or lining type (default: the first)"),
            ("thickness_mm", float | None, None, "add/set: thickness, mm (add: required)"),
            _LIMIT_LISTED,
        ],
        "create_mep_flex": [
            ("kind", Literal["flex_duct", "flex_pipe"], REQUIRED, "what to create"),
            ("points_mm", Points, REQUIRED, "[[x, y, z], ...] mm, at least 2 points"),
            ("type", Ref | None, None, "flex duct or flex pipe type (default: the first)"),
            (
                "system_type",
                Ref | None,
                None,
                "duct or piping system type (default: the connector's, else the first)",
            ),
            ("level", Ref | None, None, "reference level (default: nearest below)"),
            ("diameter_mm", float | None, None, "diameter, mm (default: the connector's)"),
            ("connect", bool, True, "connect to an open connector found at either end"),
        ],
        "create_mep_placeholder": [
            ("kind", Literal["duct", "pipe"], REQUIRED, "duct or pipe placeholder"),
            ("from_mm", Point, REQUIRED, "start [x, y, z] mm"),
            ("to_mm", Point, REQUIRED, "end [x, y, z] mm"),
            ("type", Ref | None, None, "duct or pipe type (default: the first)"),
            ("system_type", Ref | None, None, "system type (default: the first of the domain)"),
            ("level", Ref | None, None, "reference level (default: nearest below)"),
            ("diameter_mm", float | None, None, "round size, mm"),
            ("width_mm", float | None, None, "rectangular duct width, mm"),
            ("height_mm", float | None, None, "rectangular duct height, mm"),
        ],
        "convert_mep_placeholders": [
            ("element_ids", Ids, REQUIRED, "duct or pipe placeholders (one domain per call)"),
            _LIMIT_LISTED,
        ],
        "set_mep_size": [
            ("element_ids", Ids, REQUIRED, "ducts, pipes, cable trays or conduits"),
            ("diameter_mm", float | None, None, "round duct, pipe, conduit"),
            ("width_mm", float | None, None, "rectangular or oval duct, cable tray"),
            ("height_mm", float | None, None, "rectangular or oval duct, cable tray"),
            (
                "slope_pct",
                float | None,
                None,
                "pipes: slope in percent; the end farthest from the start is raised or lowered",
            ),
            ("slope_down", bool, True, "pipes: the slope falls from start to end"),
        ],
        "create_mep_system": [
            ("kind", Literal["mechanical", "piping"], REQUIRED, "duct or piping system"),
            ("system_type", Ref, REQUIRED, "duct or piping system type id or name"),
            ("element_ids", Ids, REQUIRED, "terminals, fixtures, equipment to put in the system"),
            ("base_equipment", int | None, None, "equipment id whose connector feeds the system"),
            ("name", str | None, None, "system name (default: Revit's next name)"),
        ],
        "edit_mep_system_type": [
            ("system_type", Ref, REQUIRED, "duct or piping system type id or name"),
            ("operation", Literal["duplicate", "set"], REQUIRED, "duplicate it, or change it"),
            ("new_name", str | None, None, "duplicate: name of the copy (then set applies to it)"),
            ("abbreviation", str | None, None, "abbreviation"),
            ("line_color", list[int] | str | None, None, "line colour [r, g, b] or #RRGGBB"),
            ("material", Ref | None, None, "material id or name"),
            (
                "calculation",
                Literal["all", "flow", "volume", "performance", "none"] | None,
                None,
                "calculation level of the systems of this type",
            ),
        ],
        "edit_mep_zone": [
            ("operation", Literal["create", "add", "remove"], REQUIRED, "what to do"),
            ("zone", Ref | None, None, "add/remove: zone id or name"),
            ("level", Ref | None, None, "create: level id or name"),
            ("phase", Ref | None, None, "create: phase (default: the last phase)"),
            ("name", str | None, None, "create: zone name"),
            ("space_ids", Ids | None, None, "spaces to add (create, add) or remove"),
        ],
        "get_space_loads": [
            ("level", Ref | None, None, "only spaces and zones of this level"),
            ("zone", Ref | None, None, "only this zone and its spaces"),
            ("include_zones", bool, True, "also list the zones"),
        ]
        + PAGE,
        "get_routing_preferences": [
            ("type", Ref, REQUIRED, "duct or pipe type id or name"),
        ],
        "set_routing_preference": [
            ("type", Ref, REQUIRED, "duct or pipe type id or name"),
            ("operation", Literal["add", "remove"], REQUIRED, "add or remove a rule"),
            ("group", _ROUTING_GROUPS, REQUIRED, "rule group"),
            ("part", Ref | None, None, "add: pipe segment or fitting type id or name"),
            ("index", int | None, None, "add: position (default: last); remove: the rule index"),
            ("min_mm", float | None, None, "add: smallest size the rule applies to, mm"),
            ("max_mm", float | None, None, "add: largest size the rule applies to, mm"),
            ("description", str | None, None, "add: rule description"),
        ],
        "edit_mep_network": [
            (
                "operation",
                Literal[
                    "connect_terminal",
                    "break",
                    "tap",
                    "cap",
                    "placeholder_elbow",
                    "placeholder_tee",
                ],
                REQUIRED,
                "the gesture",
            ),
            (
                "element_ids",
                Ids | None,
                None,
                "connect_terminal: [air terminal, duct]; break, cap: [segment]; placeholder_elbow: "
                "two placeholders; placeholder_tee: [main, branch]",
            ),
            ("at_mm", Point | None, None, "break: the point on the segment"),
            ("connector", Connector | None, None, "tap: branch connector {element_id, index?}"),
            ("main", int | None, None, "tap: the main duct or pipe id"),
            ("type", Ref | None, None, "cap: cap fitting type (default: the routing preference)"),
        ],
        "get_mep_sections": [
            ("system", Ref, REQUIRED, "duct or piping system id or name"),
            ("include_elements", bool, False, "list the element ids of each section"),
        ]
        + PAGE,
        "create_truss": [
            ("type", Ref, REQUIRED, "truss type id or name"),
            ("from_mm", Point, REQUIRED, "start [x, y, z] mm"),
            ("to_mm", Point, REQUIRED, "end [x, y, z] mm (same z as the start)"),
            ("level", Ref | None, None, "level (default: nearest below)"),
        ],
        "create_beam_system": [
            ("boundary_mm", Points, REQUIRED, "closed polygon [[x, y], ...] mm"),
            ("level", Ref, REQUIRED, "level id or name"),
            ("direction_edge", int, 0, "index of the boundary edge the beams are parallel to"),
            ("beam_type", Ref | None, None, "structural framing type of the beams"),
            ("elevation_mm", float | None, None, "elevation above the level, mm"),
        ],
        "create_surface_reinforcement": [
            (
                "kind",
                Literal["area", "path", "fabric_area", "fabric_sheet"],
                REQUIRED,
                "what to create",
            ),
            ("host", int, REQUIRED, "concrete floor, wall or foundation id"),
            (
                "boundary_mm",
                Points | None,
                None,
                "area/fabric_area: closed polygon [[x, y, z], ...] mm on the host (default: the "
                "host's boundary); path: the polyline of the path",
            ),
            ("major_direction", list[float] | None, None, "area/fabric_area: [x, y, z] direction"),
            ("type", Ref | None, None, "reinforcement, fabric area or fabric sheet type"),
            ("bar_type", Ref | None, None, "area/path: rebar bar type (default: the first)"),
            ("fabric_sheet_type", Ref | None, None, "fabric_area: fabric sheet type"),
            ("flip", bool, False, "path: bars on the other side of the path"),
        ],
        "set_rebar_cover": [
            ("hosts", Ids, REQUIRED, "concrete host ids"),
            ("cover_type", Ref | None, None, "rebar cover type id or name"),
            ("cover_mm", float | None, None, "cover distance, mm (found, or created)"),
        ],
        "set_rebar_visibility": [
            ("rebar_ids", Ids, REQUIRED, "rebar (or rebar set) ids"),
            ("view", Ref | None, None, "view id or name (default: the active view)"),
            ("unobscured", bool | None, None, "show the bars unobscured in the view"),
            (
                "presentation",
                Literal["all", "first_last", "middle"] | None,
                None,
                "which bars of a set the view shows",
            ),
        ],
        "get_rebar_details": [
            ("host", int | None, None, "rebar of this host"),
            ("rebar_ids", Ids | None, None, "these rebar"),
            ("view", Ref | None, None, "report the unobscured state in this view"),
        ]
        + PAGE,
        "create_structural_connection": [
            ("element_ids", Ids, REQUIRED, "framing, columns, plates or walls to connect"),
            ("type", Ref | None, None, "structural connection type (default: generic)"),
        ],
        "create_analytical_element": [
            ("kind", Literal["member", "panel"], REQUIRED, "member (a line) or panel"),
            ("from_mm", Point | None, None, "member: start [x, y, z] mm"),
            ("to_mm", Point | None, None, "member: end [x, y, z] mm"),
            (
                "boundary_mm",
                Points | None,
                None,
                "panel: closed planar polygon [[x, y, z], ...] mm",
            ),
            ("physical", int | None, None, "physical element to associate it with"),
        ],
        "get_analytical_model": [
            ("kind", Literal["all", "member", "panel"], "all", "what to list"),
            ("physical", int | None, None, "only the analytical element of this physical one"),
        ]
        + PAGE,
        "create_structural_load": [
            ("kind", Literal["point", "line", "area"], REQUIRED, "load kind"),
            (
                "host",
                int | None,
                None,
                "point, line: analytical member; area: analytical panel",
            ),
            ("at_mm", Point | None, None, "point: [x, y, z] mm on the host"),
            ("force_kn", _FORCE, REQUIRED, "[fx, fy, fz] kN, kN/m or kN/m2"),
            ("moment_knm", _FORCE | None, None, "point/line: [mx, my, mz] kN.m or kN.m/m"),
            ("load_case", Ref | None, None, "load case id or name"),
        ],
        "edit_load_cases": [
            (
                "operation",
                Literal["create_nature", "create_case", "create_combination"],
                REQUIRED,
                "what to create",
            ),
            ("name", str, REQUIRED, "name of the new nature, case or combination"),
            ("nature", Ref | None, None, "create_case: load nature id or name"),
            (
                "category",
                Literal[
                    "dead",
                    "live",
                    "wind",
                    "snow",
                    "roof_live",
                    "accidental",
                    "temperature",
                    "seismic",
                ],
                "dead",
                "create_case: load case category",
            ),
            (
                "factors",
                list[dict[str, float | int | str]] | None,
                None,
                "create_combination: [{case, factor}] (case: id or name of a case or combination)",
            ),
            ("combination_type", Literal["combination", "envelope"], "combination", "type"),
            (
                "state",
                Literal["ultimate", "serviceability", "accidental", "special"],
                "ultimate",
                "create_combination: limit state",
            ),
        ],
        "get_structural_settings": PAGE,
        "create_boundary_condition": [
            ("kind", Literal["point", "line", "area"], REQUIRED, "condition kind"),
            ("host", int, REQUIRED, "analytical member (point, line) or panel (area)"),
            ("end", int, 0, "point: the member end, 0 (start) or 1 (end)"),
            (
                "translation",
                list[Literal["fixed", "release"]],
                ["fixed", "fixed", "fixed"],
                "[x, y, z] translations",
            ),
            (
                "rotation",
                list[Literal["fixed", "release"]],
                ["fixed", "fixed", "fixed"],
                "point: [x, y, z]; line: [x] rotations (area: none)",
            ),
        ],
        "edit_structural_framing": [
            ("element_ids", Ids, REQUIRED, "structural framing or columns"),
            (
                "operation",
                Literal["set", "release", "cope", "uncope", "join_end", "attach", "detach"],
                REQUIRED,
                "what to change",
            ),
            ("start_extension_mm", float | None, None, "set: start extension, mm"),
            ("end_extension_mm", float | None, None, "set: end extension, mm"),
            ("start_offset_mm", float | None, None, "set: start level offset, mm"),
            ("end_offset_mm", float | None, None, "set: end level offset, mm"),
            (
                "z_justification",
                Literal["top", "center", "origin", "bottom"] | None,
                None,
                "set: vertical justification",
            ),
            (
                "usage",
                Literal["girder", "joist", "purlin", "horizontal_bracing", "other"] | None,
                None,
                "set: structural usage",
            ),
            (
                "release",
                Literal["fixed", "pinned", "bending_moment"] | None,
                None,
                "release: release type of the analytical member",
            ),
            ("end", Literal["start", "end", "both"], "both", "release/join_end: which end"),
            ("allow_join", bool, True, "join_end: allow (true) or disallow the join"),
            ("cutter", int | None, None, "cope/uncope: the element that copes the framing"),
            ("target", int | None, None, "attach/detach: floor, roof or beam the column meets"),
            ("column_end", Literal["top", "base"], "top", "attach/detach: column end"),
        ],
    },
    # ADR-051: set_mep_insulation asks only when it removes (mode.REMOVING_ARGUMENTS).
    deletes=frozenset({"convert_mep_placeholders", "set_routing_preference"}),
    selftest=(
        SelftestCheck("electrical_settings", _electrical_settings),
        SelftestCheck("structural_settings", _structural_settings),
    ),
    to_check_in_revit=(
        "create_mep_segment (M7 defect fixed in M8): on a SANDBOX copy with a duct "
        "[0,6000,2500]->[8000,6000,2500] already there, create a second duct from [8000,6000,2500] "
        "to [8000,9000,2500]: kept, connected at its start to the first one, no 'referenced object "
        "is not valid'; repeat with the same points as the first duct: kept with a warning, not "
        "an error (the end over the first duct is listed in not_connected with the reason).",
        "create_circuit on two receptacles with a panel: get_panel_schedule lists the circuit with "
        "its load name and rating; edit_circuit remove of the last element is refused.",
        "edit_circuit wires in a plan view: NewWires draws one wire run per circuit "
        "(arc or chamfer); when it draws none, the call is refused with the members visible in "
        "the view.",
        "create_panel_schedule without a template: the view is created and GetPanel() is the "
        "panel.",
        "set_mep_insulation add then set then remove on a duct and its elbow: thickness read back "
        "in mm; remove deletes the insulation only (Heimdall asks first).",
        "create_mep_flex from an air terminal connector to a duct end: both ends connected.",
        "create_mep_placeholder then convert_mep_placeholders: the placeholders are replaced by "
        "ducts with fittings and the new ids are listed.",
        "set_mep_size on a pipe with slope_pct 1: the end point moves, the slope parameter reads "
        "1 %; a size outside the pipe segment's table is refused with the sizes.",
        "create_mep_system with base_equipment: BaseEquipment of the new system is that equipment.",
        "edit_mep_system_type set line_color and calculation: read back on the type.",
        "edit_mep_zone create with two spaces: the zone lists them; remove one.",
        "get_space_loads: values in W, L/s and m2 match the space properties in Revit.",
        "set_routing_preference add then remove an elbow rule: the type's routing preferences "
        "show it, then not.",
        "edit_mep_network connect_terminal (air terminal on a duct face), break at a point (two "
        "ducts), tap, cap on a pipe's open ends (and on a duct: PlaceCapOnOpenEnds is a "
        "PlumbingUtils method).",
        "get_mep_sections on a calculated duct system: flow and pressure loss per section in L/s "
        "and Pa.",
        "create_truss on a level and create_beam_system in a 6000 x 4000 bay: members created.",
        "create_surface_reinforcement area, path, fabric_area and fabric_sheet in a structural "
        "floor: each created, bar type and type read back.",
        "set_rebar_cover cover_mm 35: a cover type of 35 mm is found or created and the host's "
        "common cover reads it.",
        "set_rebar_visibility unobscured in a 3D view, presentation first_last on a set.",
        "create_structural_connection generic between a beam and a column.",
        "create_analytical_element member with physical: the association reads back both ways.",
        "create_structural_load point and line on an analytical member: kN "
        "values read back by list_structural_loads.",
        "edit_load_cases create_case then create_combination 1.35 G + 1.5 Q: factors read back "
        "by get_structural_settings.",
        "create_boundary_condition point at the end of an analytical member (end reference from "
        "AnalyticalElement.GetReference with a start/end point selector) and area on an analytical "
        "panel.",
        "edit_structural_framing set extensions, release pinned, cope, join_end, attach a column "
        "top to a floor and detach it.",
    ),
)
