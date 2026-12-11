# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""run_query lints a Python script: the warnings come back with the answer, and with the error
when the script then fails on what the lint had flagged. The lint never refuses a query."""

from __future__ import annotations

import pytest
from test_tools import COMPILE_OK, LEASE_OK, FakeAddin, _client

from rift_mcp.errors import RiftError
from rift_mcp.tools import run_query as rq

SCRIPT = "ids = [e.Id.IntegerValue for e in FilteredElementCollector(doc)]\nresult = len(ids)\n"


async def test_the_lint_warnings_come_back_with_a_query_that_ran() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer(
        "run",
        {"status": "ok", "result": {"outcome": "ok", "result": 3}, "target": {"pid": 4242}},
    )
    out = await rq.run_query(_client(addin), rq.RunQueryInput(script=SCRIPT))
    assert out["ok"] is True
    warning = out["lint"]["warnings"][0]
    assert (warning["code"], warning["line"]) == ("W001", 1)
    assert "removed in Revit 2026" in warning["message"]


async def test_a_script_error_carries_the_lint_hint() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    failure = {
        "error": {
            "message": "AttributeError: 'ElementId' object has no attribute 'IntegerValue'",
            "line": 1,
        }
    }
    addin.answer(
        "run",
        {
            "status": "error",
            "error": {"code": "SCRIPT_ERROR", "message": "AttributeError at line 1"},
            "result": failure,
        },
    )
    with pytest.raises(RiftError) as info:
        await rq.run_query(_client(addin), rq.RunQueryInput(script=SCRIPT))
    assert info.value.code == "SCRIPT_ERROR"
    assert "IntegerValue" in info.value.message
    assert "lint: W001 line 1" in info.value.message


async def test_a_clean_query_has_no_lint_key_and_a_lint_error_never_blocks_it() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer("run", {"status": "ok", "result": {"outcome": "ok"}, "target": {"pid": 4242}})
    out = await rq.run_query(_client(addin), rq.RunQueryInput(script="result = 1\n"))
    assert "lint" not in out

    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer("run", {"status": "ok", "result": {"outcome": "ok"}, "target": {"pid": 4242}})
    sent = await rq.run_query(_client(addin), rq.RunQueryInput(script="doc.Save()\nresult = 1\n"))
    assert sent["ok"] is True
    assert addin.calls[-1]["op"] == "run"


def test_lint_hint_is_empty_without_warnings() -> None:
    assert rq.lint_hint([]) == ""
