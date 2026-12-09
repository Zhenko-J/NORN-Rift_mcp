# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Field share (ADR-047): each machine pushes its new journals to a shared folder by itself.

RIFT runs on several machines; what goes wrong on one of them (Revit failures, script errors,
refusals, timeouts) should reach whoever improves RIFT without anyone copying folders by hand.

- ``share.json`` in the data folder names the shared folder (``dir``) and, optionally, a
  ``label`` for this machine; the ``RIFT_SHARE_DIR`` environment variable is used when the file
  names no folder (an installer can set it for every user of a machine). Either may hold
  ``%VARIABLE%`` (such as ``%USERPROFILE%``): expanded at each push, written back as given, so
  one setting serves every user.
- ``push`` writes the support zip of ``support.export_logs`` (same content, same redaction, never
  the session keys) for what changed since the last push, into ``<dir>/<label or machine id>/``.
  The machine id is the first 12 hex digits of SHA-256(machine name, user name): stable, and
  neither name leaves the machine.
- The MCP server pushes at start and every hour while it runs, in a background thread that never
  raises; ``rift-mcp share --push`` pushes at once.
- The shared folder itself is never created: when it is missing (a drive not mounted, a share
  offline), nothing is written and the next push takes the whole period again.
- A zip is written as ``.part`` and renamed when complete, so a sync client never uploads half a
  file. Nothing in the data folder is changed except ``share.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .discovery import data_root
from .support import export_logs

SHARE_FILE = "share.json"
ENV_DIR = "RIFT_SHARE_DIR"
#: The first push of a machine takes the journals of this many days (the add-in keeps 14).
FIRST_PUSH_DAYS = 14
#: Each push starts this long before the previous one, so a run that was being written is not lost.
OVERLAP = timedelta(minutes=30)
#: The server does not push more often than this (several sessions may start one after another).
MIN_INTERVAL = timedelta(minutes=15)
#: How often a running server pushes again.
PERIOD_S = 3600

_LABEL_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")


def _root(root: Path | None) -> Path:
    return Path(root or data_root())


def machine_id(user: str | None = None, host: str | None = None) -> str:
    user = user if user is not None else os.environ.get("USERNAME") or os.environ.get("USER") or ""
    host = host if host is not None else os.environ.get("COMPUTERNAME") or socket.gethostname()
    digest = hashlib.sha256(f"{host}\n{user}".lower().encode("utf-8")).hexdigest()
    return digest[:12]


def load(root: Path | None = None) -> dict[str, Any]:
    """The settings: ``dir`` (str or None), ``label``, ``last_push_utc``; never raises."""
    path = _root(root) / SHARE_FILE
    data: dict[str, Any] = {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            data = raw
    except (OSError, ValueError):
        data = {}
    raw_dir = data.get("dir") if isinstance(data.get("dir"), str) and data.get("dir") else None
    folder = _expand(raw_dir or os.environ.get(ENV_DIR) or None)
    label = data.get("label") if isinstance(data.get("label"), str) else None
    last = data.get("last_push_utc")
    last_dt: datetime | None = None
    if isinstance(last, str):
        try:
            last_dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
        except ValueError:
            last_dt = None
    return {"dir": folder, "dir_raw": raw_dir, "label": label or None, "last_push_utc": last_dt}


def _expand(folder: str | None) -> str | None:
    """``%USERPROFILE%``-style variables and ``~`` expanded: one setting serves every user."""
    if not folder:
        return None
    return str(Path(os.path.expandvars(folder)).expanduser())


def _save(root: Path | None, settings: dict[str, Any]) -> None:
    base = _root(root)
    base.mkdir(parents=True, exist_ok=True)
    last = settings.get("last_push_utc")
    data = {
        "dir": settings.get("dir_raw"),
        "label": settings.get("label"),
        "last_push_utc": last.isoformat() if isinstance(last, datetime) else None,
    }
    tmp = base / (SHARE_FILE + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, base / SHARE_FILE)


def check_label(label: str) -> str:
    label = label.strip()
    if not (1 <= len(label) <= 40) or not set(label) <= _LABEL_CHARS or label.startswith("."):
        raise ValueError("label: 1 to 40 letters, digits, '-', '_' or '.', not starting with '.'")
    return label


def configure(
    folder: str | None = None,
    label: str | None = None,
    *,
    off: bool = False,
    root: Path | None = None,
) -> dict[str, Any]:
    """Sets (or with ``off`` clears) the shared folder and the label; returns the settings."""
    settings = load(root)  # dir_raw: the file's own value, never the environment variable
    if off:
        settings["dir_raw"] = None
    if folder is not None:
        path = Path(_expand(folder) or "")
        if not path.is_absolute() or "%" in str(path):
            raise ValueError(f"the shared folder must be an absolute path: {folder}")
        settings["dir_raw"] = folder.strip()  # kept as given, variables included
        settings["last_push_utc"] = None  # a new folder gets the whole period
    if label is not None:
        settings["label"] = check_label(label) if label.strip() else None
    _save(root, settings)
    return status(root)


def status(root: Path | None = None) -> dict[str, Any]:
    settings = load(root)
    folder = settings["dir"]
    last = settings["last_push_utc"]
    return {
        "dir": folder,
        "from_env": bool(folder) and not settings["dir_raw"],
        "reachable": bool(folder) and Path(folder).is_dir(),
        "source": settings["label"] or machine_id(),
        "last_push_utc": last.isoformat() if last else None,
    }


def push(
    *,
    root: Path | None = None,
    now: datetime | None = None,
    user: str | None = None,
    host: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Pushes what changed since the last push; returns ``pushed`` and why or where."""
    now = now or datetime.now(UTC)
    settings = load(root)
    folder = settings["dir"]
    if not folder:
        return {"ok": True, "pushed": False, "reason": "no shared folder (rift-mcp share --dir)"}
    share = Path(folder)
    if not share.is_absolute():
        return {
            "ok": False,
            "pushed": False,
            "reason": f"the shared folder is not absolute: {folder}",
        }
    if not share.is_dir():
        return {
            "ok": False,
            "pushed": False,
            "reason": f"the shared folder is not reachable: {folder}",
        }
    last = settings["last_push_utc"]
    if not force and last is not None and now - last < MIN_INTERVAL:
        return {"ok": True, "pushed": False, "reason": "pushed less than 15 minutes ago"}
    since = (last - OVERLAP) if last is not None else now - timedelta(days=FIRST_PUSH_DAYS)
    source = settings["label"] or machine_id(user, host)
    target = share / source
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    final = target / f"rift-logs-{stamp}.zip"
    part_name = f"rift-logs-{stamp}.zip.part"
    report = export_logs(
        FIRST_PUSH_DAYS,
        target,
        root=root,
        now=now,
        user=user,
        host=host,
        since=since,
        zip_name=part_name,
        source=source,
    )
    part = Path(report["path"])
    counts = report["counts"]
    if not (counts["logs"] or counts["runs"] or counts["history"]):
        part.unlink(missing_ok=True)  # the zip this call has just written, nothing else
        settings["last_push_utc"] = now
        _save(root, settings)
        return {"ok": True, "pushed": False, "reason": "nothing new", "source": source}
    os.replace(part, final)
    settings["last_push_utc"] = now
    _save(root, settings)
    return {
        "ok": True,
        "pushed": True,
        "path": str(final),
        "bytes": final.stat().st_size,
        "since_utc": since.isoformat(),
        "source": source,
        "counts": counts,
    }


def push_quietly() -> None:
    """One push that never raises; a failure is one line on stderr (the stdio channel is stdout)."""
    try:
        result = push()
    except Exception as exc:  # noqa: BLE001 - the share must never stop the server
        print(f"rift-mcp share: push failed ({type(exc).__name__}: {exc})", file=sys.stderr)
        return
    if not result.get("ok"):
        print(f"rift-mcp share: {result.get('reason')}", file=sys.stderr)


def start_background(stop: threading.Event | None = None) -> threading.Thread | None:
    """Pushes now and every hour in a daemon thread; does nothing when no folder is set."""
    try:
        if not load()["dir"]:
            return None
    except Exception:  # noqa: BLE001
        return None
    stop = stop or threading.Event()

    def loop() -> None:
        while True:
            push_quietly()
            if stop.wait(PERIOD_S):
                return

    thread = threading.Thread(target=loop, name="rift-share", daemon=True)
    thread.start()
    return thread
