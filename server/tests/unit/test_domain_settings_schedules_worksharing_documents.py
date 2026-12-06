# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``settings_schedules_worksharing_documents`` (ADR-043): the kinds of its tools, the
inputs they send, the document they name, the agreement Heimdall asks before operations Revit
cannot undo (enable worksharing, central exchanges, save as, print) and not before the others,
the deleting write, its lint rules and its selftest checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_mode import DOC, _client_in
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import lint, selftest
from rift_mcp import mode as m
from rift_mcp.domains import settings_schedules_worksharing_documents as dom
from rift_mcp.errors import RiftError
from rift_mcp.registry import get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import operations, typed

FRAG = dom.FRAGMENT
REPO = Path(__file__).resolve().parents[3]
from scripts_dir import SCRIPTS as TOOLS_DIR  # noqa: E402

READS = {"get_project_standards", "get_worksharing_info"}
AGREEMENT = {
    "enable_worksharing": "workshare.enable",
    "worksharing_operation": "workshare.central",
    "save_document_as": "docfile.saveas",
    "print_sheets": "printing.submit",
}


def _typed_answer(addin: FakeAddin, tool: str, result: dict[str, Any]) -> None:
    addin.answer("lease", LEASE_OK)
    run = {"outcome": "rolled_back", "reason": "dry_run"}
    addin.answer("tool", {"status": "ok", "result": {"tool": tool, "result": result, "run": run}})


def test_the_tools_have_the_kind_they_declare() -> None:
    for t in FRAG.tools:
        spec = get(t.name)
        assert spec.wave == "M8"
        if t.name in READS:
            assert (spec.risk, spec.read_only) == ("auto", True), t.name
        elif t.name in FRAG.ops:
            assert spec.remote_op == f"tool:{FRAG.ops[t.name].op}"
        else:
            assert spec.risk == "never_auto", t.name
            assert (TOOLS_DIR / f"{t.name}.py").is_file(), t.name
    assert FRAG.deletes == {"remove_schedule_field"}
    first = (TOOLS_DIR / "remove_schedule_field.py").read_text(encoding="utf-8").splitlines()[0]
    assert first == "# rift-tool: write deletes"


def test_operations_that_change_a_document_name_it_and_the_others_do_not() -> None:
    for name, op in FRAG.ops.items():
        params = operations.signature(name).parameters
        if op.changes == "none":
            assert "expected_document" not in params, name
        else:
            assert params["expected_document"].default is params["expected_document"].empty
    assert FRAG.agreement_ops == set(AGREEMENT.values())
    assert FRAG.ops["set_active_workset"].changes == "kept"
    assert get("get_file_info").read_only is True


async def test_get_project_standards_sends_its_kind_and_page() -> None:
    addin = FakeAddin()
    page = {"items": [], "total": 0, "next_offset": None, "kind": "units"}
    _typed_answer(addin, "get_project_standards", page)
    await typed.call_typed(
        _client(addin), "get_project_standards", False, {"kind": "units", "limit": 10}
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "get_project_standards"
    assert sent["inputs"] == {"kind": "units", "limit": 10}


async def test_a_page_too_large_is_refused_before_sending() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError):
        await typed.call_typed(
            _client(addin), "get_project_standards", False, {"kind": "units", "limit": 9000}
        )
    assert addin.calls == []


async def test_a_typed_write_needs_its_document_and_sends_a_dry_run() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(
            _client(addin), "transfer_standards", True, {"source": "A", "items": []}
        )
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED" and addin.calls == []
    _typed_answer(addin, "transfer_standards", {"counts": {"copy": 2}})
    items = [{"kind": "view_templates", "names": ["Plan 1:100"]}]
    await typed.call_typed(
        _client(addin),
        "transfer_standards",
        True,
        {
            "source": "Standards",
            "items": items,
            "duplicates": "rename",
            "dry_run": True,
            "expected_document": "Project",
        },
    )
    sent = addin.calls[1]["args"]
    assert sent["dry_run"] is True
    assert sent["inputs"] == {"source": "Standards", "items": items, "duplicates": "rename"}


async def test_schema_of_a_write_as_served() -> None:
    server = build_server(ClientPool(lambda _pid: _client(FakeAddin())))
    tools = {t.name: t for t in await server.list_tools()}
    schema = tools["create_special_schedule"].inputSchema
    assert schema["properties"]["kind"]["enum"] == [
        "key",
        "material_takeoff",
        "sheet_list",
        "view_list",
        "note_block",
        "keynote_legend",
        "revision_schedule",
    ]
    assert "expected_document" in schema["required"]
    assert tools["remove_schedule_field"].annotations.destructiveHint is True
    assert tools["get_project_standards"].annotations.readOnlyHint is True
    assert tools["enable_worksharing"].annotations.destructiveHint is True


@pytest.mark.parametrize(("tool", "op"), sorted(AGREEMENT.items()))
async def test_irreversible_operations_ask_in_heimdall_not_in_loki(tool: str, op: str) -> None:
    args = {"name": op, "inputs": {"operation": "sync"}, "timeout_s": 60}
    for mode, code in ((m.HEIMDALL, "CONFIRM_IN_CHAT"), (m.LOKI, None)):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        addin.answer("tool", {"status": "ok", "result": {"done": "ok"}})
        client = _client_in(addin, mode)
        if code:
            with pytest.raises(RiftError) as exc:
                await client.call("tool", args, expected_document=DOC)
            assert exc.value.code == code
            assert "tool" not in [c["op"] for c in addin.calls]
        else:
            out = await client.call("tool", args, expected_document=DOC)
            assert out["result"] == {"done": "ok"}


async def test_set_active_workset_is_kept_without_dry_run_nor_question() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"active_workset": "Interiors"}})
    client = _client_in(addin, m.HEIMDALL)
    args = {"name": "workshare.active", "inputs": {"workset": "Interiors"}, "timeout_s": 60}
    out = await client.call("tool", args, expected_document=DOC)
    assert out["result"]["active_workset"] == "Interiors"


async def test_worksharing_operation_sends_its_options() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await operations.call_op(_client(addin), "worksharing_operation", {"operation": "sync"})
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED" and addin.calls == []
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"done": "sync"}})
    await operations.call_op(
        _client(addin),
        "worksharing_operation",
        {
            "operation": "sync",
            "comment": "levels",
            "compact": True,
            "relinquish": {"view_worksets": False},
            "expected_document": "Project",
        },
    )
    assert addin.calls[1]["args"] == {
        "name": "workshare.central",
        "timeout_s": 1800,
        "inputs": {
            "operation": "sync",
            "comment": "levels",
            "compact": True,
            "relinquish": {"view_worksets": False},
        },
    }


async def test_reading_a_file_header_names_no_document(tmp_path: Path) -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"saved_in": "2024"}})
    # Integration: the server checks the path first (it must exist).
    model = tmp_path / "a.rvt"
    model.write_bytes(b"")
    out = await operations.call_op(
        _client(addin), "get_file_info", {"path": str(model), "worksets": True}
    )
    assert out["result"] == {"saved_in": "2024"}
    assert addin.calls[1]["args"]["name"] == "docfile.info"


def test_lint_flags_worksharing_and_printing_members_in_scripts() -> None:
    report = lint.lint("doc.EnableWorksharing('A', 'B')\ndoc.PrintManager.SubmitPrint()\n")
    codes = {f.code for f in report.findings}
    assert {"E060", "W061"} <= codes
    loki = lint.lint("doc.ReloadLatest(ReloadLatestOptions())\n", unrestricted=True)
    assert "E060" not in {f.code for f in loki.findings}


def test_every_script_reads_its_arguments_documented_in_the_fragment() -> None:
    for name in FRAG.args:
        text = (TOOLS_DIR / f"{name}.py").read_text(encoding="utf-8")
        assert "System.IO" not in text and "open(" not in text, name
        for arg_name, *_ in FRAG.args[name]:
            if arg_name in ("limit", "offset"):
                continue
            assert f'"{arg_name}"' in text, f"{name}: {arg_name} is never read"


async def test_the_selftest_checks_read_units_and_worksharing_state() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    units = {
        "items": [{"id": 0, "unit": "mm"}],
        "total": 1,
        "kind": "units",
        "decimal_symbol": "Dot",
    }
    state = {"elements": [], "total": 0, "workshared": False}
    addin.answer(
        "tool",
        {"status": "ok", "result": {"tool": "get_project_standards", "result": units, "run": {}}},
        {"status": "ok", "result": {"tool": "get_worksharing_info", "result": state, "run": {}}},
    )
    report = selftest.Report()
    ctx = fr.SelftestContext(_client(addin), "PLAN", "1200", sandbox=False, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, FRAG)
    status = {c.name: (c.status, c.detail) for c in report.checks}
    prefix = "settings_schedules_worksharing_documents."
    assert status[prefix + "project_units"][0] == "ok"
    assert status[prefix + "worksharing_state"] == ("ok", "not workshared")
