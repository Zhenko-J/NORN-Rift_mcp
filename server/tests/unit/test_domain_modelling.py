# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``modelling`` (ADR-043): stairs, railings, openings, curtain grids, toposolids,
shape editing, extrusion roofs, model lines, reference planes, DirectShapes, walls further, parts
and assemblies. What is proved here: the kinds and risks, what is sent to the add-in, what the MCP
schema refuses before anything is sent, the takeover of rvt-mcp's stairs prompt, the lint rule
and the selftest checks. Behaviour inside Revit is in ``acceptance/modelling.md``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import registry, selftest
from rift_mcp.domains import modelling
from rift_mcp.errors import RiftError
from rift_mcp.lint import lint
from rift_mcp.registry import EXCLUDED, OVERWRITING_WRITES, PROMPTS, get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import typed

REPO = Path(__file__).resolve().parents[3]
from scripts_dir import SCRIPTS  # noqa: E402

FRAGMENT = modelling.FRAGMENT
READS = {"list_stairs", "list_openings", "get_curtain_grid", "get_slab_shape", "list_stacked_walls"}
OVERWRITES = {
    "edit_curtain_grid",
    "edit_toposolid",
    "edit_slab_shape",
    "attach_walls",
    "edit_wall_profile",
}


def _server(addin: FakeAddin) -> Any:
    return build_server(ClientPool(lambda _pid: _client(addin)))


def _answer(addin: FakeAddin, name: str, result: dict[str, Any], run: dict[str, Any]) -> None:
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"tool": name, "result": result, "run": run}})


def test_the_modelling_tools_are_typed_reads_and_writes_of_m8() -> None:
    names = {t.name for t in FRAGMENT.tools}
    assert len(names) == 22
    assert {t.name for t in FRAGMENT.typed} == names
    for t in FRAGMENT.tools:
        assert t.wave == "M8" and t.remote_op == f"tool:{t.name}"
        if t.name in READS:
            assert (t.risk, t.read_only) == ("auto", True), t.name
        else:
            assert (t.risk, t.read_only) == ("never_auto", False), t.name
            assert t.destructive is (t.name in OVERWRITES), t.name
    assert FRAGMENT.overwriting == OVERWRITES
    assert OVERWRITES <= OVERWRITING_WRITES
    assert not FRAGMENT.deletes


def test_every_write_script_has_one_transaction_named_after_it() -> None:
    for t in FRAGMENT.tools:
        text = (SCRIPTS / f"{t.name}.py").read_text(encoding="utf-8")
        if t.name in READS:
            assert "with tx(" not in text, t.name
        else:
            assert text.count("with tx(") == 1 and f'with tx("{t.name}")' in text, t.name


def test_edit_scopes_are_cancelled_in_a_finally() -> None:
    """StairsEditScope and SketchEditScope open outside the transaction: a failure must not leave
    them open (the run's guard tracks transactions and groups, not edit scopes)."""
    scopes = (("create_stairs", "StairsEditScope"), ("edit_wall_profile", "SketchEditScope"))
    for name, scope in scopes:
        text = (SCRIPTS / f"{name}.py").read_text(encoding="utf-8")
        body = text[text.index(f"= {scope}(") :]
        # R12: the scope commits through commit_scope, which raises unless Revit answers Committed.
        assert (
            body.index("try:")
            < body.index("with tx(")
            < body.index(f'commit_scope(scope, pre, "{name}")')
        )
        assert "finally:" in body and "scope.Cancel()" in body.split("finally:", 1)[1]


def test_create_stairs_takes_over_the_rvt_mcp_stairs_prompt() -> None:
    assert "rvt-mcp:revit_stairs" in FRAGMENT.lifts
    assert "rvt-mcp:revit_stairs" not in EXCLUDED
    assert "rvt-mcp:revit_stairs" in get("create_stairs").origin
    stairs = next(p for p in PROMPTS if p.name == "stairs")
    assert stairs.wave == "M8" and "rvt-mcp:revit_stairs" in stairs.origin
    registry.validate()
    registry.validate_surfaces()


def test_what_revit_cannot_do_is_excluded_with_the_reason() -> None:
    for key in (
        "revit-api:create_ramp",
        "revit-api:create_model_text",
        "revit-api:create_building_pad",
    ):
        assert key in EXCLUDED and EXCLUDED[key] == FRAGMENT.excluded[key]
    assert "create_railing" in EXCLUDED["revit-api:create_ramp"]
    assert "create_family" in EXCLUDED["revit-api:create_model_text"]


async def test_create_stairs_sends_its_inputs_as_a_dry_run() -> None:
    addin = FakeAddin()
    _answer(
        addin,
        "create_stairs",
        {"id": 900, "risers": 18, "runs": {"count": 2, "ids": [901, 902], "truncated": False}},
        {"outcome": "rolled_back", "dry_run": True},
    )
    out = await typed.call_typed(
        _client(addin),
        "create_stairs",
        True,
        {
            "expected_document": "SANDBOX house",
            "kind": "l_shape",
            "base_level": "Level 1",
            "top_level": "Level 2",
            "start_mm": [0, 0],
            "riser_count": 18,
            "turn": "right",
            "railings": None,
        },
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "create_stairs"
    assert sent["inputs"] == {
        "kind": "l_shape",
        "base_level": "Level 1",
        "top_level": "Level 2",
        "start_mm": [0, 0],
        "riser_count": 18,
        "turn": "right",
    }
    assert out["dry_run"] is True and out["result"]["risers"] == 18


async def test_a_write_without_its_document_is_refused_before_anything_is_sent() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(
            _client(addin), "create_direct_shape", True, {"shapes": [{"kind": "box"}]}
        )
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED" and addin.calls == []


async def test_the_served_schemas_carry_the_kinds_and_defaults() -> None:
    tools = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    stairs = tools["create_stairs"].inputSchema
    assert set(stairs["required"]) == {"base_level", "top_level", "expected_document"}
    assert stairs["properties"]["kind"]["default"] == "straight"
    assert stairs["properties"]["dry_run"]["default"] is True
    opening = tools["create_opening"].inputSchema
    assert "kind" in opening["required"]
    grid = tools["edit_curtain_grid"].inputSchema
    assert set(grid["required"]) >= {"wall", "operation"}
    assert tools["edit_curtain_grid"].annotations.destructiveHint is True
    assert tools["create_stairs"].annotations.destructiveHint is False
    assert tools["get_curtain_grid"].annotations.readOnlyHint is True
    shape = tools["create_direct_shape"].inputSchema["properties"]
    assert shape["category"]["default"] == "OST_GenericModel"


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("create_stairs", {"kind": "spiral", "base_level": "L1", "top_level": "L2"}),
        ("create_opening", {"kind": "door"}),
        ("edit_curtain_grid", {"wall": 5, "operation": "remove_lines"}),
        ("edit_slab_shape", {"element": 5, "operation": "tilt"}),
        ("attach_walls", {"walls": [1], "target": 2, "location": "middle"}),
    ],
)
async def test_an_unknown_kind_is_refused_before_anything_is_sent(
    tool: str, arguments: dict[str, Any]
) -> None:
    addin = FakeAddin()
    with pytest.raises(ToolError, match="validation error"):
        await _server(addin).call_tool(tool, {**arguments, "expected_document": "P"})
    assert addin.calls == []


async def test_list_openings_sends_its_filters_and_pages() -> None:
    addin = FakeAddin()
    page = {"openings": [], "total": 0, "offset": 0, "limit": 10, "next_offset": None}
    _answer(addin, "list_openings", page, {})
    out = await typed.call_typed(
        _client(addin), "list_openings", False, {"kind": "shaft", "limit": 10}
    )
    assert addin.calls[1]["args"]["inputs"] == {"kind": "shaft", "limit": 10}
    assert "dry_run" not in addin.calls[1]["args"]
    assert out["result"]["total"] == 0


async def test_the_stairs_prompt_names_the_tools_in_order() -> None:
    text = (
        (await _server(FakeAddin()).get_prompt("stairs", {"scope": "the main stair"}))
        .messages[0]
        .content.text
    )
    assert text.startswith("Stairs for the main stair.")
    assert text.index("create_stairs") < text.index("create_railing") < text.index("list_stairs")


def test_the_edit_scope_lint_rule_warns_in_heimdall_and_loki() -> None:
    script = "scope = StairsEditScope(doc, 'x')\nscope.Start(a, b)\n"
    assert "W021" in [f.code for f in lint(script).findings]
    assert "W021" in [f.code for f in lint(script, unrestricted=True).findings]
    assert "W021" not in [f.code for f in lint("x = 1\n").findings]


async def test_the_selftest_reads_pages_and_dry_runs_a_direct_shape_on_a_sandbox() -> None:
    addin = FakeAddin()
    _answer(addin, "list_stairs", {"stairs": [], "total": 2, "next_offset": 1}, {})
    _answer(addin, "list_openings", {"openings": [], "total": 3, "next_offset": None}, {})
    report = selftest.Report()
    ctx = fr.SelftestContext(_client(addin), "PLAN", "1200", sandbox=False, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, FRAGMENT)
    status = {c.name: (c.status, c.detail) for c in report.checks}
    assert status["modelling.list_stairs_page"][0] == "ok"
    assert "2 stairs" in status["modelling.list_stairs_page"][1]
    assert status["modelling.list_openings_page"][0] == "ok"
    assert status["modelling.direct_shape_dry_run"][0] == "skipped"

    addin = FakeAddin()
    _answer(addin, "list_stairs", {"stairs": [], "total": 0, "next_offset": None}, {})
    _answer(addin, "list_openings", {"openings": [], "total": 0, "next_offset": None}, {})
    _answer(
        addin,
        "create_direct_shape",
        {"id": 77, "volume_m3": 1.0},
        {"outcome": "rolled_back", "dry_run": True},
    )
    written = selftest.Report()
    ctx = fr.SelftestContext(
        _client(addin), "SANDBOX plan", "1200", sandbox=True, write=True, keep=False
    )
    await selftest.run_fragment_checks(written, ctx, FRAGMENT)
    assert {c.name: c.status for c in written.checks}["modelling.direct_shape_dry_run"] == "ok"
    sent = addin.calls[-1]["args"]
    assert sent["dry_run"] is True and sent["inputs"]["shapes"][0]["kind"] == "box"
