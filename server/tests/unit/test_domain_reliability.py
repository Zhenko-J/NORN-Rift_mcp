# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``reliability`` (ADR-043): a waiting call's job id reachable (board, list_jobs,
progress, cancel through a free pipe), rediscovery of a restarted Revit within the same call
without ever sending twice, pipe deadlines, and ``selftest --tools`` that keeps nothing."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import dataclasses
import json
import secrets
import sys
import threading
import time
from typing import Any

import anyio
import pytest
from test_tools import LEASE_OK, FakeAddin, _client, _instance

from rift_mcp import jobs as jobs_mod
from rift_mcp import selftest_tools as st
from rift_mcp.client import HOLD_S, JOB_POLL_S, RevitClient, TargetUnreached
from rift_mcp.domains import reliability
from rift_mcp.errors import RiftError
from rift_mcp.registry import TOOLS, get
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import typed
from rift_mcp.tools.typed_args import REQUIRED
from rift_mcp.transport import pipe


def _payload(out: Any) -> dict[str, Any]:
    if isinstance(out, tuple):
        return out[1] if isinstance(out[1], dict) else json.loads(out[0][0].text)
    return json.loads(out[0].text)


def _ok(result: Any = None, **extra: Any) -> dict[str, Any]:
    return {"status": "ok", "result": result if result is not None else {}, **extra}


# ── list_jobs and the board ──────────────────────────────────────────────────────────────────


def test_list_jobs_is_a_fixed_read_served_by_the_server() -> None:
    spec = get("list_jobs")
    assert (spec.wave, spec.risk, spec.read_only, spec.toolset) == ("M8", "auto", True, "jobs")
    assert spec.remote_op == "server.list_jobs"
    assert "list_jobs" in get("cancel_job").description


class Scripted:
    """A call_fn whose answers are functions of the request, so that tests can act mid-call."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def __call__(
        self, name: str, secret: bytes, body: dict[str, Any], *, expected_pid: int | None = None
    ) -> pipe.PipeResponse:
        with self.lock:
            self.calls.append(body)
        if body["op"] == "lease":
            resp = dict(LEASE_OK)
        else:
            resp = self.answer(body)
        resp = {"v": "2.0", "id": body["id"], **resp}
        return pipe.PipeResponse(resp, b"{}", True, 4242)


def _client_with(call_fn: Any, board: jobs_mod.JobBoard | None = None, pid: int = 4242):
    return RevitClient(
        dataclasses.replace(_instance(), pid=pid, pipe=f"rift-revit-{pid}"),
        b"\0" * 32,
        call_fn=call_fn,
        alive_fn=lambda _i: True,
        reload_fn=None,
        board=board,
    )


def test_a_waiting_call_is_on_the_board_with_its_job_id_and_the_pipe_is_held_briefly() -> None:
    board = jobs_mod.JobBoard()
    seen: list[list[dict[str, Any]]] = []
    polls = {"n": 0}

    def answer(body: dict[str, Any]) -> dict[str, Any]:
        if body["op"] == "run":
            return {"status": "accepted", "result": {"job_id": "j1", "progress": 0}}
        polls["n"] += 1
        seen.append(board.snapshot())
        if polls["n"] < 3:
            return _ok({"job_id": "j1", "state": "running", "progress": 40, "message": "walls"})
        return _ok({"job_id": "j1", "state": "done", "result": {"value": 7}})

    fake = Scripted(answer)
    client = _client_with(fake, board)
    out = client.call_sync("run", {"script": "x"}, timeout_s=120, wait_s=25, tool="run_query")
    assert out["result"] == {"value": 7} and out["job"] == {"job_id": "j1"}
    assert seen[0][0]["job_id"] == "j1" and seen[0][0]["tool"] == "run_query"
    assert seen[1][0]["state"] == "running" and seen[1][0]["progress"] == 40
    assert seen[1][0]["message"] == "walls"
    assert board.snapshot() == []  # gone once the call ended
    run = next(c for c in fake.calls if c["op"] == "run")
    assert run["timeout_s"] == HOLD_S  # the add-in holds the pipe two seconds at most
    for poll in (c for c in fake.calls if c["op"] == "job"):
        assert poll["args"]["wait_s"] <= JOB_POLL_S


def test_cancel_job_gets_through_while_another_call_polls() -> None:
    """The second call's cancel reaches the add-in between two polls of the first one."""
    board = jobs_mod.JobBoard()
    cancelled = threading.Event()

    def answer(body: dict[str, Any]) -> dict[str, Any]:
        args = body.get("args") or {}
        if body["op"] == "run":
            return {"status": "accepted", "result": {"job_id": "j9"}}
        if args.get("cancel"):
            cancelled.set()
            return _ok({"job_id": "j9", "cancel": "requested", "state": "running"})
        time.sleep(0.05)  # a poll that holds the pipe a little
        if cancelled.is_set():
            return _ok({"job_id": "j9", "state": "done", "result": {"outcome": "cancelled"}})
        return _ok({"job_id": "j9", "state": "running"})

    fake = Scripted(answer)
    client = _client_with(fake, board)
    result: dict[str, Any] = {}
    worker = threading.Thread(
        target=lambda: result.update(client.call_sync("run", {}, timeout_s=60, tool="run_modify"))
    )
    worker.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and board.pid_of("j9") is None:
        time.sleep(0.01)
    assert board.pid_of("j9") == 4242
    started = time.monotonic()
    answer_ = client.call_sync("job", {"job_id": "j9", "cancel": True}, timeout_s=15)
    assert answer_["result"]["cancel"] == "requested"
    assert time.monotonic() - started < 2
    worker.join(5)
    assert result["result"] == {"outcome": "cancelled"}


async def test_list_jobs_shows_the_waiting_calls_and_the_addins_jobs() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    rows = [{"job_id": "j1", "tool": "create_wall", "state": "running", "age_s": 3.2}]
    addin.answer("job", _ok({"jobs": rows, "count": 1}))
    entry = jobs_mod.BOARD.open(4242, "tool", "create_wall")
    jobs_mod.BOARD.update(entry, job_id="j1", state="running")
    try:
        out = await reliability._list_jobs(_client(addin))
    finally:
        jobs_mod.BOARD.close(entry)
    assert out["jobs"] == rows
    assert [w["job_id"] for w in out["waiting"]] == ["j1"]
    assert addin.calls[1]["op"] == "job" and addin.calls[1]["args"]["list"] is True


async def test_list_jobs_keeps_the_servers_list_when_the_addin_does_not_answer() -> None:
    def boom(*_a: Any, **_k: Any) -> pipe.PipeResponse:
        raise pipe.NotDelivered("cannot open the pipe: gone")

    out = await reliability._list_jobs(_client(boom))
    assert out["ok"] is True and out["jobs"] is None
    assert out["addin_error"]["code"] == "TARGET_LOST"


async def test_cancel_job_goes_to_the_instance_whose_call_waits_on_that_job() -> None:
    picked: list[int | None] = []
    addins = {4242: FakeAddin(), 5151: FakeAddin()}
    for addin in addins.values():
        addin.answer("lease", LEASE_OK)
        addin.answer("job", _ok({"job_id": "jz", "cancel": "requested", "state": "running"}))

    def factory(pid: int | None) -> RevitClient:
        picked.append(pid)
        return _client_with(addins[pid or 4242], pid=pid or 4242)

    entry = jobs_mod.BOARD.open(5151, "tool", "create_floor")
    jobs_mod.BOARD.update(entry, job_id="jz")
    try:
        mcp = build_server(ClientPool(factory))
        out = _payload(await mcp.call_tool("cancel_job", {"job_id": "jz"}))
    finally:
        jobs_mod.BOARD.close(entry)
    assert out["cancel"] == "requested"
    assert picked == [5151]
    assert addins[5151].calls[1]["args"] == {"job_id": "jz", "cancel": True}


async def test_progress_notifications_carry_the_job_id(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp.shared.memory import create_connected_server_and_client_session

    from rift_mcp import server as server_mod

    monkeypatch.setattr(server_mod, "PROGRESS_EVERY_S", 0.05)
    polls = {"n": 0}

    def answer(body: dict[str, Any]) -> dict[str, Any]:
        if body["op"] == "compile":
            return _ok({"ok": True})
        if body["op"] == "run":
            return {"status": "accepted", "result": {"job_id": "jp"}}
        polls["n"] += 1
        time.sleep(0.15)
        if polls["n"] < 4:
            return _ok({"job_id": "jp", "state": "running", "progress": 25 * polls["n"]})
        return _ok({"job_id": "jp", "state": "done", "result": {"outcome": "ok", "result": 1}})

    client = _client_with(Scripted(answer))
    mcp = build_server(ClientPool(lambda _p: client))
    messages: list[str] = []

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        messages.append(message or "")

    async with create_connected_server_and_client_session(mcp) as session:
        result = await session.call_tool(
            "run_query", {"script": "result = 1"}, progress_callback=on_progress
        )
    assert not result.isError
    assert any("job jp" in m and "cancel_job jp" in m for m in messages), messages


# ── a call the MCP client gave up ────────────────────────────────────────────────────────────


def _long_job(cancels: list[dict[str, Any]], polled: threading.Event) -> Any:
    def answer(body: dict[str, Any]) -> dict[str, Any]:
        args = body.get("args") or {}
        if body["op"] == "run":
            return {"status": "accepted", "result": {"job_id": "j5"}}
        if args.get("cancel"):
            cancels.append(body)
            return _ok({"job_id": "j5", "cancel": "requested", "state": "running"})
        polled.set()
        time.sleep(0.01)
        return _ok({"job_id": "j5", "state": "running"})

    return answer


def test_a_wait_told_to_stop_cancels_its_job_in_the_addin() -> None:
    cancels: list[dict[str, Any]] = []
    polled = threading.Event()
    client = _client_with(Scripted(_long_job(cancels, polled)), jobs_mod.JobBoard())
    stop = threading.Event()
    threading.Thread(target=lambda: (polled.wait(5), stop.set())).start()
    with pytest.raises(RiftError) as caught:
        client.call_sync("run", {}, timeout_s=3600, tool="run_modify", stop=stop)
    assert caught.value.code == "CANCELLED"
    assert [c["args"]["job_id"] for c in cancels] == ["j5"]


async def test_a_call_the_mcp_client_cancelled_does_not_leave_its_job_running() -> None:
    """The user interrupts a long run_modify in the chat: Revit must not go on for nobody."""
    cancels: list[dict[str, Any]] = []
    polled = threading.Event()
    client = _client_with(Scripted(_long_job(cancels, polled)), jobs_mod.JobBoard())
    with anyio.move_on_after(30) as scope:
        async with anyio.create_task_group() as tasks:

            async def interrupt() -> None:
                while not polled.is_set():
                    await anyio.sleep(0.01)
                scope.cancel()

            tasks.start_soon(interrupt)
            await client.call("run", {}, timeout_s=3600, tool="run_modify")
    assert scope.cancel_called
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not cancels:
        await anyio.sleep(0.01)
    assert [c["args"]["job_id"] for c in cancels] == ["j5"]


def test_a_call_whose_own_job_overruns_answers_timeout_not_target_busy() -> None:
    """T6 recette T-4: the call's own job outlived its deadline; the answer said TARGET_BUSY
    "job … still running", which reads as another client holding Revit."""
    cancels: list[dict[str, Any]] = []
    client = _client_with(Scripted(_long_job(cancels, threading.Event())), jobs_mod.JobBoard())
    with pytest.raises(RiftError) as caught:
        client.call_sync("run", {}, timeout_s=1, tool="run_query")
    err = caught.value
    assert err.code == "TIMEOUT"
    assert err.details is not None
    assert err.details["job_id"] == "j5"
    assert err.details["state"] == "running"
    assert err.details["own_job"] is True
    assert "cancel_job" in err.message and "j5" in err.message
    assert "list_jobs" in err.message
    assert cancels == []  # the job is left to the caller: cancel_job or wait


# ── rediscovery ──────────────────────────────────────────────────────────────────────────────


def _lost(*_a: Any, **_k: Any) -> pipe.PipeResponse:
    raise pipe.NotDelivered("cannot open the pipe: [Errno 2] No such file")


def _pool(*clients: RevitClient) -> tuple[ClientPool, list[int | None]]:
    order = list(clients)
    asked: list[int | None] = []

    def factory(pid: int | None) -> RevitClient:
        asked.append(pid)
        return order.pop(0)

    return ClientPool(factory, resolver=lambda _h, pid, _pinned: pid), asked


async def test_a_restarted_revit_is_found_again_within_the_same_call() -> None:
    fresh = FakeAddin()
    fresh.answer("lease", LEASE_OK)
    fresh.answer("context", _ok({"document": {"title": "A"}}))
    pool, asked = _pool(_client_with(_lost, pid=1111), _client_with(fresh, pid=2222))
    mcp = build_server(pool)
    out = _payload(await mcp.call_tool("get_context", {}))
    assert out["ok"] is True and out["context"] == {"document": {"title": "A"}}
    assert out["rediscovered"] == {"from_pid": 1111, "to_pid": 2222, "reason": "TARGET_LOST"}
    assert len(asked) == 2


async def test_no_second_try_once_the_request_may_have_reached_revit() -> None:
    def dropped(_n: str, _s: bytes, body: dict[str, Any], **_k: Any) -> pipe.PipeResponse:
        if body["op"] == "lease":
            return pipe.PipeResponse({"v": "2.0", "id": body["id"], **LEASE_OK}, b"", True, 1111)
        raise pipe.PipeError("short read")  # written, then the pipe broke: it may have run

    second = FakeAddin()
    pool, asked = _pool(_client_with(dropped, pid=1111), _client_with(second, pid=2222))
    mcp = build_server(pool)
    out = _payload(
        await mcp.call_tool(
            "run_query", {"script": "result = 1", "pid": None, "expected_document": None}
        )
    )
    assert out["ok"] is False and out["error"]["code"] == "TARGET_LOST"
    assert second.calls == [] and len(asked) == 1


async def test_no_second_try_when_an_earlier_exchange_of_the_call_was_delivered() -> None:
    state = {"n": 0}

    def half(_n: str, _s: bytes, body: dict[str, Any], **_k: Any) -> pipe.PipeResponse:
        state["n"] += 1
        if state["n"] == 1:  # the lease went through
            return pipe.PipeResponse({"v": "2.0", "id": body["id"], **LEASE_OK}, b"", True, 1111)
        raise pipe.NotDelivered("cannot open the pipe: gone")

    second = FakeAddin()
    pool, _ = _pool(_client_with(half, pid=1111), _client_with(second, pid=2222))
    out = _payload(await build_server(pool).call_tool("get_context", {}))
    assert out["error"]["code"] == "TARGET_LOST"
    assert second.calls == []


async def test_no_second_try_on_an_instance_the_user_named_or_pinned() -> None:
    second = FakeAddin()
    pool, _ = _pool(_client_with(_lost, pid=1111), _client_with(second, pid=2222))
    out = _payload(await build_server(pool).call_tool("get_context", {"pid": 1111}))
    assert out["error"]["code"] == "TARGET_LOST" and second.calls == []

    pool, _ = _pool(_client_with(_lost, pid=1111), _client_with(second, pid=2222))
    pool.pinned = 1111
    out = _payload(await build_server(pool).call_tool("get_context", {}))
    assert out["error"]["code"] == "TARGET_LOST" and second.calls == []


def test_failures_before_writing_are_target_unreached() -> None:
    with pytest.raises(TargetUnreached) as info:
        _client_with(_lost).call_sync("context")
    assert info.value.code == "TARGET_LOST" and info.value.delivered is False

    gone = RevitClient(_instance(), b"\0" * 32, call_fn=_lost, alive_fn=lambda _i: False)
    with pytest.raises(TargetUnreached) as changed:
        gone.call_sync("context")
    assert changed.value.code == "TARGET_CHANGED"


# ── pipe deadlines ───────────────────────────────────────────────────────────────────────────

windows = pytest.mark.skipif(sys.platform != "win32", reason="named pipes")


@windows
def test_a_pipe_that_does_not_exist_is_not_delivered() -> None:
    with pytest.raises(pipe.NotDelivered):
        pipe.call("rift-test-none-" + secrets.token_hex(4), b"\0" * 32, {"timeout_s": 1})


@windows
def test_a_stalled_addin_cannot_hold_the_client_past_its_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateNamedPipeW.restype = wt.HANDLE
    k32.CreateNamedPipeW.argtypes = [
        wt.LPCWSTR,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        wt.DWORD,
        ctypes.c_void_p,
    ]
    k32.ConnectNamedPipe.argtypes = [wt.HANDLE, ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    name = "rift-test-stall-" + secrets.token_hex(4)
    handle = k32.CreateNamedPipeW(pipe.pipe_path(name), 3, 0, 1, 65536, 65536, 0, None)
    assert handle and handle != wt.HANDLE(-1).value
    release = threading.Event()

    def serve() -> None:
        k32.ConnectNamedPipe(handle, None)  # accepts, reads nothing, never answers
        release.wait(30)
        k32.CloseHandle(handle)

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    monkeypatch.setattr(pipe, "READ_MARGIN_S", 0.5)
    started = time.monotonic()
    try:
        with pytest.raises(pipe.PipeError) as info:
            pipe.call(name, b"\0" * 32, {"timeout_s": 1, "op": "context"})
    finally:
        release.set()
    assert "no answer from the add-in within" in str(info.value)
    assert not isinstance(info.value, pipe.NotDelivered)  # written: it may have run
    assert time.monotonic() - started < 5


# ── selftest --tools ─────────────────────────────────────────────────────────────────────────


class FakeRevit:
    """Answers like a healthy add-in on a document of class ``doc_class``."""

    def __init__(self, doc_class: str = "sandbox", fail: str | None = None) -> None:
        self.doc_class = doc_class
        self.fail = fail
        self.commit = False
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, op: str, args: dict[str, Any] | None = None, **_kw: Any) -> dict:
        args = args or {}
        self.calls.append((op, args))
        if op == "context":
            return {"result": {"document": {"title": "PLAN_SANDBOX", "class": self.doc_class}}}
        if op == "run":
            assert args["mode"] == "query", args
            refs = {k: 10 for k in PROBE_KEYS}
            refs.update({"sheet_number": "A101", "project_parameter": "P", "workset": "W"})
            refs.update({"schedule_field": "Mark", "schedulable_field": "Comments"})
            refs["link"] = None  # this model has no link
            return {"result": {"outcome": "ok", "result": refs}}
        assert op == "tool", op
        name = args["name"]
        if name == self.fail:
            raise RiftError("SCRIPT_ERROR", "AttributeError at line 4")
        if name == "bind_shared_parameter":
            raise RiftError("SCRIPT_ERROR", "not in the shared parameter file")
        if "dry_run" in args:
            kept = self.commit or args["dry_run"] is False
            run = {
                "outcome": "committed" if kept else "rolled_back",
                "reason": None if kept else "dry_run",
                "changes": {"added": 1},
            }
            return {"result": {"tool": name, "result": {}, "run": run}}
        return {"result": {"tool": name, "result": {"items": [], "total": 0}, "run": {}}}


def _references(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value[1:]} if value.startswith("$") else set()
    if isinstance(value, dict):
        return set().union(*(_references(v) for v in value.values()), set())
    if isinstance(value, list | tuple):
        return set().union(*(_references(v) for v in value), set())
    return set()


PROBE_KEYS = sorted(set().union(*(_references(e) for e in st.SELFTEST_ARGS.values())))


def _typed_revit_tools() -> list[str]:
    return sorted(
        t.name
        for t in TOOLS
        if t.status == "implemented" and t.name in typed.ARGS and "revit" in t.hosts
    )


async def test_every_typed_tool_is_played_once_and_no_write_can_be_kept() -> None:
    revit = FakeRevit(fail="create_level")
    report = await st.selftest_tools(revit, stamp="120000")
    by_name = {c.name: c for c in report.checks}
    names = [c.name for c in report.checks if c.name not in ("probe",)]
    assert len(names) == len(set(names))
    for tool in _typed_revit_tools():
        assert tool in by_name, tool
    assert by_name["probe"].status == "ok"
    assert by_name["create_material"].status == "ok"
    assert "rolled_back (dry_run)" in by_name["create_material"].detail
    assert by_name["list_levels"].status == "ok"
    assert by_name["create_level"].status == "failed"
    assert "AttributeError" in by_name["create_level"].detail
    assert by_name["bind_shared_parameter"].status == "refused"  # expected by the table
    assert by_name["import_cad"].status == "refused"  # BAD_REQUEST before sending
    assert by_name["acquire_shared_coordinates"].status == "skipped"  # no link here
    assert "no link" in by_name["acquire_shared_coordinates"].detail
    assert by_name["activate_view"].status == "skipped"
    for op, args in revit.calls:
        if op == "tool" and get(args["name"]).risk == "never_auto":
            assert args["dry_run"] is True and args["policy"] == "auto", args
    assert all(a.get("dry_run") is not False for _op, a in revit.calls)
    assert report.to_dict()["summary"]["failed"] == 1


async def test_list_keynotes_is_skipped_on_a_model_without_a_keynote_table() -> None:
    # Recette T6, T-3: a project with no (loaded) keynote table is not a failure of the tool.
    class NoKeynotes(FakeRevit):
        async def call(self, op: str, args: dict[str, Any] | None = None, **kw: Any) -> dict:
            if op == "tool" and (args or {}).get("name") == "list_keynotes":
                raise RiftError("SCRIPT_ERROR", "the document has no keynote table")
            out = await super().call(op, args, **kw)
            if op == "run":
                out["result"]["result"]["keynote_table"] = None
            return out

    report = await st.selftest_tools(NoKeynotes(), only=["list_keynotes"], stamp="1")
    check = next(c for c in report.checks if c.name == "list_keynotes")
    assert check.status == "skipped", check
    assert "no keynote_table" in check.detail

    played = await st.selftest_tools(FakeRevit(), only=["list_keynotes"], stamp="1")
    assert next(c for c in played.checks if c.name == "list_keynotes").status == "ok"


async def test_a_receipt_that_says_committed_fails_the_tool() -> None:
    revit = FakeRevit()
    revit.commit = True
    report = await st.selftest_tools(revit, only=["create_material"], stamp="1")
    check = next(c for c in report.checks if c.name == "create_material")
    assert check.status == "failed" and "KEPT" in check.detail


async def test_nothing_is_played_outside_a_sandbox_copy() -> None:
    revit = FakeRevit(doc_class="reference")
    report = await st.selftest_tools(revit)
    assert [c.status for c in report.checks] == ["failed"]
    assert "SANDBOX" in report.checks[0].detail
    assert [op for op, _ in revit.calls] == ["context"]


async def test_the_table_cannot_ask_for_a_kept_change() -> None:
    revit = FakeRevit()
    probe = {"name": "x {stamp}", "dry_run": False, "policy": "ask"}
    out = await st.dry_run_call(revit, "create_material", st.resolve(probe, {}, "1"), "D")
    assert out["dry_run"] is None or out["dry_run"] is not False
    sent = revit.calls[-1][1]
    assert sent["dry_run"] is True and sent["policy"] == "auto"
    assert sent["inputs"] == {"name": "x 1"}


def test_the_table_names_typed_tools_and_their_own_arguments() -> None:
    for name, entry in st.table().items():
        assert name in typed.ARGS, name
        declared = {a[0] for a in typed.ARGS[name]}
        for key in entry:
            assert key in declared or key in st.CONTROL_KEYS, (name, key)


def test_every_tool_before_m8_that_needs_arguments_has_its_selftest_arguments() -> None:
    entries = st.table()
    missing = [
        t.name
        for t in TOOLS
        if t.wave != "M8"
        and t.status == "implemented"
        and t.name in typed.ARGS
        and "revit" in t.hosts
        and any(a[2] is REQUIRED for a in typed.ARGS[t.name])
        and t.name not in entries
    ]
    assert missing == []


def test_the_probe_answers_every_reference_the_table_uses() -> None:
    # the two schedule field names come from the schedule tools (Heimdall refuses GetField)
    for key in PROBE_KEYS:
        if key in ("schedule_field", "schedulable_field"):
            continue
        assert f'"{key}":' in st.PROBE, key
    assert "GetField" not in st.PROBE


def test_the_schedule_fields_of_the_selftest_come_from_the_schedule_tools() -> None:
    class Schedules:
        def __init__(self) -> None:
            self.asked: list[str] = []

        async def call(self, op: str, args: dict[str, Any] | None = None, **_kw: Any) -> dict:
            assert op == "tool", op
            self.asked.append((args or {})["name"])
            return {"result": {"outcome": "ok", "result": {"fields": [{"name": "Mark"}]}}}

    client = Schedules()
    refs: dict[str, Any] = {"schedule": 12}
    anyio.run(st._schedule_fields, client, refs)
    assert client.asked == ["get_schedule_definition", "get_schedulable_fields"]
    assert refs["schedule_field"] == "Mark" and refs["schedulable_field"] == "Mark"
    none: dict[str, Any] = {"schedule": None}
    anyio.run(st._schedule_fields, client, none)
    assert "schedule_field" not in none


def test_the_probe_is_a_query_the_lint_lets_through() -> None:
    from rift_mcp.lint import lint

    report = lint(st.PROBE)
    assert not report.errors, report.to_dict()
    compile(st.PROBE, "<probe>", "exec")  # Python 3 syntax, as IronPython 3.4 reads it


def test_the_cli_refuses_tools_with_write_or_keep(capsys: pytest.CaptureFixture[str]) -> None:
    from rift_mcp.cli import main

    assert main(["selftest", "--tools", "--write"]) == 2
    assert "dry run" in capsys.readouterr().err


async def test_the_fragment_selftest_check_lists_the_jobs() -> None:
    from rift_mcp.fragment import SelftestContext
    from rift_mcp.selftest import Report, run_fragment_checks

    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("job", _ok({"jobs": [], "count": 0}))
    report = Report()
    ctx = SelftestContext(_client(addin), "T", "1", sandbox=False, write=False, keep=False)
    await run_fragment_checks(report, ctx, reliability.FRAGMENT)
    assert [(c.name, c.status) for c in report.checks] == [("reliability.jobs_listed", "ok")]
