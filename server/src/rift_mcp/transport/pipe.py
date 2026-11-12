# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Synchronous named-pipe client (ADR-001). One connection per request, as the add-in expects.

Proven by prototype P-D3: ``open(pipe_path(name), 'r+b', buffering=0)``,
GetNamedPipeServerProcessId through ctypes, ERROR_PIPE_BUSY handled with WaitNamedPipe.

M8 (reliability): a stalled add-in cannot hold this thread forever. Writing the request and
reading the answer run under a deadline (the envelope's ``timeout_s`` plus
:data:`READ_MARGIN_S`); past it the blocking I/O is cancelled (``CancelSynchronousIo``) and the
call fails with :class:`PipeError`. A failure before the request was written (no pipe, busy,
another process behind the name) is a :class:`NotDelivered`: the add-in cannot have run it, so
the caller may send it again, elsewhere.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import errno
import json
import msvcrt
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

from . import frames, signing

ERROR_PIPE_BUSY = 231
#: Time the add-in may take beyond the envelope's ``timeout_s`` before this client gives up on a
#: frame: the wait for Revit to start the job (``start_timeout_s``, 30 s by default), the result's
#: conversion and journal, the pipe itself.
READ_MARGIN_S = 90.0
#: Deadline of an unsigned health frame.
HEALTH_TIMEOUT_S = 10.0
THREAD_TERMINATE = 0x0001

if sys.platform == "win32":  # pragma: no branch
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.GetNamedPipeServerProcessId.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    _k32.GetNamedPipeServerProcessId.restype = wt.BOOL
    _k32.WaitNamedPipeW.argtypes = [wt.LPCWSTR, wt.DWORD]
    _k32.WaitNamedPipeW.restype = wt.BOOL
    _k32.OpenThread.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _k32.OpenThread.restype = wt.HANDLE
    _k32.CancelSynchronousIo.argtypes = [wt.HANDLE]
    _k32.CancelSynchronousIo.restype = wt.BOOL
    _k32.CloseHandle.argtypes = [wt.HANDLE]
    _k32.CloseHandle.restype = wt.BOOL
    _k32.GetCurrentThreadId.argtypes = []
    _k32.GetCurrentThreadId.restype = wt.DWORD


class PipeError(OSError):
    """Transport failure (busy, closed, malformed frame)."""


class ProofError(PipeError):
    """The response proof did not verify: the peer does not hold the secret."""


class NotDelivered(PipeError):
    """The request was never written to the add-in (no pipe, busy, another process behind the
    name): nothing can have run, so it may be sent again. ``str(exc)`` is a protocol code
    (``TARGET_BUSY``, ``TARGET_CHANGED``) or a reason."""


class Deadline:
    """Cancels the calling thread's blocking pipe I/O once ``seconds`` have passed.

    ``CancelSynchronousIo`` aborts a ``ReadFile`` or ``WriteFile`` in progress on that thread; the
    timer fires again every 200 ms until the block ends, so an operation that started just after
    a cancellation is cancelled too. ``expired`` tells the caller why its I/O failed.
    """

    def __init__(self, seconds: float) -> None:
        self.seconds = max(0.05, float(seconds))
        self.expired = False
        self._lock = threading.Lock()
        self._active = False
        self._thread: Any = None
        self._timer: threading.Timer | None = None

    def __enter__(self) -> Deadline:
        self._thread = _k32.OpenThread(THREAD_TERMINATE, False, _k32.GetCurrentThreadId())
        with self._lock:
            self._active = True
            self._arm(self.seconds)
        return self

    def _arm(self, delay: float) -> None:
        timer = threading.Timer(delay, self._fire)
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _fire(self) -> None:
        with self._lock:
            if not self._active:
                return
            self.expired = True
            if self._thread:
                _k32.CancelSynchronousIo(self._thread)
            self._arm(0.2)

    def __exit__(self, *_exc: object) -> None:
        with self._lock:
            self._active = False
            if self._timer is not None:
                self._timer.cancel()
        if self._thread:
            _k32.CloseHandle(self._thread)
            self._thread = None


@dataclass(frozen=True, slots=True)
class PipeResponse:
    body: dict[str, Any]
    raw: bytes
    proof_verified: bool
    server_pid: int


def pipe_path(name: str) -> str:
    return r"\\.\pipe" + "\\" + name


def _is_busy(exc: OSError) -> bool:
    """ERROR_PIPE_BUSY: the single instance serves another client or is between two connections.

    ``open`` goes through the C runtime, which maps ERROR_PIPE_BUSY to EINVAL without a
    ``winerror``: both forms mean "busy" for a pipe path.
    """
    return getattr(exc, "winerror", None) == ERROR_PIPE_BUSY or (
        getattr(exc, "winerror", None) is None and exc.errno == errno.EINVAL
    )


def _open(path: str, wait_ms: int = 2000):
    deadline = time.monotonic() + wait_ms / 1000
    while True:
        try:
            return open(path, "r+b", buffering=0)  # noqa: SIM115 - caller closes
        except OSError as exc:
            if not _is_busy(exc):
                raise
            if time.monotonic() >= deadline:
                raise NotDelivered("TARGET_BUSY") from exc
            # WaitNamedPipe returns at once while the server is between DisconnectNamedPipe and
            # ConnectNamedPipe; the short sleep keeps the retry loop from spinning.
            _k32.WaitNamedPipeW(path, 500)
            time.sleep(0.005)


def _connect(name: str):
    """Opens the pipe; any failure here is :class:`NotDelivered` (nothing was written)."""
    try:
        return _open(pipe_path(name))
    except NotDelivered:
        raise
    except OSError as exc:
        raise NotDelivered(f"cannot open the pipe: {exc}") from exc


def server_pid(fileobj) -> int:
    pid = wt.DWORD()
    handle = wt.HANDLE(msvcrt.get_osfhandle(fileobj.fileno()))
    if not _k32.GetNamedPipeServerProcessId(handle, ctypes.byref(pid)):
        raise ctypes.WinError(ctypes.get_last_error())
    return pid.value


def _read_exactly(fileobj, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = fileobj.read(n - len(buf))
        if not chunk:
            raise PipeError("short read")
        buf += chunk
    return bytes(buf)


def _read_header(fileobj) -> bytes:
    line = bytearray()
    while len(line) <= signing.MAX_HEADER_BYTES:
        b = fileobj.read(1)
        if not b:
            raise PipeError("eof in header")
        if b == b"\n":
            return bytes(line)
        line += b
    raise PipeError("header too long")


def _timed_out(deadline: Deadline) -> PipeError:
    return PipeError(
        f"no answer from the add-in within {deadline.seconds:.0f} s: the read was abandoned "
        "(the request may still be running in Revit)"
    )


def health(name: str, timeout_s: float = HEALTH_TIMEOUT_S) -> PipeResponse:
    """Unsigned health frame: returns the add-in's protocol version and pid."""
    with _connect(name) as f:
        pid = server_pid(f)
        deadline = Deadline(timeout_s)
        try:
            with deadline:
                f.write(frames.health_header())
                header = frames.parse_response_header(_read_header(f))
                raw = _read_exactly(f, header.length)
        except OSError as exc:
            if deadline.expired:
                raise _timed_out(deadline) from exc
            raise
    return PipeResponse(json.loads(raw), raw, False, pid)


def call(
    name: str, secret: bytes, body: dict[str, Any], *, expected_pid: int | None = None
) -> PipeResponse:
    """One signed request/response. Raises :class:`ProofError` when the response proof does not
    verify, :class:`NotDelivered` when nothing was written, :class:`PipeError` when the add-in did
    not answer within the envelope's ``timeout_s`` plus :data:`READ_MARGIN_S`."""
    raw_body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw_body) > signing.MAX_BODY_BYTES:
        raise NotDelivered("PAYLOAD_TOO_LARGE")
    ts = int(time.time())
    nonce = signing.new_nonce()
    mac = signing.compute_mac(secret, ts, nonce, raw_body)
    header = frames.RequestHeader(ts, nonce, mac, len(raw_body))
    limit = float(body.get("timeout_s") or 60) + READ_MARGIN_S
    with _connect(name) as f:
        try:
            pid = server_pid(f)
        except OSError as exc:
            raise NotDelivered(f"cannot identify the pipe server: {exc}") from exc
        if expected_pid is not None and pid != expected_pid:
            raise NotDelivered("TARGET_CHANGED")
        deadline = Deadline(limit)
        try:
            with deadline:
                f.write(header.encode() + raw_body)
                resp_header = frames.parse_response_header(_read_header(f))
                raw = _read_exactly(f, resp_header.length)
        except OSError as exc:
            if deadline.expired:
                raise _timed_out(deadline) from exc
            raise
    if resp_header.proof is None or not signing.verify_proof(secret, mac, raw, resp_header.proof):
        raise ProofError("response proof mismatch")
    return PipeResponse(json.loads(raw), raw, True, pid)
