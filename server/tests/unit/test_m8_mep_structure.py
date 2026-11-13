# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``mep_structure`` (ADR-043): circuits, insulation, sizing, systems, zones, routing
for MEP; trusses, surface reinforcement, covers, connections, the analytical model and loads.

The generic checks (arguments, scripts and their header, annotations, plan notes) run in
``test_m8.py`` on every fragment; these tests cover what is specific to the domain: which tools
read, write or delete, the arguments sent to the add-in, the refusals before sending, the M7
defect fixed in ``create_mep_segment`` and the selftest checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import mode, selftest
from rift_mcp.errors import RiftError
from rift_mcp.m8 import mep_structure
from rift_mcp.registry import get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import typed

FRAGMENT = mep_structure.FRAGMENT
TOOLS = Path(__file__).resolve().parents[3] / "addin" / "src" / "Rift.Scripting" / "Tools"

READS = {
    "get_electrical_settings",
    "get_space_loads",
    "get_routing_preferences",
    "get_mep_sections",
    "get_rebar_details",
    "get_analytical_model",
    "get_structural_settings",
}
DELETES = {"set_mep_insulation", "convert_mep_placeholders", "set_routing_preference"}
OVERWRITES = {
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
