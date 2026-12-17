# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The same failure, sent again: the second and the third identical failures say so, a different
argument does not, and a busy answer never does."""

from __future__ import annotations

from typing import Any

import pytest
from test_tools import COMPILE_OK, LEASE_OK, FakeAddin, _client

from rift_mcp.errors import RiftError
from rift_mcp.repeats import KEY, MAX_REMEMBERED, REPEATABLE, FailureMemory, call_key
from rift_mcp.tools import run_modify as rm
from rift_mcp.tools import run_query as rq
from rift_mcp.tools import typed

SCRIPT = "from Autodesk.Revit.DB import ElementTransformUtils\nresult = copy_all(doc)\n"


def _failed_run(run_id: str, message: str = "Copying one or more elements failed.") -> dict:
    """A run of the add-in that stopped on an exception of the script (invented values)."""
    return {
        "status": "error",
        "error": {"code": "SCRIPT_ERROR", "message": f"InvalidOperationException: {message}"},
        "result": {
            "run_id": run_id,
            "outcome": "rolled_back",
            "reason": "script_error",
            "error": {"type": "InvalidOperationException", "message": message, "line": 2},
        },
    }


async def _modify(client: Any, script: str = SCRIPT, **inputs: Any) -> RiftError:
    with pytest.raises(RiftError) as info:
        await rm.run_modify(
            client,
            rm.RunModifyInput(script=script, expected_document="P", inputs=inputs, lint=False),
        )
    return info.value


async def test_the_second_and_the_third_identical_failures_carry_the_note() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK, COMPILE_OK, COMPILE_OK)
    addin.answer("run", _failed_run("r-0001"), _failed_run("r-0002"), _failed_run("r-0003"))
    client = _client(addin)

    first = await _modify(client, level="L1")
    assert first.code == "SCRIPT_ERROR" and KEY not in first.details

    second = await _modify(client, level="L1")
    note = second.details[KEY]
    assert note["times"] == 2 and note["run_id"] == "r-0001"
    assert "same failure as run r-0001" in note["note"]
    assert "do not send it again unchanged" in note["note"]
    # The run result is still there, the note beside it.
    assert second.details["run_id"] == "r-0002" and second.details["error"]["line"] == 2

    third = await _modify(client, level="L1")
    assert third.details[KEY]["times"] == 3 and third.details[KEY]["run_id"] == "r-0001"
    assert third.to_dict()["details"][KEY]["times"] == 3


async def test_a_different_argument_or_a_different_message_does_not() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", *([COMPILE_OK] * 4))
    addin.answer(
        "run",
        _failed_run("r-0001"),
        _failed_run("r-0002"),
        _failed_run("r-0003"),
        _failed_run("r-0004", "The element is pinned."),
    )
    client = _client(addin)
    await _modify(client, level="L1")
    assert KEY not in (await _modify(client, level="L2")).details  # another argument
    assert (
        KEY not in (await _modify(client, SCRIPT + "# v2\n", level="L1")).details
    )  # another script
    assert KEY not in (await _modify(client, level="L1")).details  # same call, another failure


async def test_ids_that_change_between_two_tries_are_the_same_failure() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK, COMPILE_OK)
    addin.answer(
        "run",
        _failed_run("r-0001", "Element 481516 cannot be copied."),
        _failed_run("r-0002", "Element 481523 cannot be copied."),
    )
    client = _client(addin)
    await _modify(client)
    assert (await _modify(client)).details[KEY]["times"] == 2


async def test_a_dry_run_and_the_kept_run_are_the_same_call() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK, COMPILE_OK)
    addin.answer("run", _failed_run("r-0001"), _failed_run("r-0002"))
    client = _client(addin)
    await _modify(client)
    with pytest.raises(RiftError) as info:
        await rm.run_modify(
            client,
            rm.RunModifyInput(script=SCRIPT, expected_document="P", lint=False, dry_run=False),
        )
    assert info.value.details[KEY]["run_id"] == "r-0001"


async def test_a_success_forgets_the_failure() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK, COMPILE_OK, COMPILE_OK)
    addin.answer(
        "run",
        _failed_run("r-0001"),
        {"status": "ok", "result": {"outcome": "rolled_back", "reason": "dry_run"}},
        _failed_run("r-0003"),
    )
    client = _client(addin)
    await _modify(client)
    out = await rm.run_modify(
        client, rm.RunModifyInput(script=SCRIPT, expected_document="P", lint=False)
    )
    assert out["ok"] is True and len(client.failures) == 0
    assert KEY not in (await _modify(client)).details


async def test_a_query_and_a_typed_tool_carry_it_too() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK, COMPILE_OK)
    write = {
        "status": "error",
        "error": {"code": "WRITE_IN_QUERY", "message": "rolled back"},
        "result": {"run_id": "r-0007", "outcome": "rolled_back", "reason": "WRITE_IN_QUERY"},
    }
    addin.answer("run", dict(write), dict(write))
    tool = {
        "status": "error",
        "error": {"code": "SCRIPT_ERROR", "message": "ValueError: no such level"},
        "result": {
            "run": {"run_id": "r-0010"},
            "error": {"type": "ValueError", "message": "no such level"},
        },
    }
    addin.answer("tool", dict(tool), dict(tool))
    client = _client(addin)
    for expected in (None, "r-0007"):
        with pytest.raises(RiftError) as info:
            await rq.run_query(client, rq.RunQueryInput(script="doc.Regenerate()\n"))
        assert (info.value.details.get(KEY) or {}).get("run_id") == expected
    for times in (None, 2):
        with pytest.raises(RiftError) as info:
            await typed.call_typed(client, "list_levels", False, {"limit": 5})
        assert (info.value.details.get(KEY) or {}).get("times") == times
    assert info.value.details[KEY]["run_id"] == "r-0010"


async def test_a_busy_answer_never_carries_it() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    busy = {
        "status": "refused",
        "error": {"code": "REVIT_BUSY", "message": "a dialog is open"},
        "result": {"busy_reason": "dialog"},
    }
    addin.answer("context", dict(busy), dict(busy), dict(busy))
    client = _client(addin)
    for _ in range(3):
        with pytest.raises(RiftError) as info:
            await client.call("context", tool="get_context")
        assert info.value.code == "REVIT_BUSY" and KEY not in info.value.details
    assert len(client.failures) == 0


def test_only_failures_caused_by_the_call_are_remembered() -> None:
    assert frozenset({"SCRIPT_ERROR", "WRITE_IN_QUERY", "BAD_REQUEST"}) <= REPEATABLE
    transient = ("TARGET_BUSY", "REVIT_BUSY", "ACAD_BUSY", "LEASE_HELD", "TIMEOUT", "TARGET_LOST")
    modes = ("MODE_REQUIRED", "MODE_CHANGED", "DRY_RUN_FIRST", "CONFIRM_IN_CHAT", "PAUSED")
    assert not REPEATABLE & frozenset(transient + modes)
    memory = FailureMemory()
    for code in transient + modes:
        for _ in range(2):
            assert not memory.failed("k", RiftError(code, "x")).details
    assert len(memory) == 0


def test_the_memory_is_bounded_and_forgets_the_oldest_call() -> None:
    memory = FailureMemory(limit=3)
    for i in range(5):
        memory.failed(f"k{i}", RiftError("SCRIPT_ERROR", "boom"))
    assert len(memory) == 3
    assert not memory.failed("k0", RiftError("SCRIPT_ERROR", "boom")).details  # forgotten
    assert memory.failed("k4", RiftError("SCRIPT_ERROR", "boom")).details[KEY]["times"] == 2
    assert MAX_REMEMBERED >= 32
    # Without a run id (a refusal before any run) the note names the earlier call.
    note = memory.failed("k4", RiftError("SCRIPT_ERROR", "boom")).details[KEY]
    assert "run_id" not in note and "same failure as the earlier call" in note["note"]


def test_the_key_leaves_out_what_does_not_change_why_a_call_fails() -> None:
    doc = {"title": "P"}
    base = {"script": "x", "inputs": {"a": 1}, "dry_run": True, "timeout_s": 60}
    same = {"script": "x", "inputs": {"a": 1}, "dry_run": False, "timeout_s": 300}
    assert call_key("run_modify", "run", base, doc) == call_key("run_modify", "run", same, doc)
    other = {**base, "inputs": {"a": 2}}
    assert call_key("run_modify", "run", base, doc) != call_key("run_modify", "run", other, doc)
    assert call_key("run_modify", "run", base, doc) != call_key("run_query", "run", base, doc)
    assert call_key("run_modify", "run", base, doc) != call_key("run_modify", "run", base, None)
