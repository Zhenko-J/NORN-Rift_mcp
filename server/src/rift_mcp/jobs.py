# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The calls this server is waiting on, and the add-in job behind each one (M8, reliability).

A request that runs on Revit's API thread becomes a job: the add-in answers ``accepted
{job_id}`` once the pipe hold (a couple of seconds) is over, and the client polls ``op: job``
until the job ends. While a tool call waits there, its job id lives only in this server, so the
board records it: ``list_jobs`` shows every waiting call (tool, age, job id, progress) and
``cancel_job`` with that id stops the job from another call. The pipe is released between two
polls, so the cancellation goes through.
"""

from __future__ import annotations

import contextvars
import itertools
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Waiting:
    """One call waiting on the add-in."""

    call: int
    pid: int
    op: str
    tool: str | None
    started: float
    scope: Any = None
    job_id: str | None = None
    state: str = "sent"
    progress: int | None = None
    message: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, now: float) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tool": self.tool or self.op,
            "op": self.op,
            "pid": self.pid,
            "job_id": self.job_id,
            "state": self.state,
            "age_s": round(max(0.0, now - self.started), 1),
        }
        if self.progress is not None:
            out["progress"] = self.progress
        if self.message:
            out["message"] = self.message
        return out


class JobBoard:
    """Thread-safe: client calls run in worker threads, ``list_jobs`` in the event loop."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._calls: dict[int, Waiting] = {}
        self._ids = itertools.count(1)

    def open(self, pid: int, op: str, tool: str | None, scope: Any = None) -> Waiting:
        entry = Waiting(next(self._ids), pid, op, tool, self._clock(), scope)
        with self._lock:
            self._calls[entry.call] = entry
        return entry

    def update(
        self,
        entry: Waiting,
        *,
        job_id: str | None = None,
        state: str | None = None,
        progress: Any = None,
        message: Any = None,
    ) -> None:
        with self._lock:
            if job_id:
                entry.job_id = job_id
            if state:
                entry.state = state
            if isinstance(progress, int | float) and not isinstance(progress, bool):
                entry.progress = int(progress)
            if isinstance(message, str) and message.strip():
                entry.message = message.strip()[:200]

    def close(self, entry: Waiting) -> None:
        with self._lock:
            self._calls.pop(entry.call, None)

    def snapshot(self, scope: Any = None) -> list[dict[str, Any]]:
        """The waiting calls, oldest first; only those of ``scope`` when it is given."""
        now = self._clock()
        with self._lock:
            entries = sorted(self._calls.values(), key=lambda e: e.started)
            return [e.to_dict(now) for e in entries if scope is None or e.scope is scope]

    def pid_of(self, job_id: str) -> int | None:
        """The Revit instance a job id belongs to, when a call of this server waits on it."""
        with self._lock:
            for entry in self._calls.values():
                if entry.job_id == job_id:
                    return entry.pid
        return None


#: The board of this server process (one per MCP session).
BOARD = JobBoard()

#: The MCP tool call a client call belongs to (set by the server around each tool call), so that
#: the progress of its job can be reported to that call.
CALL_SCOPE: contextvars.ContextVar[Any] = contextvars.ContextVar("rift_call_scope", default=None)
