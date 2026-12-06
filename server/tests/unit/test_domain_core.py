# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``core`` (ADR-043): ``list_scope_boxes``, the example every domain copies.

Pattern of a domain test file: the fragment's own tools only; the generic checks (arguments,
script, annotations, plan notes) are in ``test_fragments.py`` and run on every fragment already."""

from __future__ import annotations

from typing import Any

from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import selftest
from rift_mcp.domains import core
from rift_mcp.registry import get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import typed

PAGE = {
    "scope_boxes": [
        {
            "id": 101,
            "name": "SB North",
            "min_mm": [0.0, 0.0, -1000.0],
            "max_mm": [20000.0, 12000.0, 9000.0],
            "size_mm": [20000.0, 12000.0, 10000.0],
            "rotation_deg": 0.0,
            "rotated": False,
        }
    ],
    "total": 2,
    "offset": 0,
    "limit": 1,
    "returned": 1,
    "truncated": True,
    "next_offset": 1,
    "order": "name",
    "include_users": False,
}


def _answer(addin: FakeAddin, result: dict[str, Any]) -> None:
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "ok",
            "result": {"tool": "list_scope_boxes", "result": result, "run": {"outcome": "ok"}},
        },
    )


def test_list_scope_boxes_is_a_fixed_read_of_the_m8_wave() -> None:
    spec = get("list_scope_boxes")
    assert (spec.wave, spec.risk, spec.read_only, spec.idempotent) == ("M8", "auto", True, True)
    assert spec.remote_op == "tool:list_scope_boxes"
    assert [a[0] for a in typed.ARGS["list_scope_boxes"]] == [
        "name",
        "include_users",
        "limit",
        "offset",
    ]


async def test_list_scope_boxes_sends_its_inputs_and_returns_one_page() -> None:
    addin = FakeAddin()
    _answer(addin, PAGE)
    out = await typed.call_typed(
        _client(addin), "list_scope_boxes", False, {"name": "SB", "limit": 1, "offset": 0}
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "list_scope_boxes"
    assert sent["inputs"] == {"name": "SB", "limit": 1, "offset": 0}
    assert "dry_run" not in sent
    assert out["result"]["next_offset"] == 1 and out["result"]["total"] == 2


async def test_list_scope_boxes_schema_as_served() -> None:
    server = build_server(ClientPool(lambda _pid: _client(FakeAddin())))
    tool = {t.name: t for t in await server.list_tools()}["list_scope_boxes"]
    props = tool.inputSchema["properties"]
    assert props["limit"]["default"] == 500 and props["include_users"]["default"] is False
    assert tool.inputSchema.get("required", []) == []
    assert tool.annotations.readOnlyHint is True


async def test_the_core_selftest_check_reads_one_page() -> None:
    addin = FakeAddin()
    _answer(addin, PAGE)
    report = selftest.Report()
    ctx = fr.SelftestContext(_client(addin), "PLAN", "1200", sandbox=False, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, core.FRAGMENT)
    [check] = report.checks
    assert (check.name, check.status) == ("core.list_scope_boxes_page", "ok")
    assert "2 scope box(es)" in check.detail
