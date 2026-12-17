# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The server's view of one Revit instance.

Before the first request the target is verified (pid alive and created at the time written in
the discovery file, ADR-002), then the lease is taken (ADR-004). The add-in renews the lease on
every signed request; the client takes it again when it stayed idle past the lease. Protocol
errors are raised as :class:`RiftError`.

After ten consecutive authentication failures the add-in rotates its secret and increments the
generation in the discovery file (ADR-002/003). A client that still signs with the old secret
gets ``UNAUTHORIZED`` signed with the new one, which its proof check rejects: in both cases the
client re-reads the discovery and key files once and retries when the secret changed.

M8 (reliability):

- The add-in holds the pipe at most :data:`HOLD_S` seconds per request; a longer job answers
  ``accepted {job_id}`` and is polled in slices of :data:`JOB_POLL_S` seconds, the pipe free in
  between. Every waiting call and its job id are on :data:`rift_mcp.jobs.BOARD`, so that
  ``list_jobs`` shows them and ``cancel_job`` reaches the add-in while the call still waits.
- One exchange at a time per client (a lock), so that a cancellation sent by a second call waits
  for the current poll instead of finding the single pipe instance busy.
- A failure before anything was written (pipe gone, pid changed) raises
  :class:`TargetUnreached`; :attr:`RevitClient.exchanges` counts the exchanges that may have
  reached the add-in. The server uses both to rediscover a restarted Revit within the same call,
  never sending twice a request that may already have run.

Precision (pro-grade phase 8):

- A busy pipe is waited for, at most :data:`BUSY_WAIT_S`, before ``TARGET_BUSY`` is answered; a
  busy answer (``TARGET_BUSY``, ``REVIT_BUSY``, ``ACAD_BUSY``) carries ``retry_after_s``.
- A call that fails again the way it already failed, with the same arguments, says so in its
  error details (``same_failure``, :mod:`rift_mcp.repeats`).

The synchronous pipe client (transport/pipe.py, proven by P-D3) is run in a worker thread
so that the asynchronous MCP loop keeps serving stdio.
"""

from __future__ import annotations

import os
import secrets as _secrets
import threading
import time
from collections.abc import Callable
from typing import Any

import anyio

from . import PROTOCOL_VERSION, __version__
from . import discovery as _discovery
from . import jobs as _jobs
from .discovery import Instance
from .errors import RiftError
from .mode import HEIMDALL, HEIMDALL_RULES, ModeState
from .repeats import FailureMemory, call_key
from .transport import pipe

CallFn = Callable[..., pipe.PipeResponse]
ReloadFn = Callable[[Instance], tuple[Instance, bytes] | None]

#: Lease duration granted by the add-in (ADR-004) and the margin under which the client re-leases.
LEASE_S = 60.0
LEASE_MARGIN_S = 10.0
#: Longest time the add-in holds the pipe for one request before answering ``accepted``.
HOLD_S = 2
#: Longest time one ``op: job`` poll holds the pipe.
JOB_POLL_S = 2
#: Pause between two polls: another call of this server (``cancel_job``, ``list_jobs``) gets in.
POLL_GAP_S = 0.05
#: Longest wait for this client's own previous exchange (the add-in may hold a request while
#: Revit has not started its job: ``start_timeout_s``, at most 300 s).
LOCK_WAIT_S = 330.0
#: Ops that never become a job and are not shown on the board.
_UNLISTED = frozenset({"lease", "job", "mode"})
#: Longest time a request waits for the add-in's pipe before answering ``TARGET_BUSY``. The pipe
#: has one instance: while another client (or another call) is being served, opening it fails,
#: and nothing was written, so the request is simply tried again. Counted from the first try; a
#: try already begun (at most 2 s in ``pipe._open``) is allowed to end.
BUSY_WAIT_S = 6.0
#: Pause between two tries for a busy pipe.
BUSY_GAP_S = 0.25
#: ``retry_after_s`` of a busy answer, by code: how long the caller should wait before sending
#: the call again. ``TARGET_BUSY``: the pipe is held at most :data:`HOLD_S` seconds per exchange.
#: ``REVIT_BUSY`` and ``ACAD_BUSY``: the host did not start the job (a dialog, a command in
#: progress), which rarely clears by itself in less. ``SESSION_PENDING``: answered by add-ins
#: older than ADR-037, while the user had not answered the session window. A value the add-in
#: sends itself is kept.
RETRY_AFTER_S = {"TARGET_BUSY": 2, "REVIT_BUSY": 10, "ACAD_BUSY": 10, "SESSION_PENDING": 5}


def busy_details(code: str, details: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """``details`` with ``retry_after_s`` when ``code`` is a busy answer; unchanged otherwise."""
    if code not in RETRY_AFTER_S:
        return details
    out = dict(details or {})
    out.setdefault("retry_after_s", RETRY_AFTER_S[code])
    return out


def reload_from_disk(instance: Instance) -> tuple[Instance, bytes] | None:
    """Re-reads the discovery record and the key file of ``instance`` (None when it vanished)."""
    fresh = _discovery.reload(instance)
    if fresh is None:
        return None
    try:
        return fresh, _discovery.read_secret(fresh)
    except RiftError:
        return None


class TargetUnreached(RiftError):  # noqa: N818 - a RiftError with a protocol code
    """The request was never written to the add-in (``TARGET_LOST``, ``TARGET_CHANGED``,
    ``TARGET_BUSY``): nothing can have run."""

    delivered = False


class RevitClient:
    def __init__(
        self,
        instance: Instance,
        secret: bytes,
        *,
        client_name: str = "rift-mcp",
        client_version: str = __version__,
        call_fn: CallFn = pipe.call,
        alive_fn: Callable[[Instance], bool] = _discovery.verify_alive,
        reload_fn: ReloadFn | None = reload_from_disk,
        clock: Callable[[], float] = time.monotonic,
        board: _jobs.JobBoard | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.instance = instance
        self._secret = secret
        self._call_fn = call_fn
        self._alive_fn = alive_fn
        self._reload_fn = reload_fn
        self._clock = clock
        self._sleep = sleep
        #: The calls that failed because of what they ask, to say so when one is sent again
        #: unchanged and fails the same way (``details.same_failure``).
        self.failures = FailureMemory()
        self.client_name = client_name
        self.client_version = client_version
        self.client_id = f"{client_name}-{os.getpid()}-{int(time.time())}-{_secrets.token_hex(2)}"
        self._verified = False
        self._lease_until: str | None = None
        self._lease_deadline = 0.0
        self.holder: dict[str, Any] | None = None
        self.rotations_seen = 0
        #: ADR-037: the working mode of the MCP session; its mode travels with every request and
        #: its Heimdall guards run before every asynchronous call. None for the CLI and scripts.
        self.modes: ModeState | None = None
        self._seq = 0
        self._seq_lock = threading.Lock()
        self._pipe_lock = threading.Lock()
        #: Exchanges that may have reached the add-in (written, answered or not).
        self.exchanges = 0
        self.board = board if board is not None else _jobs.BOARD

    @property
    def leased(self) -> bool:
        return self._lease_until is not None and self._clock() < self._lease_deadline

    @property
    def generation(self) -> int:
        return self.instance.generation

    def _next_id(self) -> str:
        with self._seq_lock:
            self._seq += 1
            return f"{self.client_id}-{self._seq}"

    # -- target ---------------------------------------------------------------------------

    def verify_target(self) -> None:
        """TARGET_CHANGED unless the pid of the discovery file is the process that wrote it."""
        if self._verified:
            return
        if not self._alive_fn(self.instance):
            raise TargetUnreached(
                "TARGET_CHANGED",
                f"pid {self.instance.pid} is gone or is not the Revit of the discovery file",
                {"pid": self.instance.pid},
            )
        self._verified = True

    def _reload_secret(self) -> bool:
        """Re-reads discovery + key file; True when the secret changed (rotation happened)."""
        if self._reload_fn is None:
            return False
        fresh = self._reload_fn(self.instance)
        if fresh is None:
            return False
        instance, secret = fresh
        changed = secret != self._secret
        self.instance = instance
        self._secret = secret
        if changed:
            self.rotations_seen += 1
        return changed

    # -- transport ------------------------------------------------------------------------

    def _send(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self._call_fn(
                self.instance.pipe, self._secret, body, expected_pid=self.instance.pid
            )
        except pipe.NotDelivered as exc:
            code = str(exc)
            if code in ("TARGET_BUSY", "TARGET_CHANGED", "PAYLOAD_TOO_LARGE"):
                raise TargetUnreached(code) from exc
            raise TargetUnreached("TARGET_LOST", f"cannot reach the add-in: {exc}") from exc
        except pipe.ProofError as exc:
            self.exchanges += 1
            raise _StaleSecret("TARGET_CHANGED", "response proof did not verify") from exc
        except pipe.PipeError as exc:
            self.exchanges += 1
            code = str(exc)
            if code in ("TARGET_BUSY", "TARGET_CHANGED", "PAYLOAD_TOO_LARGE"):
                raise RiftError(code, details=busy_details(code)) from exc
            raise RiftError("TARGET_LOST", f"pipe error: {exc}") from exc
        except OSError as exc:
            self.exchanges += 1
            raise RiftError("TARGET_LOST", f"cannot reach the add-in: {exc}") from exc
        self.exchanges += 1
        if (resp.body.get("error") or {}).get("code") == "UNAUTHORIZED":
            raise _StaleSecret("UNAUTHORIZED", str(resp.body["error"].get("message") or ""))
        return resp.body

    def _send_when_free(self, body: dict[str, Any]) -> dict[str, Any]:
        """:meth:`_send`, tried again while the pipe is busy, for at most :data:`BUSY_WAIT_S`.

        Only a request that was never written is tried again (``TargetUnreached``): the add-in
        cannot have run it. The time waited is the longer of the clock's and of the pauses made,
        so that the wait ends whatever the clock does."""
        started = self._clock()
        paused = 0.0
        while True:
            try:
                return self._send(body)
            except TargetUnreached as exc:
                if exc.code != "TARGET_BUSY":
                    raise
                waited = max(self._clock() - started, paused)
                if waited >= BUSY_WAIT_S:
                    raise TargetUnreached(
                        "TARGET_BUSY",
                        f"the add-in's pipe stayed busy for {waited:.0f} s (another client or "
                        "another call is being served); nothing was sent: call again in a moment",
                        busy_details("TARGET_BUSY", {"waited_s": round(waited, 1)}),
                    ) from exc
                self._sleep(BUSY_GAP_S)
                paused += BUSY_GAP_S

    def _raw_call(self, body: dict[str, Any]) -> dict[str, Any]:
        """One signed exchange; after a rotation, one retry with the re-read secret. One exchange
        at a time per client. A busy pipe is waited for (:meth:`_send_when_free`)."""
        if not self._pipe_lock.acquire(timeout=LOCK_WAIT_S):
            raise TargetUnreached(
                "TARGET_BUSY",
                f"another call of this server held the pipe for {LOCK_WAIT_S:.0f} s",
                busy_details("TARGET_BUSY"),
            )
        try:
            self.verify_target()
            try:
                return self._send_when_free(body)
            except _StaleSecret as stale:
                if not self._reload_secret():
                    raise RiftError(stale.code, stale.message) from None
            # The add-in refused the frame before running anything: a fresh nonce makes it new.
            try:
                return self._send_when_free({**body, "id": self._next_id()})
            except _StaleSecret as stale:
                raise RiftError(stale.code, stale.message) from None
        finally:
            self._pipe_lock.release()

    def _envelope(
        self,
        op: str,
        args: dict[str, Any] | None,
        timeout_s: int,
        tool: str | None = None,
        expected_document: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # session_id is the lease client id: the add-in renews the lease of its holder with it
        # and refuses LEASE_HELD to anyone else; name/version label a holder taking a free lease.
        client: dict[str, Any] = {
            "session_id": self.client_id,
            "name": self.client_name,
            "version": self.client_version,
            # ADR-004: the add-in frees the lease at once when this process has exited.
            "pid": os.getpid(),
        }
        if self.modes is not None and self.modes.mode is not None:
            client["mode"] = self.modes.mode
        if tool:
            # MCP tool name, shown by the in-Revit activity card instead of the op (ADR-023).
            client["tool"] = tool
        envelope: dict[str, Any] = {
            "v": PROTOCOL_VERSION,
            "id": self._next_id(),
            "op": op,
            "timeout_s": timeout_s,
            "client": client,
            "args": args or {},
        }
        if expected_document:
            envelope["expected_document"] = expected_document
        return envelope

    def _check(self, response: dict[str, Any]) -> dict[str, Any]:
        status = response.get("status")
        target = response.get("target")
        if self.modes is not None and isinstance(target, dict) and "mode" in target:
            # ADR-037 revision 2026-10-30: the add-in holds the mode, switched in Revit
            # or in the chat.
            self.modes.sync(target.get("mode"))
        if status in ("ok", "accepted", "running"):
            # Every signed request renewed the lease on the add-in side.
            if self._lease_until is not None:
                self._lease_deadline = self._clock() + LEASE_S - LEASE_MARGIN_S
            return response
        err = response.get("error") or {}
        code = str(err.get("code", "INTERNAL"))
        details = response.get("result") if isinstance(response.get("result"), dict) else None
        if code == "LEASE_HELD":
            self._lease_until = None
            self.holder = (details or {}).get("holder")
        elif code == "PAUSED":
            # The user paused the server in Revit (ADR-029 §2): the add-in revoked the lease.
            # No retry and no automatic re-lease: the next tool call leases again and gets
            # PAUSED again while the pause holds.
            self._lease_until = None
        elif code == "MODE_CHANGED" and self.modes is not None and self.modes.mode == HEIMDALL:
            # ADR-054: the rules of Heimdall arrive when Heimdall comes into force.
            details = {**(details or {}), "rules": HEIMDALL_RULES}
        # A busy answer says how long to wait before calling again.
        raise RiftError(code, str(err.get("message") or code), busy_details(code, details))

    # -- lease ----------------------------------------------------------------------------

    def ensure_lease_sync(self) -> dict[str, Any]:
        """Takes the lease on first use and again when the client stayed idle past it."""
        if self.leased:
            return {"lease_until_utc": self._lease_until, "holder": self.holder}
        body = self._envelope(
            "lease",
            {
                "client_id": self.client_id,
                "client": {
                    "name": self.client_name,
                    "version": self.client_version,
                    "pid": os.getpid(),
                },
            },
            10,
        )
        response = self._check(self._raw_call(body))
        result = response.get("result") or {}
        self._lease_until = result.get("lease_until_utc")
        self.holder = result.get("holder")
        self._lease_deadline = self._clock() + LEASE_S - LEASE_MARGIN_S
        return result

    def release_lease_sync(self) -> bool:
        """Ends the lease when this client holds it, so that the next client does not wait for
        its expiry (ADR-004). Never raises: a client that quits must not fail on the way out."""
        if self._lease_until is None:
            return False
        self._lease_until = None
        body = self._envelope("lease", {"client_id": self.client_id, "release": True}, 5)
        try:
            response = self._check(self._raw_call(body))
        except (RiftError, OSError):
            return False
        return bool((response.get("result") or {}).get("released"))

    # -- calls ----------------------------------------------------------------------------

    def call_sync(
        self,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        timeout_s: int = 60,
        tool: str | None = None,
        wait_s: int | None = None,
        expected_document: dict[str, Any] | None = None,
        scope: Any = None,
        stop: threading.Event | None = None,
    ) -> dict[str, Any]:
        """One request; ``accepted`` is followed by ``job`` polling until ``timeout_s``.

        ``stop``, once set (the MCP client gave the call up), ends the wait: the job is cancelled
        in the add-in and ``CANCELLED`` is raised, so that the host does not go on for nobody.

        ``wait_s`` (default ``timeout_s``) is how long the add-in may hold the pipe before
        answering ``accepted {job_id}``; it is capped at :data:`HOLD_S` (except for ``op: job``,
        whose own ``wait_s`` argument says how long it waits), so that the pipe stays free for
        ``cancel_job`` and ``list_jobs`` while a job runs. ``scope`` tags the board entry (the MCP
        call it belongs to).
        """
        try:
            self.ensure_lease_sync()
        except RiftError as exc:
            # ADR-004 revision 2026-12-07: another client holds the lease. The add-in still admits
            # a read (get_context, a read tool, polling a job) and refuses anything else with
            # LEASE_HELD itself, so the call goes on and the add-in decides.
            if exc.code != "LEASE_HELD":
                raise
        hold = wait_s if wait_s is not None else timeout_s
        if op != "job":
            hold = max(1, min(hold, HOLD_S))
        entry = None if op in _UNLISTED else self.board.open(self.instance.pid, op, tool, scope)
        try:
            envelope = self._envelope(op, args, hold, tool, expected_document)
            response = self._check(self._raw_call(envelope))
            if response.get("status") == "accepted":
                result = response.get("result") or {}
                job_id = str(result.get("job_id"))
                if entry is not None:
                    self.board.update(
                        entry,
                        job_id=job_id,
                        state="queued",
                        progress=result.get("progress"),
                        message=result.get("message"),
                    )
                return self.wait_job_sync(job_id, timeout_s, tool=tool, entry=entry, stop=stop)
            return response
        finally:
            if entry is not None:
                self.board.close(entry)

    def wait_job_sync(
        self,
        job_id: str,
        timeout_s: int,
        *,
        tool: str | None = None,
        entry: _jobs.Waiting | None = None,
        stop: threading.Event | None = None,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + max(timeout_s, 1)
        while True:
            if stop is not None and stop.is_set():
                self._abandon_job(job_id, tool)
                raise RiftError(
                    "CANCELLED",
                    f"the call was given up; job {job_id} was asked to stop",
                    {"job_id": job_id},
                )
            remaining = int(max(1, min(JOB_POLL_S, deadline - time.monotonic())))
            response = self._check(
                self._raw_call(
                    self._envelope(
                        "job", {"job_id": job_id, "wait_s": remaining}, remaining + 5, tool
                    )
                )
            )
            result = response.get("result") or {}
            if result.get("state") == "done":
                return {**response, "result": result.get("result"), "job": {"job_id": job_id}}
            if entry is not None:
                self.board.update(
                    entry,
                    state=str(result.get("state") or "running"),
                    progress=result.get("progress"),
                    message=result.get("message"),
                )
            if time.monotonic() >= deadline:
                # T6 recette T-4: this call's own job outlived the call's deadline. TARGET_BUSY
                # read as another client holding Revit; the job is the caller's, left running.
                state = str(result.get("state") or "running")
                raise RiftError(
                    "TIMEOUT",
                    f"this call's own job {job_id} is still {state} past the call's deadline "
                    f"(not another client): cancel_job {job_id} stops it, list_jobs shows it",
                    {"job_id": job_id, "state": state, "own_job": True},
                )
            # The pipe is free here: a cancel_job or list_jobs of another call goes through.
            time.sleep(POLL_GAP_S)

    def _abandon_job(self, job_id: str, tool: str | None) -> None:
        """Asks the add-in to stop a job nobody waits for any more. Never raises: the caller is
        already on its way out."""
        try:
            self._check(
                self._raw_call(self._envelope("job", {"job_id": job_id, "cancel": True}, 15, tool))
            )
        except (RiftError, OSError):
            pass

    async def ensure_lease(self) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(self.ensure_lease_sync)

    async def call(
        self,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        timeout_s: int = 60,
        tool: str | None = None,
        wait_s: int | None = None,
        expected_document: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self.modes is not None:
            await self.modes.before(op, args, expected_document)
        scope = _jobs.CALL_SCOPE.get()
        # The MCP client may give the call up (the user interrupts it, or its own deadline
        # passes): the await ends at once and the worker thread, told to stop, cancels the job
        # instead of leaving the host busy until the script ends.
        stop = threading.Event()
        try:
            response = await anyio.to_thread.run_sync(
                lambda: self.call_sync(
                    op,
                    args,
                    timeout_s=timeout_s,
                    tool=tool,
                    wait_s=wait_s,
                    expected_document=expected_document,
                    scope=scope,
                    stop=stop,
                ),
                abandon_on_cancel=True,
            )
        except anyio.get_cancelled_exc_class():
            stop.set()
            raise
        except RiftError as exc:
            # The same call failing the same way again says so (details.same_failure).
            self.failures.failed(call_key(tool, op, args, expected_document), exc)
            raise
        self.failures.succeeded(call_key(tool, op, args, expected_document))
        if self.modes is not None:
            self.modes.after(op, args, expected_document, response)
        return response


class _StaleSecret(Exception):
    """UNAUTHORIZED or a failed proof: maybe the add-in rotated its secret."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code
