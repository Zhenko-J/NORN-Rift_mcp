# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Busy answers: a busy pipe is waited for a short bounded time before ``TARGET_BUSY``, and
``TARGET_BUSY``, ``REVIT_BUSY``, ``ACAD_BUSY`` (and ``SESSION_PENDING`` from an older add-in)
say how long to wait before calling again."""

from __future__ import annotations

from typing import Any

import pytest
from test_client import LEASE_OK, FakeAddin, _client

from rift_mcp import client as c
from rift_mcp.errors import RiftError
from rift_mcp.transport import pipe

BUSY = pipe.NotDelivered("TARGET_BUSY")
CONTEXT_OK = {"status": "ok", "result": {"document": {"title": "Sandbox"}}}


class Clock:
    """A clock the pauses move forward."""

    def __init__(self) -> None:
        self.now = 100.0
        self.pauses: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.now += seconds


def _busy_client(addin: FakeAddin, clock: Clock | None = None) -> tuple[Any, Clock]:
    clock = clock or Clock()
    return _client(addin, clock=clock, sleep=clock.sleep), clock


def test_a_pipe_busy_for_a_moment_is_waited_for() -> None:
    addin = FakeAddin()
    addin.answer("lease", BUSY, BUSY, dict(LEASE_OK))
    addin.answer("context", BUSY, dict(CONTEXT_OK))
    client, clock = _busy_client(addin)
    response = client.call_sync("context")
    assert response["result"]["document"]["title"] == "Sandbox"
    assert [b["op"] for b in addin.calls] == ["lease", "lease", "lease", "context", "context"]
    assert clock.pauses == [c.BUSY_GAP_S] * 3
    # Never written, so the very same frame is sent again: one nonce, one run at most.
    assert len({b["id"] for b in addin.calls if b["op"] == "context"}) == 1
    assert client.exchanges == 2


def test_a_pipe_that_stays_busy_answers_target_busy_after_a_bounded_wait() -> None:
    tries: list[str] = []

    def always_busy(_name: str, _secret: bytes, body: dict[str, Any], **_kw: Any) -> Any:
        tries.append(body["op"])
        raise pipe.NotDelivered("TARGET_BUSY")

    clock = Clock()
    client = _client(always_busy, clock=clock, sleep=clock.sleep)
    with pytest.raises(c.TargetUnreached) as info:
        client.call_sync("context")
    error = info.value
    assert error.code == "TARGET_BUSY"
    assert error.details["retry_after_s"] == c.RETRY_AFTER_S["TARGET_BUSY"]
    assert c.BUSY_WAIT_S <= error.details["waited_s"] <= c.BUSY_WAIT_S + c.BUSY_GAP_S
    assert "nothing was sent" in error.message
    assert sum(clock.pauses) <= c.BUSY_WAIT_S + c.BUSY_GAP_S
    assert set(tries) == {"lease"}  # the lease comes first and is what stays busy
    assert client.exchanges == 0  # nothing reached the add-in: the call may be sent again


def test_the_wait_ends_even_when_the_clock_does_not_move() -> None:
    def always_busy(*_args: Any, **_kw: Any) -> Any:
        raise pipe.NotDelivered("TARGET_BUSY")

    pauses: list[float] = []
    client = _client(always_busy, clock=lambda: 5.0, sleep=pauses.append)
    with pytest.raises(RiftError) as info:
        client.call_sync("context")
    assert info.value.code == "TARGET_BUSY"
    assert len(pauses) == round(c.BUSY_WAIT_S / c.BUSY_GAP_S)


def test_the_wait_is_a_few_seconds_and_one_constant() -> None:
    assert 2 <= c.BUSY_WAIT_S <= 10
    assert 0 < c.BUSY_GAP_S <= 1


def test_a_request_that_may_have_been_written_is_not_sent_again() -> None:
    """``PipeError`` (not ``NotDelivered``): the frame may have reached the add-in."""
    addin = FakeAddin()
    addin.answer("lease", dict(LEASE_OK))
    addin.answer("run", pipe.PipeError("TARGET_BUSY"))
    client, clock = _busy_client(addin)
    with pytest.raises(RiftError) as info:
        client.call_sync("run", {"script": "x"})
    assert info.value.code == "TARGET_BUSY"
    assert not isinstance(info.value, c.TargetUnreached)
    assert info.value.details["retry_after_s"] == c.RETRY_AFTER_S["TARGET_BUSY"]
    assert [b["op"] for b in addin.calls] == ["lease", "run"]
    assert clock.pauses == []


def test_another_transport_failure_is_not_waited_for() -> None:
    addin = FakeAddin()
    addin.answer("lease", pipe.NotDelivered("TARGET_CHANGED"))
    client, clock = _busy_client(addin)
    with pytest.raises(c.TargetUnreached) as info:
        client.call_sync("context")
    assert info.value.code == "TARGET_CHANGED" and not info.value.details
    assert clock.pauses == []


@pytest.mark.parametrize(
    ("code", "result", "expected"),
    [
        ("REVIT_BUSY", {"busy_reason": "dialog", "job_id": None}, c.RETRY_AFTER_S["REVIT_BUSY"]),
        ("ACAD_BUSY", {"busy_reason": "command"}, c.RETRY_AFTER_S["ACAD_BUSY"]),
        ("SESSION_PENDING", None, c.RETRY_AFTER_S["SESSION_PENDING"]),  # an older add-in
        ("REVIT_BUSY", {"busy_reason": "job", "retry_after_s": 45}, 45),  # the add-in's own value
    ],
)
def test_a_busy_answer_of_the_add_in_says_when_to_call_again(
    code: str, result: dict[str, Any] | None, expected: int
) -> None:
    addin = FakeAddin()
    addin.answer("lease", dict(LEASE_OK))
    answer: dict[str, Any] = {"status": "refused", "error": {"code": code, "message": "busy"}}
    if result is not None:
        answer["result"] = dict(result)
    addin.answer("run", answer)
    client, _clock = _busy_client(addin)
    with pytest.raises(RiftError) as info:
        client.call_sync("run", {"script": "x"})
    assert info.value.code == code
    assert info.value.details["retry_after_s"] == expected
    for key, value in (result or {}).items():
        if key != "retry_after_s":
            assert info.value.details[key] == value
    assert info.value.to_dict()["details"]["retry_after_s"] == expected


def test_only_busy_answers_get_it() -> None:
    assert set(c.RETRY_AFTER_S) == {"TARGET_BUSY", "REVIT_BUSY", "ACAD_BUSY", "SESSION_PENDING"}
    assert all(0 < seconds <= 30 for seconds in c.RETRY_AFTER_S.values())
    assert c.busy_details("SCRIPT_ERROR", {"line": 2}) == {"line": 2}
    assert c.busy_details("SCRIPT_ERROR") is None
    addin = FakeAddin()
    addin.answer("lease", dict(LEASE_OK))
    addin.answer(
        "run",
        {"status": "error", "error": {"code": "SCRIPT_ERROR", "message": "x"}, "result": {}},
    )
    client, _clock = _busy_client(addin)
    with pytest.raises(RiftError) as info:
        client.call_sync("run", {"script": "x"})
    assert "retry_after_s" not in (info.value.details or {})
