# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""ADR-041 (family authoring) on the server: the family tools' schemas and declared write paths,
``writes`` on run_modify, the lint's view of SaveAs/Close, and Heimdall's agreement before an
overwrite announced by a dry run."""

from __future__ import annotations

from typing import Any

import pytest
from test_mode import DOC, _client_in, _dry, _kept
from test_tools import COMPILE_OK, LEASE_OK, FakeAddin, _client

from rift_mcp import mode as m
from rift_mcp.errors import RiftError
from rift_mcp.lint import lint
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import run_modify as rm
from rift_mcp.tools import typed

LIB = "\\".join(("C:", "lib"))


def _create(dry_run: bool, **inputs: Any) -> dict[str, Any]:
    return {
        "name": "create_family",
        "inputs": inputs,
        "dry_run": dry_run,
        "policy": "auto",
        "timeout_s": 60,
    }


def _server(addin: FakeAddin) -> Any:
    return build_server(ClientPool(lambda _pid: _client(addin)))


# -- schemas -----------------------------------------------------------------------------------


async def test_the_family_tools_are_registered_with_their_arguments() -> None:
    tools = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    assert tools["list_family_templates"].annotations.readOnlyHint is True
    for name in ("create_family", "edit_family", "set_type_layers"):
        assert tools[name].annotations.readOnlyHint is False, name
        assert tools[name].annotations.destructiveHint is False, name
        assert tools[name].inputSchema["properties"]["dry_run"]["default"] is True, name
    create = tools["create_family"].inputSchema
    assert set(create["required"]) == {"template", "name", "expected_document"}
    assert create["properties"]["load"]["default"] is True
    assert create["properties"]["flex"]["default"] is True
    assert set(tools["set_type_layers"].inputSchema["required"]) == {
        "type",
        "layers",
        "expected_document",
    }
    assert "writes" in tools["run_modify"].inputSchema["properties"]
    assert "save_as" in tools["save_document"].inputSchema["properties"]
    assert "background" in tools["open_document"].inputSchema["properties"]


# -- declared write paths ------------------------------------------------------------------------


def test_save_to_as_a_folder_or_a_file_becomes_the_declared_write_path() -> None:
    assert typed.family_writes("create_family", {"name": "Table", "save_to": LIB}) == [
        LIB + "\\Table.rfa"
    ]
    assert typed.family_writes("create_family", {"name": "T", "save_to": LIB + "\\x.rfa"}) == [
        LIB + "\\x.rfa"
    ]
    assert typed.family_writes("edit_family", {"family": "Chair", "save_to": LIB + "\\"}) == [
        LIB + "\\Chair.rfa"
    ]
    # Rewriting the .rfa of the library itself: only with overwrite.
    path = LIB + "\\Chair.rfa"
    assert typed.family_writes("edit_family", {"path": path}) == []
    assert typed.family_writes("edit_family", {"path": path, "overwrite": True}) == [path]
    assert typed.family_writes(
        "edit_family", {"path": path, "overwrite": True, "save_to": LIB}
    ) == [LIB + "\\Chair.rfa"]
    assert typed.family_writes("create_family", {"name": "T"}) == []


def test_a_relative_save_to_is_refused_before_anything_is_sent() -> None:
    with pytest.raises(RiftError) as exc:
        typed.family_writes("create_family", {"name": "T", "save_to": "families"})
    assert exc.value.code == "BAD_REQUEST"


async def test_create_family_sends_writes_beside_the_inputs() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {"status": "ok", "result": {"tool": "create_family", "result": {}, "run": {}}},
    )
    await typed.call_typed(
        _client(addin),
        "create_family",
        True,
        {"template": "Metric Furniture", "name": "Table", "save_to": LIB, "expected_document": "P"},
    )
    call = addin.calls[1]
    assert call["args"]["writes"] == [LIB + "\\Table.rfa"]
    assert call["args"]["inputs"]["save_to"] == LIB


@pytest.mark.parametrize("name", ["create_family", "edit_family"])
async def test_r1_batch_refuses_the_family_tools_before_anything_is_sent(name: str) -> None:
    # Field-delivery audit R1: their body is the assistant's code; inside batch it would lose the
    # Heimdall policy (and its declared write paths). The add-in refuses it too.
    addin = FakeAddin()
    items = [{"tool": "create_material", "inputs": {"name": "M"}}, {"tool": name, "inputs": {}}]
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(
            _client(addin), "batch", True, {"items": items, "expected_document": "P"}
        )
    assert exc.value.code == "BAD_REQUEST"
    assert "create_family and edit_family cannot run inside batch" in exc.value.message
    assert addin.calls == []


async def test_run_modify_passes_writes_and_refuses_a_relative_one() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer("run", {"status": "ok", "result": {"outcome": "rolled_back", "reason": "dry_run"}})
    path = LIB + "\\Table.rfa"
    out = await rm.run_modify(
        _client(addin),
        rm.RunModifyInput(script="result = 1\n", expected_document="P", writes=[path]),
    )
    assert out["ok"] is True
    assert addin.calls[2]["args"]["writes"] == [path]

    bad = await rm.run_modify(
        _client(FakeAddin()),
        rm.RunModifyInput(script="result = 1\n", expected_document="P", writes=["Table.rfa"]),
    )
    assert bad["error"]["code"] == "BAD_REQUEST"


async def test_two_write_lists_are_two_fingerprints() -> None:
    base = {"script": "result = 1\n", "mode": "modify", "dry_run": False}
    a = m.fingerprint("run", {**base, "writes": [LIB + "\\a.rfa"]}, DOC)
    b = m.fingerprint("run", {**base, "writes": [LIB + "\\b.rfa"]}, DOC)
    assert a != b


# -- lint ---------------------------------------------------------------------------------------


def test_save_as_and_close_are_warnings_save_and_sync_stay_errors() -> None:
    report = lint("fdoc.SaveAs(p)\nfdoc.Close(False)\ndoc.Save()\n")
    assert [f.code for f in report.errors] == ["E011"]
    assert [f.code for f in report.warnings] == ["W006", "W006"]
    assert "rift_family.save_as" in report.warnings[0].message


# -- Heimdall: agreement before an overwrite ----------------------------------------------------


def _dry_overwriting(name: str, path: str, replaced: bool = False) -> dict[str, Any]:
    run = {
        "outcome": "rolled_back",
        "reason": "dry_run",
        "changes": {"added": 2},
        "files": [{"path": path, "existed": True, "written": False}],
    }
    inner = {"family": "Table", "replaced": replaced}
    return {"status": "ok", "result": {"tool": name, "result": inner, "run": run}}


async def test_a_dry_run_that_would_overwrite_a_file_makes_the_keep_ask_in_the_chat() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    path = LIB + "\\Table.rfa"
    addin.answer("tool", _dry_overwriting("create_family", path), _kept("create_family"))
    client = _client_in(addin, m.HEIMDALL)
    dry = _create(True, template="T", name="Table", save_to=LIB)
    await client.call("tool", dry, expected_document=DOC)

    keep = {**dry, "dry_run": False}
    with pytest.raises(RiftError) as ask:
        await client.call("tool", keep, expected_document=DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert "would overwrite the file " + path in ask.value.message
    assert client.modes.confirm(ask.value.details["token"])["confirmed"] is True
    out = await client.call("tool", keep, expected_document=DOC)
    assert out["result"]["run"]["outcome"] == "committed"


async def test_a_dry_run_that_overwrites_nothing_keeps_without_asking() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _dry("create_family", 0), _kept("create_family", 0))
    client = _client_in(addin, m.HEIMDALL)
    dry = _create(True, template="T", name="Table")
    await client.call("tool", dry, expected_document=DOC)
    out = await client.call("tool", {**dry, "dry_run": False}, expected_document=DOC)
    assert out["result"]["run"]["outcome"] == "committed"


async def test_replacing_a_loaded_family_asks_too() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    run = {"outcome": "rolled_back", "reason": "dry_run", "changes": {"added": 1}}
    inner = {"family": "Table", "replaced": True}
    addin.answer(
        "tool", {"status": "ok", "result": {"tool": "create_family", "result": inner, "run": run}}
    )
    client = _client_in(addin, m.HEIMDALL)
    dry = _create(True, template="T", name="Table", overwrite=True)
    await client.call("tool", dry, expected_document=DOC)
    with pytest.raises(RiftError) as ask:
        await client.call("tool", {**dry, "dry_run": False}, expected_document=DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert "the loaded family Table" in ask.value.message


def test_reloading_a_family_of_the_model_is_not_an_overwrite_but_a_file_over_a_loaded_one_is() -> (
    None
):
    inner = {"family": "Table", "replaced": True, "source": "model"}
    assert m.overwrites({"tool": "edit_family", "result": inner, "run": {}}) == []
    inner_file = {"family": "Table", "replaced": True, "source": "file"}
    assert m.overwrites({"tool": "edit_family", "result": inner_file, "run": {}}) == [
        "the loaded family Table"
    ]
    path = LIB + "\\x.rfa"
    dry_file = {"family": "T", "file": {"path": path, "existed": True, "written": False}}
    assert m.overwrites({"tool": "create_family", "result": dry_file, "run": {}}) == [
        "the file " + path
    ]


async def test_save_as_over_an_existing_file_asks_in_heimdall_not_in_loki() -> None:
    assert m.needs_agreement("tool", {"name": "document.save", "inputs": {"overwrite": True}})
    assert not m.needs_agreement("tool", {"name": "document.save", "inputs": {"save_as": "x"}})
    for mode, code in ((m.HEIMDALL, "CONFIRM_IN_CHAT"), (m.LOKI, None)):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        addin.answer("tool", {"status": "ok", "result": {"done": "saved as"}})
        client = _client_in(addin, mode)
        args = {
            "name": "document.save",
            "inputs": {"save_as": LIB + "\\P.rvt", "overwrite": True},
            "timeout_s": 60,
        }
        if code:
            with pytest.raises(RiftError) as exc:
                await client.call("tool", args, expected_document=DOC)
            assert exc.value.code == code
        else:
            out = await client.call("tool", args, expected_document=DOC)
            assert out["result"]["done"] == "saved as"


async def test_a_family_tool_answers_like_every_write_tool_with_or_without_save_to() -> None:
    # Seen in Revit on 2026-11-05: the write path's outcome went missing from the answer.
    for inputs in ({}, {"save_to": LIB}):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        run = {"outcome": "rolled_back", "reason": "dry_run", "changes": {"added": 2}}
        addin.answer(
            "tool",
            {"status": "ok", "result": {"tool": "create_family", "result": {}, "run": run}},
        )
        out = await typed.call_typed(
            _client(addin),
            "create_family",
            True,
            {"template": "T", "name": "Table", "expected_document": "P", **inputs},
        )
        assert (out["outcome"], out["reason"]) == ("rolled_back", "dry_run"), inputs
        assert out["changes"] == {"added": 2}


async def test_run_modify_compiles_for_a_modify_run() -> None:
    # Seen in Revit on 2026-11-05: the compile step refused NewFamilyDocument as if for a query.
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer("run", {"status": "ok", "result": {"outcome": "rolled_back", "reason": "dry_run"}})
    await rm.run_modify(
        _client(addin),
        rm.RunModifyInput(script="fdoc = app.NewFamilyDocument(p)\n", expected_document="P"),
    )
    assert addin.calls[1]["op"] == "compile"
    assert addin.calls[1]["args"]["mode"] == "modify"
