# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``editing_annotation_views`` (ADR-043): its tools are declared as reads or writes
of the right kind, their arguments reach the add-in as given, writes need the document and are
dry runs by default, reads are paged, and every tool has its script and a point to check in
Revit. The generic checks (script header, annotations, plan notes) are in ``test_fragments.py``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import registry
from rift_mcp.domains import editing_annotation_views as eav
from rift_mcp.errors import RiftError
from rift_mcp.registry import get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import typed

REPO = Path(__file__).resolve().parents[3]
from scripts_dir import SCRIPTS as TOOLS_DIR  # noqa: E402

FRAG = eav.FRAGMENT
READS = {"get_datum_extents", "list_annotations", "list_color_fill_schemes", "get_view_settings"}
CREATES = {
    "array_elements",
    "copy_elements_between",
    "create_spot_dimension",
    "create_revision_cloud",
    "place_line_based_detail",
    "create_keynote_legend",
    "duplicate_views",
}
NAMES = [t.name for t in FRAG.tools]


def _answer(addin: FakeAddin, name: str, result: dict[str, Any]) -> None:
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {"status": "ok", "result": {"tool": name, "result": result, "run": {"outcome": "ok"}}},
    )


def test_the_fragment_declares_its_twenty_five_tools() -> None:
    assert len(NAMES) == 25 and len(set(NAMES)) == 25
    assert FRAG.deletes == frozenset()
    assert set(FRAG.args) == set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_each_tool_is_a_typed_read_or_write_of_wave_m8(name: str) -> None:
    spec = get(name)
    assert spec.wave == "M8" and spec.remote_op == f"tool:{name}"
    if name in READS:
        assert (spec.risk, spec.read_only, spec.destructive) == ("auto", True, False)
        assert [a[0] for a in typed.ARGS[name]][-2:] == ["limit", "offset"] or name == (
            "get_view_settings"
        )
    else:
        assert (spec.risk, spec.read_only) == ("never_auto", False)
        # a write that only creates is not destructive; one that changes existing state is
        assert spec.destructive is (name not in CREATES)
        assert (name in registry.OVERWRITING_WRITES) is (name not in CREATES)


@pytest.mark.parametrize("name", NAMES)
def test_each_tool_has_its_script_with_the_right_header(name: str) -> None:
    script = TOOLS_DIR / f"{name}.py"
    head = script.read_text(encoding="utf-8").split("\n", 1)[0].strip()
    assert head == ("# rift-tool: read" if name in READS else "# rift-tool: write")


@pytest.mark.parametrize("name", sorted(set(NAMES) - READS))
async def test_each_write_refuses_without_the_document_before_anything_is_sent(name: str) -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(_client(addin), name, True, {})
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED" and addin.calls == []


def test_every_tool_has_a_point_to_check_in_revit() -> None:
    notes = " ".join(FRAG.to_check_in_revit)
    for name in NAMES:
        assert name in notes, name


async def test_reshape_elements_sends_its_inputs_as_a_dry_run() -> None:
    addin = FakeAddin()
    _answer(addin, "reshape_elements", {"operation": "split", "created": {"count": 2}})
    await typed.call_typed(
        _client(addin),
        "reshape_elements",
        True,
        {
            "operation": "split",
            "element_ids": [101],
            "at_mm": [[1000.0, 0.0, 0.0], [2000.0, 0.0, 0.0]],
            "expected_document": "PLAN",
            "dry_run": True,
        },
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "reshape_elements" and sent["dry_run"] is True
    assert sent["inputs"] == {
        "operation": "split",
        "element_ids": [101],
        "at_mm": [[1000.0, 0.0, 0.0], [2000.0, 0.0, 0.0]],
    }


async def test_set_plan_view_range_passes_the_planes_through() -> None:
    addin = FakeAddin()
    _answer(addin, "set_plan_view_range", {"views": [], "changed": ["cut", "depth"]})
    cut = {"offset_mm": 1500.0}
    depth = {"level": "below", "offset_mm": 0.0}
    await typed.call_typed(
        _client(addin),
        "set_plan_view_range",
        True,
        {"views": ["Level 1"], "cut": cut, "depth": depth, "expected_document": "PLAN"},
    )
    inputs = addin.calls[1]["args"]["inputs"]
    assert inputs == {"views": ["Level 1"], "cut": cut, "depth": depth}


async def test_list_annotations_answers_one_page() -> None:
    addin = FakeAddin()
    page = {"annotations": [], "total": 0, "next_offset": None}
    _answer(addin, "list_annotations", page)
    out = await typed.call_typed(
        _client(addin), "list_annotations", False, {"kinds": ["tag"], "limit": 10}
    )
    assert addin.calls[1]["args"]["inputs"] == {"kinds": ["tag"], "limit": 10}
    assert out["result"]["total"] == 0


@pytest.mark.parametrize("name", sorted(READS - {"get_view_settings"}))
async def test_a_page_too_large_is_refused_before_anything_is_sent(name: str) -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(_client(addin), name, False, {"limit": 100000})
    assert exc.value.code == "BAD_REQUEST" and addin.calls == []


async def test_schemas_as_served() -> None:
    server = build_server(ClientPool(lambda _pid: _client(FakeAddin())))
    tools = {t.name: t for t in await server.list_tools()}
    reshape = tools["reshape_elements"].inputSchema
    assert set(reshape["required"]) >= {"operation", "element_ids", "expected_document"}
    assert reshape["properties"]["copy"]["default"] is True
    assert reshape["properties"]["dry_run"]["default"] is True
    spot = tools["create_spot_dimension"].inputSchema["properties"]
    assert spot["kind"]["default"] == "elevation"
    assert tools["get_view_settings"].annotations.readOnlyHint is True
    assert tools["set_3d_view"].annotations.destructiveHint is True
    assert tools["duplicate_views"].annotations.destructiveHint is False


def test_refusals_name_the_way_when_revit_cannot() -> None:
    def body(name: str) -> str:
        return (TOOLS_DIR / f"{name}.py").read_text(encoding="utf-8")

    assert "cannot create a spot slope" in body("create_spot_dimension")
    # a spot on a family instance takes the references of the symbol geometry, not of its copy
    spot = body("create_spot_dimension")
    assert "GetSymbolGeometry()" in spot and "GetInstanceGeometry()" not in spot
    assert "t.Inverse.OfPoint(p)" in spot and "t.OfPoint(r.XYZPoint)" in spot
    assert "place_family_instance" in body("place_line_based_detail")
    assert "repeating detail" in body("place_line_based_detail")
    assert "delete_elements" in body("set_sheet_titleblock")
    assert "BreakCurve" in body("reshape_elements")
    assert "hide_elements" in body("set_temporary_view_mode")
