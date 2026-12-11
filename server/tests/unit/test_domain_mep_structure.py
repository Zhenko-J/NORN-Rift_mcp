# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``mep_structure`` (ADR-043): circuits, insulation, sizing, systems, zones, routing
for MEP; trusses, surface reinforcement, covers, connections, the analytical model and loads.

The generic checks (arguments, scripts and their header, annotations, plan notes) run in
``test_fragments.py`` on every fragment; these tests cover what is specific to the domain: which
tools read, write or delete, the arguments sent to the add-in, the refusals before sending, the M7
defect fixed in ``create_mep_segment`` and the selftest checks."""

from __future__ import annotations

from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import mode, selftest
from rift_mcp.domains import mep_structure
from rift_mcp.errors import RiftError
from rift_mcp.registry import get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import typed

FRAGMENT = mep_structure.FRAGMENT
from scripts_dir import SCRIPTS as TOOLS  # noqa: E402

READS = {
    "get_electrical_settings",
    "get_space_loads",
    "get_routing_preferences",
    "get_mep_sections",
    "get_rebar_details",
    "get_analytical_model",
    "get_structural_settings",
}
DELETES = {"convert_mep_placeholders", "set_routing_preference"}
# ADR-051: set_mep_insulation asks only when it removes (mode.REMOVING_ARGUMENTS).
OVERWRITES = {
    "set_mep_insulation",
    "edit_circuit",
    "set_mep_size",
    "edit_mep_system_type",
    "edit_mep_zone",
    "edit_mep_network",
    "set_rebar_cover",
    "set_rebar_visibility",
    "edit_structural_framing",
}


def _answer(addin: FakeAddin, tool: str, result: dict[str, Any], dry: bool = True) -> None:
    addin.answer("lease", LEASE_OK)
    run = {"outcome": "rolled_back" if dry else "ok", "reason": "dry_run" if dry else None}
    addin.answer("tool", {"status": "ok", "result": {"tool": tool, "result": result, "run": run}})


def test_the_domain_declares_its_reads_writes_and_deletes() -> None:
    names = {t.name for t in FRAGMENT.tools}
    assert len(names) == 31
    for name in names:
        spec = get(name)
        assert spec.wave == "M8" and spec.remote_op == f"tool:{name}", name
        if name in READS:
            assert (spec.risk, spec.read_only) == ("auto", True), name
        else:
            assert spec.risk == "never_auto" and not spec.read_only, name
            assert spec.destructive == (name in DELETES | OVERWRITES), name
    assert FRAGMENT.deletes == DELETES
    assert DELETES <= typed.DELETES and DELETES <= mode.DELETES
    assert FRAGMENT.overwriting == OVERWRITES


@pytest.mark.parametrize("name", sorted(DELETES))
def test_a_deleting_write_starts_with_the_deleting_header(name: str) -> None:
    first = (TOOLS / f"{name}.py").read_text(encoding="utf-8").splitlines()[0]
    assert first == "# rift-tool: write deletes"


async def test_create_circuit_sends_its_inputs_as_a_dry_run() -> None:
    addin = FakeAddin()
    _answer(addin, "create_circuit", {"circuit": {"id": 9}})
    await typed.call_typed(
        _client(addin),
        "create_circuit",
        True,
        {"element_ids": [11, 12], "panel": "P1", "rating_a": 16.0, "expected_document": "SANDBOX"},
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "create_circuit"
    assert sent["inputs"] == {"element_ids": [11, 12], "panel": "P1", "rating_a": 16.0}


async def test_a_write_needs_the_expected_document() -> None:
    addin = FakeAddin()
    _answer(addin, "set_mep_insulation", {})
    with pytest.raises(RiftError) as err:
        await typed.call_typed(
            _client(addin),
            "set_mep_insulation",
            True,
            {"element_ids": [5], "operation": "remove"},
        )
    assert err.value.code == "EXPECTED_DOCUMENT_REQUIRED"
    assert addin.calls == []


async def test_get_space_loads_is_one_page() -> None:
    addin = FakeAddin()
    page = {"items": [], "total": 0, "offset": 0, "limit": 10, "next_offset": None}
    _answer(addin, "get_space_loads", page)
    out = await typed.call_typed(
        _client(addin), "get_space_loads", False, {"level": "L1", "limit": 10}
    )
    assert addin.calls[1]["args"]["inputs"] == {"level": "L1", "limit": 10}
    assert out["result"]["total"] == 0


async def test_a_page_too_large_is_refused_before_sending() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError):
        await typed.call_typed(
            _client(addin), "get_mep_sections", False, {"system": 1, "limit": 99999}
        )
    assert addin.calls == []


async def test_the_schemas_served_carry_the_choices() -> None:
    server = build_server(ClientPool(lambda _pid: _client(FakeAddin())))
    tools = {t.name: t for t in await server.list_tools()}
    ins = tools["set_mep_insulation"].inputSchema
    assert ins["properties"]["dry_run"]["default"] is True
    assert set(ins["required"]) >= {"element_ids", "operation", "expected_document"}
    assert tools["set_mep_insulation"].annotations.destructiveHint is True
    net = tools["edit_mep_network"].inputSchema["properties"]["operation"]
    assert "connect_terminal" in str(net) and "placeholder_tee" in str(net)
    assert tools["get_analytical_model"].annotations.readOnlyHint is True


def test_create_mep_segment_finds_its_connectors_again_after_the_regeneration() -> None:
    """M7 acceptance defect: a Connector read before the creation was used again after it."""
    body = (TOOLS / "create_mep_segment.py").read_text(encoding="utf-8")
    tx = body.index('with tx("create_mep_segment")')
    assert body.index("start_ref, end_ref = ref_of(") < tx
    after = body[tx:]
    assert "connector_by(ref)" in after
    assert "other.Owner" not in after and "index_of(other)" not in after


def test_scripts_import_no_name_missing_from_another_revit_year() -> None:
    """Names that differ by year are reached by getattr, never imported (years 2025-2027)."""
    for t in FRAGMENT.typed:
        body = (TOOLS / f"{t.name}.py").read_text(encoding="utf-8")
        for missing in ("RebarHookOrientation", "BarTerminationsData", "SetSolidInView"):
            assert missing not in body, (t.name, missing)
    load_cases = (TOOLS / "edit_load_cases.py").read_text(encoding="utf-8")
    assert "getattr(LoadCombinationState, STATES[st], None)" in load_cases


async def test_the_selftest_checks_read_the_settings() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    elec = {
        "voltage_types": [],
        "distribution_systems": [],
        "wire_types": [],
        "load_classifications": [{"id": 1}],
    }
    struct = {"load_cases": [{"id": 2}], "load_natures": [], "total": 3, "load_combinations": []}
    addin.answer(
        "tool",
        {"status": "ok", "result": {"tool": "get_electrical_settings", "result": elec, "run": {}}},
        {
            "status": "ok",
            "result": {"tool": "get_structural_settings", "result": struct, "run": {}},
        },
    )
    report = selftest.Report()
    ctx = fr.SelftestContext(_client(addin), "PLAN", "1200", sandbox=False, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, FRAGMENT)
    assert [(c.name, c.status) for c in report.checks] == [
        ("mep_structure.electrical_settings", "ok"),
        ("mep_structure.structural_settings", "ok"),
    ]
    assert "1 load classification" in report.checks[0].detail
    assert "3 combination" in report.checks[1].detail


# -- M8 acceptance fixes -------------------------------------------------------------------------


class _XYZ:
    """The few XYZ members overlap_mm uses, in feet."""

    def __init__(self, x: float, y: float, z: float) -> None:
        self.v = (x, y, z)

    def __sub__(self, o: _XYZ) -> _XYZ:
        return _XYZ(*(a - b for a, b in zip(self.v, o.v, strict=True)))

    def GetLength(self) -> float:  # noqa: N802 - Revit's name
        return sum(a * a for a in self.v) ** 0.5

    def Normalize(self) -> _XYZ:  # noqa: N802
        n = self.GetLength()
        return _XYZ(*(a / n for a in self.v))

    def Multiply(self, k: float) -> _XYZ:  # noqa: N802
        return _XYZ(*(a * k for a in self.v))

    def DotProduct(self, o: _XYZ) -> float:  # noqa: N802
        return sum(a * b for a, b in zip(self.v, o.v, strict=True))


def _overlap_mm() -> Any:
    import ast

    body = (TOOLS / "create_mep_segment.py").read_text(encoding="utf-8")
    fn = next(
        n for n in ast.parse(body).body if isinstance(n, ast.FunctionDef) and n.name == "overlap_mm"
    )
    scope: dict[str, Any] = {"MM": 304.8, "TOLERANCE_MM": 1.0}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "overlap_mm", "exec"), scope)  # noqa: S102
    return scope["overlap_mm"]


def _ft(x_mm: float, y_mm: float = 0.0, z_mm: float = 0.0) -> _XYZ:
    return _XYZ(x_mm / 304.8, y_mm / 304.8, z_mm / 304.8)


def test_create_mep_segment_sees_a_segment_drawn_over_another() -> None:
    """M8 acceptance: a duct on the points of an existing one is kept, that end left unconnected."""
    overlap = _overlap_mm()
    assert overlap(_ft(0), _ft(8000), _ft(0), _ft(8000)) == pytest.approx(8000.0, abs=0.01)
    assert overlap(_ft(8000), _ft(0), _ft(4000), _ft(12000)) == pytest.approx(4000.0, abs=0.01)
    # extending a duct from its end, at a right angle, or alongside at 300 mm: no overlap
    assert overlap(_ft(8000), _ft(12000), _ft(0), _ft(8000)) == 0.0
    assert overlap(_ft(8000), _ft(8000, 3000), _ft(0), _ft(8000)) == 0.0
    assert overlap(_ft(0, 300), _ft(8000, 300), _ft(0), _ft(8000)) == 0.0


def test_create_mep_segment_never_fails_on_a_connection() -> None:
    body = (TOOLS / "create_mep_segment.py").read_text(encoding="utf-8")
    after = body[body.index('with tx("create_mep_segment")') :]
    assert "SubTransaction(doc)" in after and "sub.RollBack()" in after
    assert "Revit refused to connect" not in body
    assert '"not_connected": not_connected' in body


def test_create_mep_system_sets_the_base_equipment_from_a_connector_read_again() -> None:
    body = (TOOLS / "create_mep_system.py").read_text(encoding="utf-8")
    created = body.index("sys_cls.Create(")
    assert body.index("base_conn = connector_again(") > created
    again = body.index("base_conn = connector_again(")
    assert body.index("system.BaseEquipmentConnector = base_conn") > again


def test_create_truss_finds_its_types_by_category() -> None:
    body = (TOOLS / "create_truss.py").read_text(encoding="utf-8")
    assert "OST_Truss" in body and "WhereElementIsElementType()" in body
    assert "collect(TrussType)" not in body and "TrussType\n" not in body


def test_create_structural_load_uses_the_default_type_when_there_is_none() -> None:
    body = (TOOLS / "create_structural_load.py").read_text(encoding="utf-8")
    assert "ltype = types[0] if types else None" in body
    assert "has no %s load type" not in body


def test_create_structural_load_refuses_a_point_load_without_a_host() -> None:
    body = (TOOLS / "create_structural_load.py").read_text(encoding="utf-8")
    assert "InvalidElementId" not in body
    assert "a point load needs host" in body


def test_create_boundary_condition_takes_the_default_rotation_on_a_line() -> None:
    body = (TOOLS / "create_boundary_condition.py").read_text(encoding="utf-8")
    assert 'one not in (None, [], ["fixed", "fixed", "fixed"])' in body


def test_place_family_instance_hosts_on_the_sides_of_a_wall() -> None:
    body = (TOOLS / "place_family_instance.py").read_text(encoding="utf-8")
    assert "GetTopFaces(host)" in body and "not isinstance(host, Wall):" in body
    assert "a wall has no %s face to host on" in body
    assert "not a loadable family type" in body


def test_create_boundary_condition_reads_the_point_of_a_point_condition_only() -> None:
    body = (TOOLS / "create_boundary_condition.py").read_text(encoding="utf-8")
    assert "host.GetReference(AnalyticalModelSelector(" in body
    assert 'bc.Point if kind == "point" else None' in body
    assert body.count(".Point") == 1


def test_get_electrical_settings_gives_volts_va_and_names() -> None:
    body = (TOOLS / "get_electrical_settings.py").read_text(encoding="utf-8")
    assert "UnitTypeId.Volts" not in body and "UnitTypeId.VoltAmperes" in body
    assert "str(w.Conduit)" not in body


def test_set_mep_size_checks_the_pipe_segment_sizes() -> None:
    body = (TOOLS / "set_mep_size.py").read_text(encoding="utf-8")
    assert "GetSizes()" in body and "is not a size of the segment" in body
