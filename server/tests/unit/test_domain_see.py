# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``see`` (ADR-043): capture_view answers an MCP image, get_dialog is a fixed read,
answer_dialog goes through the agreement path of Heimdall and runs at once in Loki, and the prompt
visual_check is served."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import mode, selftest
from rift_mcp.domains import see
from rift_mcp.errors import RiftError
from rift_mcp.registry import FIXED_READ_OPS, get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import operations

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 20
CAPTURED = {
    "png_base64": base64.b64encode(PNG).decode(),
    "mime": "image/png",
    "width": 1568,
    "height": 1100,
    "bytes": len(PNG),
    "max_px": 1568,
    "downscaled": False,
    "view": {"id": 311, "name": "Level 1", "type": "FloorPlan"},
    "region": None,
    "model_changed": False,
}
DIALOG = {
    "open": True,
    "title": "Warning",
    "kind": "message",
    "message": "Elements overlap.",
    "buttons": [{"text": "OK", "enabled": True, "answerable": True}],
    "dialog_key": "key-read-first",
}


def _tool_answer(addin: FakeAddin, result: dict[str, Any]) -> None:
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": result})


def _modes(addin_client: Any, chosen: str) -> mode.ModeState:
    state = mode.ModeState()
    state.choose(chosen, "chat")
    addin_client.modes = state
    return state


def test_the_three_tools_and_their_kinds() -> None:
    capture = get("capture_view")
    assert (capture.wave, capture.remote_op) == ("M8", "server.capture_view")
    assert capture.read_only and capture.toolset == "ui"
    read = get("get_dialog")
    assert (read.risk, read.read_only, read.remote_op) == ("auto", True, "tool:dialog.read")
    assert "tool:dialog.read" in FIXED_READ_OPS
    answer = get("answer_dialog")
    assert (answer.risk, answer.destructive) == ("never_auto", True)
    assert "dialog.answer" in mode.DOCUMENT_AGREEMENT
    assert "answer_dialog" in operations.DOCUMENT_REQUIRED


async def test_capture_view_sends_its_inputs_and_answers_an_image() -> None:
    addin = FakeAddin()
    _tool_answer(addin, CAPTURED)
    out = await see._capture_view(_client(addin), view="Level 1", elements=[5, 6], margin_mm=800)
    image, meta = out
    assert image.data == PNG
    assert meta["width"] == 1568 and meta["model_changed"] is False
    assert "png_base64" not in meta
    sent = addin.calls[1]["args"]
    assert sent["name"] == "capture.view"
    assert sent["inputs"] == {
        "max_px": 1568,
        "view": "Level 1",
        "elements": [5, 6],
        "margin_mm": 800,
    }
    assert "dry_run" not in sent


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_px": 4096}, "max_px"),
        ({"max_px": 64}, "max_px"),
        ({"region_mm": [[0, 0], [1, 1]], "elements": [1]}, "not both"),
        ({"region_mm": [[0, 0]]}, "two opposite corners"),
        ({"region_mm": [[0], [1, 2]]}, "two opposite corners"),
        ({"elements": list(range(501))}, "1-500"),
        ({"margin_mm": -1}, "zero or more"),
    ],
)
async def test_capture_view_refuses_before_anything_is_sent(
    kwargs: dict[str, Any], message: str
) -> None:
    addin = FakeAddin()
    with pytest.raises(ValueError, match=message):
        await see._capture_view(_client(addin), **kwargs)
    assert addin.calls == []


async def test_capture_view_refuses_an_answer_that_is_not_a_png() -> None:
    addin = FakeAddin()
    _tool_answer(addin, {**CAPTURED, "png_base64": base64.b64encode(b"GIF89a").decode()})
    with pytest.raises(RiftError) as exc:
        await see._capture_view(_client(addin))
    assert exc.value.code == "EXPORT_FAILED"


async def test_capture_view_is_served_as_an_mcp_image() -> None:
    addin = FakeAddin()
    _tool_answer(addin, CAPTURED)
    server = build_server(ClientPool(lambda _pid: _client(addin)))
    tool = {t.name: t for t in await server.list_tools()}["capture_view"]
    props = tool.inputSchema["properties"]
    assert props["max_px"]["default"] == 1568
    assert {"view", "region_mm", "elements", "margin_mm", "expected_document", "pid"} <= set(props)
    assert tool.annotations.readOnlyHint is True
    result = await server.call_tool("capture_view", {"view": 311})
    items = result if isinstance(result, list) else result[0]
    assert items[0].type == "image" and items[0].mimeType == "image/png"
    assert base64.b64decode(items[0].data) == PNG
    assert json.loads(items[1].text)["view"]["name"] == "Level 1"


async def test_capture_view_errors_come_back_as_answers() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {"status": "refused", "error": {"code": "BAD_REQUEST", "message": "view 'X' not found"}},
    )
    server = build_server(ClientPool(lambda _pid: _client(addin)))
    result = await server.call_tool("capture_view", {"view": "X"})
    items = result if isinstance(result, list) else result[0]
    assert json.loads(items[0].text)["error"]["code"] == "BAD_REQUEST"


async def test_a_view_that_does_not_resolve_comes_back_with_its_candidates() -> None:
    """Refusal kinds (PROTOCOL.md): the add-in says why in the details, the server passes it on."""
    close = [{"id": 311, "name": "Level 1", "type": "FloorPlan"}]
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "refused",
            "error": {"code": "BAD_REQUEST", "message": "view or sheet 'Level1' not found"},
            "result": {"kind": "not_found", "candidates": close},
        },
    )
    server = build_server(ClientPool(lambda _pid: _client(addin)))
    result = await server.call_tool("capture_view", {"view": "Level1"})
    items = result if isinstance(result, list) else result[0]
    error = json.loads(items[0].text)["error"]
    assert error["code"] == "BAD_REQUEST"
    assert error["details"] == {"kind": "not_found", "candidates": close}


async def test_a_typed_tool_that_refuses_says_why_beside_its_sentence() -> None:
    tied = [
        {"id": 101, "name": "Level 1", "type": "FloorPlan"},
        {"id": 102, "name": "Level 1", "type": "CeilingPlan"},
    ]
    sentence = "ValueError: view 'Level 1' is ambiguous (2 elements share the name; pass the id)"
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "error",
            "error": {"code": "SCRIPT_ERROR", "message": "ValueError at line 12"},
            "result": {
                "outcome": "error",
                "reason": "script_error",
                "error": {"type": "ValueError", "message": sentence, "line": 12},
                "kind": "ambiguous",
                "candidates": tied,
            },
        },
    )
    server = build_server(ClientPool(lambda _pid: _client(addin)))
    result = await server.call_tool("get_view_settings", {"views": ["Level 1"]})
    items = result if isinstance(result, list) else result[0]
    error = json.loads(items[0].text)["error"]
    assert error["code"] == "SCRIPT_ERROR" and error["message"].startswith(sentence)
    assert error["details"]["kind"] == "ambiguous"
    assert error["details"]["candidates"] == tied


async def test_get_dialog_reads_without_a_document() -> None:
    addin = FakeAddin()
    _tool_answer(addin, DIALOG)
    out = await operations.call_op(_client(addin), "get_dialog", {})
    assert out["result"]["dialog_key"] == "key-read-first"
    body = addin.calls[1]
    assert body["args"]["name"] == "dialog.read"
    assert "expected_document" not in body
    assert "expected_document" not in operations.signature("get_dialog").parameters


async def test_answer_dialog_needs_the_document() -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await operations.call_op(
            _client(addin), "answer_dialog", {"button": "OK", "dialog_key": "k"}
        )
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED"
    assert addin.calls == []


async def test_answer_dialog_asks_the_user_first_in_heimdall() -> None:
    addin = FakeAddin()
    client = _client(addin)
    state = _modes(client, mode.HEIMDALL)
    kwargs = {"button": "OK", "dialog_key": "key-read-first", "expected_document": "Tower"}
    with pytest.raises(RiftError) as exc:
        await operations.call_op(client, "answer_dialog", kwargs)
    assert exc.value.code == "CONFIRM_IN_CHAT"
    assert addin.calls == []
    state.confirm(exc.value.details["token"])
    _tool_answer(addin, {"answered": True, "button": "OK", "closed": True})
    out = await operations.call_op(client, "answer_dialog", kwargs)
    assert out["result"]["answered"] is True
    sent = addin.calls[1]
    assert sent["args"]["name"] == "dialog.answer"
    assert sent["args"]["inputs"] == {"button": "OK", "dialog_key": "key-read-first"}
    assert sent["expected_document"] == {"title": "Tower"}
    assert "dry_run" not in sent["args"]


async def test_the_agreement_binds_the_button() -> None:
    addin = FakeAddin()
    client = _client(addin)
    state = _modes(client, mode.HEIMDALL)
    with pytest.raises(RiftError) as exc:
        await operations.call_op(
            client,
            "answer_dialog",
            {"button": "OK", "dialog_key": "k", "expected_document": "Tower"},
        )
    state.confirm(exc.value.details["token"])
    with pytest.raises(RiftError) as other:
        await operations.call_op(
            client,
            "answer_dialog",
            {"button": "Delete Element(s)", "dialog_key": "k", "expected_document": "Tower"},
        )
    assert other.value.code == "CONFIRM_IN_CHAT"
    assert addin.calls == []


async def test_answer_dialog_runs_at_once_in_loki() -> None:
    addin = FakeAddin()
    client = _client(addin)
    _modes(client, mode.LOKI)
    _tool_answer(addin, {"answered": True, "button": "Cancel", "closed": True})
    out = await operations.call_op(
        client,
        "answer_dialog",
        {"button": "Cancel", "dialog_key": "k", "expected_document": "Tower"},
    )
    assert out["result"]["button"] == "Cancel"


async def test_visual_check_prompt_is_served() -> None:
    server = build_server(ClientPool(lambda _pid: _client(FakeAddin())))
    message = (await server.get_prompt("visual_check", {"scope": "the new walls"})).messages[0]
    text = message.content.text
    assert text.startswith("Verify a change in Revit by looking at it: the new walls.")
    for step in ("capture_view BEFORE", "dry run", "capture_view AFTER", "Compare", "Report"):
        assert step in text


async def test_the_see_selftest_checks_capture_and_read_the_dialog() -> None:
    addin = FakeAddin()
    _tool_answer(addin, CAPTURED)
    addin.answer("tool", {"status": "ok", "result": {"open": False, "reason": "no modal dialog"}})
    report = selftest.Report()
    ctx = fr.SelftestContext(_client(addin), "PLAN", "1200", sandbox=False, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, see.FRAGMENT)
    statuses = {c.name: (c.status, c.detail) for c in report.checks}
    assert statuses["see.capture_active_view"][0] == "ok"
    assert "1568x1100" in statuses["see.capture_active_view"][1]
    assert statuses["see.dialog_read"] == ("ok", "no dialog")
    assert addin.calls[1]["args"]["inputs"] == {"max_px": 256}
