# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``autocad`` (ADR-043, ADR-044): AutoCAD's guarded writes. Every tool is AutoCAD's
only; writes are dry runs by default and name their drawing; deleting, closing and external
references ask in Heimdall; the lint refuses the AutoCAD calls that escape the run's transaction."""

from __future__ import annotations

from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import lint, mode, selftest
from rift_mcp.domains import autocad
from rift_mcp.errors import RiftError
from rift_mcp.mode import ModeState
from rift_mcp.registry import get
from rift_mcp.tools import operations, typed

F = autocad.FRAGMENT
READS = {
    "acad_get_entities",
    "acad_find_text",
    "acad_list_styles",
    "acad_get_selection",
    "acad_get_extents",
}
OPS = {
    "acad_edit_xrefs",
    "acad_open_drawing",
    "acad_save_drawing",
    "acad_close_drawing",
    "acad_export_pdf",
}


def test_every_tool_is_autocads_and_of_wave_m8() -> None:
    names = {t.name for t in F.tools}
    assert len(names) == 20 and READS <= names and OPS <= names
    for t in F.tools:
        spec = get(t.name)
        assert spec.name.startswith("acad_") and spec.hosts == ("autocad",), t.name
        assert spec.wave == "M8", t.name
    for name in READS:
        assert (get(name).risk, get(name).read_only) == ("auto", True)
    for t in F.typed:
        if t.name not in READS:
            assert t.risk == "never_auto" and not t.read_only, t.name


def test_deleting_writes_and_operations_follow_heimdall() -> None:
    assert {"acad_erase_entities", "acad_purge"} <= mode.DELETES
    assert "acaddoc.close" in mode.DOCUMENT_AGREEMENT
    assert "acadxref.edit" in mode.DOCUMENT_AGREEMENT
    assert "acaddoc.save" in mode.DOCUMENT_CHANGES and "acaddoc.save" not in mode.DOCUMENT_AGREEMENT
    assert "acaddoc.open" not in mode.DOCUMENT_CHANGES
    assert "acadplot.export" not in mode.DOCUMENT_CHANGES
    # Names of their own: a call that reached Revit would be refused there, never save a model.
    assert not {o.op for o in F.ops.values()} & {"document.open", "document.save", "document.close"}
    for name in ("acad_save_drawing", "acad_close_drawing", "acad_edit_xrefs"):
        assert name in operations.DOCUMENT_REQUIRED
    assert "acad_export_pdf" in operations.DOCUMENT_OPTIONAL


def _tool_answer(addin: FakeAddin, name: str, result: Any, run: dict[str, Any]) -> None:
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"tool": name, "result": result, "run": run}})


async def test_a_write_needs_its_drawing_and_is_a_dry_run_by_default() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(_client(addin), "acad_edit_layers", True, {"operation": "create"})
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED" and addin.calls == []
    receipt = {
        "added": 1,
        "modified": 0,
        "deleted": 0,
        "by_category": {"LAYER": {"added": 1}},
        "by_layer": {"(no layer)": {"added": 1}},
        "samples": [{"handle": "2A", "kind": "added"}],
    }
    _tool_answer(
        addin,
        "acad_edit_layers",
        {"count": 1},
        {"outcome": "rolled_back", "reason": "dry_run", "dry_run": True, "changes": receipt},
    )
    out = await typed.call_typed(
        _client(addin),
        "acad_edit_layers",
        True,
        {
            "operation": "create",
            "items": [{"name": "A-NEW"}],
            "expected_document": "C:/d/plan.dwg",
            "dry_run": True,
        },
    )
    sent = addin.calls[1]
    assert sent["args"]["name"] == "acad_edit_layers" and sent["args"]["dry_run"] is True
    assert sent["args"]["inputs"] == {"operation": "create", "items": [{"name": "A-NEW"}]}
    assert sent["expected_document"] == {"path": "C:/d/plan.dwg"}
    assert out["changes"]["by_layer"] and out["reason"] == "dry_run"


async def test_heimdall_keeps_an_erase_only_after_its_dry_run_and_the_users_yes() -> None:
    addin = FakeAddin()
    client = _client(addin)
    client.modes = ModeState(mode="heimdall")
    args = {"handles": ["2A"], "expected_document": "plan.dwg"}
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(client, "acad_erase_entities", True, {**args, "dry_run": False})
    assert exc.value.code == "DRY_RUN_FIRST"
    _tool_answer(
        addin,
        "acad_erase_entities",
        {"count": 1},
        {"outcome": "rolled_back", "reason": "dry_run", "changes": {"deleted": 1}},
    )
    await typed.call_typed(client, "acad_erase_entities", True, {**args, "dry_run": True})
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(client, "acad_erase_entities", True, {**args, "dry_run": False})
    assert exc.value.code == "CONFIRM_IN_CHAT"


async def test_closing_a_drawing_asks_in_heimdall_and_names_its_drawing() -> None:
    addin = FakeAddin()
    client = _client(addin)
    client.modes = ModeState(mode="heimdall")
    with pytest.raises(RiftError) as exc:
        await operations.call_op(client, "acad_close_drawing", {"save": False})
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED"
    with pytest.raises(RiftError) as exc:
        await operations.call_op(
            client, "acad_close_drawing", {"save": False, "expected_document": "plan.dwg"}
        )
    assert exc.value.code == "CONFIRM_IN_CHAT"
    assert [c["op"] for c in addin.calls if c["op"] == "tool"] == []


async def test_saving_and_plotting_send_their_inputs() -> None:
    addin = FakeAddin()
    client = _client(addin)
    client.modes = ModeState(mode="loki")
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"done": "saved"}})
    out = await operations.call_op(client, "acad_save_drawing", {"expected_document": "plan.dwg"})
    assert out["ok"] and addin.calls[-1]["args"]["name"] == "acaddoc.save"
    addin.answer("tool", {"status": "ok", "result": {"files": []}})
    await operations.call_op(
        client, "acad_export_pdf", {"folder": "C:\\out", "layouts": ["A1"], "format": "pdf"}
    )
    sent = addin.calls[-1]["args"]
    assert sent["name"] == "acadplot.export"
    assert sent["inputs"] == {"folder": "C:\\out", "layouts": ["A1"], "format": "pdf"}
    with pytest.raises(RiftError) as exc:
        await operations.call_op(client, "acad_export_pdf", {"folder": "relative"})
    assert exc.value.code == "BAD_REQUEST"


@pytest.mark.parametrize(
    ("code", "line"),
    [
        ("E070", "doc.SendStringToExecute('_LINE ', True, False, False)"),
        ("E071", "db.ReloadXrefs(ids)"),
        ("E072", "t = db.TransactionManager.StartOpenCloseTransaction()"),
        ("E073", "d = Acad.Application.DocumentManager"),
        ("E074", "e = PlotFactory.CreatePublishEngine()"),
    ],
)
def test_lint_refuses_the_calls_that_escape_the_run(code: str, line: str) -> None:
    report = lint.lint(line + "\n")
    assert code in [f.code for f in report.errors]
    assert code not in [f.code for f in lint.lint(line + "\n", unrestricted=True).errors]


def test_lint_leaves_ordinary_autocad_and_revit_scripts_alone() -> None:
    script = (
        "t = db.TransactionManager.TopTransaction\n"
        "ms = t.GetObject(db.BlockTableId, OpenMode.ForRead)\n"
        "walls = FilteredElementCollector(doc).OfClass(Wall).ToElements()\n"
        "result = len(walls)\n"
    )
    assert [f.code for f in lint.lint(script).errors if f.code.startswith("E07")] == []


async def test_the_selftest_check_skips_outside_autocad() -> None:
    report = selftest.Report()
    ctx = fr.SelftestContext(
        client=_client(FakeAddin()), title="t", stamp="s", sandbox=True, write=False, keep=False
    )
    await selftest.run_fragment_checks(report, ctx, F)
    assert any("autocad.acad_reads" in str(c) for c in report.to_dict()["checks"])
