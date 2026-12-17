# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The same failure, sent again.

A call that failed because of what it asks (a script error, a write in a query, a bad argument)
fails the same way when it is sent again unchanged. The server remembers, for the session and for
a bounded number of calls, the fingerprint of each such call (tool, operation, arguments,
document) with the failure it met. When the same call fails again with the same failure, the
error details say so under ``same_failure``::

    {"times": 2, "run_id": "<run of the first failure, when it had one>",
     "note": "same failure as run <id>: ... change the approach, do not send it again"}

Only failures that depend on the call are remembered (:data:`REPEATABLE`). A busy answer, a
lease held by another client, a mode to choose or an agreement to give are answered by sending
the call again, so they never carry the note. A call that succeeds is forgotten.
"""

from __future__ import annotations

import hashlib
import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from .errors import RiftError
from .mode import fingerprint

#: Codes of a failure caused by the call itself: sent again unchanged, it fails again.
REPEATABLE = frozenset({"SCRIPT_ERROR", "WRITE_IN_QUERY", "BAD_REQUEST", "OTHER_DOCUMENT_WRITE"})
#: Failed calls remembered per client (the oldest is forgotten first).
MAX_REMEMBERED = 64
#: The key of the note in the error details.
KEY = "same_failure"

# An element created and rolled back gets a new id at each try: numbers do not tell failures apart.
_NUMBER = re.compile(r"\d+")


@dataclass
class _Failure:
    signature: str
    run_id: str | None
    times: int = 1


def call_key(
    tool: str | None,
    op: str,
    args: dict[str, Any] | None,
    expected_document: dict[str, Any] | None,
) -> str:
    """The fingerprint of a call: the tool, and what :func:`rift_mcp.mode.fingerprint` keeps of
    the operation, its arguments and its document (``dry_run``, ``timeout_s`` and the like are
    left out: they do not change why a call fails)."""
    return f"{tool or op}:{fingerprint(op, args or {}, expected_document)}"


def _signature(exc: RiftError) -> str:
    """What makes two failures the same: the code and the messages, numbers folded."""
    parts = [exc.code, exc.message]
    error = exc.details.get("error") if isinstance(exc.details, dict) else None
    if isinstance(error, dict):
        parts += [str(error.get("type") or ""), str(error.get("message") or "")]
    text = _NUMBER.sub("#", " ".join(" ".join(parts).split()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _run_id(exc: RiftError) -> str | None:
    details = exc.details if isinstance(exc.details, dict) else {}
    value = details.get("run_id")
    if value is None and isinstance(details.get("run"), dict):
        value = details["run"].get("run_id")
    return str(value) if value else None


class FailureMemory:
    """The failed calls of one client, newest last, at most ``limit``."""

    def __init__(self, limit: int = MAX_REMEMBERED) -> None:
        self._limit = max(1, limit)
        self._seen: OrderedDict[str, _Failure] = OrderedDict()

    def __len__(self) -> int:
        return len(self._seen)

    def failed(self, key: str, exc: RiftError) -> RiftError:
        """Records the failure of the call ``key`` and returns ``exc``, with the note in its
        details when this call already failed the same way."""
        if exc.code not in REPEATABLE:
            return exc
        signature = _signature(exc)
        known = self._seen.get(key)
        if known is None or known.signature != signature:
            self._seen[key] = _Failure(signature, _run_id(exc))
            self._seen.move_to_end(key)
            while len(self._seen) > self._limit:
                self._seen.popitem(last=False)
            return exc
        known.times += 1
        self._seen.move_to_end(key)
        earlier = f"run {known.run_id}" if known.run_id else "the earlier call"
        note: dict[str, Any] = {
            "times": known.times,
            "note": f"same failure as {earlier}: this call has now failed {known.times} times "
            "with the same arguments and the same message. Change the approach (the script, "
            "the arguments or the tool); do not send it again unchanged",
        }
        if known.run_id:
            note["run_id"] = known.run_id
        exc.details = {**(exc.details if isinstance(exc.details, dict) else {}), KEY: note}
        return exc

    def succeeded(self, key: str) -> None:
        """A call that went through is no longer a failure to remember."""
        self._seen.pop(key, None)
