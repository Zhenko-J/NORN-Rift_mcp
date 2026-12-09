# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Support bundle: the RIFT journals of this machine in one zip (``rift-mcp export-logs``).

What goes in, from the data folder (``%LOCALAPPDATA%\\rift`` or ``RIFT_HOME``), limited to the
last ``days`` days:

- ``logs/*.log`` — the add-in logs (one per Revit or AutoCAD process);
- ``runs/runs-index.jsonl`` and the ``runs/<utc>-<run_id>/`` folders (script, request,
  response, large results) — already redacted by the add-in (ADR-005);
- ``history/*.jsonl`` — the change receipts of each document;
- ``config.json`` and ``instances/*.json`` (the discovery records, versions of the add-ins);
- ``manifest.json`` — versions, export date, what was kept and left out.

What never goes in: ``instances/*.key`` (session keys), ``private-terms.txt``, ``baked/``.

Every text file is redacted again on the way into the zip: the Windows user name becomes
``<USER>`` and the machine name ``<HOST>``, case-insensitively, as the add-in does. The file
name carries no user or machine name. Nothing is deleted or changed in the data folder.
"""

from __future__ import annotations

import json
import os
import platform
import socket
import sys
import zipfile
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import PROTOCOL_VERSION, __version__
from .discovery import data_root

USER_MARK = "<USER>"
HOST_MARK = "<HOST>"

#: Files and folders of the data folder that never leave the machine.
EXCLUDED = ("instances/*.key", "private-terms.txt", "baked/")

_TEXT_SUFFIXES = {".log", ".json", ".jsonl", ".txt", ".py", ".cs", ".csv", ".md"}


def redact(text: str, names: Iterable[tuple[str | None, str]]) -> str:
    """Replaces each name (case-insensitively) by its mark; names shorter than 2 are skipped."""
    for name, mark in names:
        value = (name or "").strip()
        if len(value) < 2:
            continue
        lowered = text.lower()
        needle = value.lower()
        if needle not in lowered:
            continue
        out: list[str] = []
        start = 0
        while True:
            i = lowered.find(needle, start)
            if i < 0:
                break
            out.append(text[start:i])
            out.append(mark)
            start = i + len(needle)
        out.append(text[start:])
        text = "".join(out)
    return text


def _names(user: str | None, host: str | None) -> list[tuple[str | None, str]]:
    user = user if user is not None else os.environ.get("USERNAME") or os.environ.get("USER")
    if host is None:
        host = os.environ.get("COMPUTERNAME") or socket.gethostname()
    return [(user, USER_MARK), (host, HOST_MARK)]


def _run_started(folder: str) -> datetime | None:
    try:
        return datetime.strptime(folder[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _utc_of(line: str) -> datetime | None:
    try:
        value = json.loads(line).get("utc")
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except (ValueError, AttributeError):
        return None


def _mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)


def default_out_dir() -> Path:
    """The Desktop when there is one, else ``<data folder>/exports``."""
    desktop = Path.home() / "Desktop"
    return desktop if desktop.is_dir() else data_root() / "exports"


def export_logs(
    days: int = 7,
    out_dir: str | Path | None = None,
    *,
    root: Path | None = None,
    now: datetime | None = None,
    user: str | None = None,
    host: str | None = None,
    since: datetime | None = None,
    zip_name: str | None = None,
    source: str | None = None,
) -> dict[str, Any]:
    """Writes ``rift-logs-<utc>.zip`` into ``out_dir`` and returns what it holds.

    ``since`` (the field share, ``share.py``) replaces the ``days`` window by a start time;
    ``zip_name`` names the file; ``source`` is written into the manifest (the machine label)."""
    if days < 1:
        raise ValueError("days must be 1 or more")
    base = Path(root or data_root())
    now = now or datetime.now(UTC)
    cutoff = since if since is not None else now - timedelta(days=days)
    names = _names(user, host)
    target_dir = Path(out_dir) if out_dir else default_out_dir()
    if not target_dir.is_absolute():
        raise ValueError(f"the output folder must be an absolute path: {target_dir}")
    target_dir.mkdir(parents=True, exist_ok=True)
    zip_path = target_dir / (zip_name or f"rift-logs-{now.strftime('%Y%m%dT%H%M%SZ')}.zip")

    counts = {"logs": 0, "runs": 0, "history": 0, "instances": 0, "config": 0}
    skipped: list[str] = []

    def add_text(zf: zipfile.ZipFile, arc: str, text: str) -> None:
        zf.writestr(arc, redact(text, names))

    def add_file(zf: zipfile.ZipFile, path: Path, arc: str) -> bool:
        try:
            if path.suffix.lower() in _TEXT_SUFFIXES:
                add_text(zf, arc, path.read_text(encoding="utf-8-sig", errors="replace"))
            else:
                zf.write(path, arc)
            return True
        except OSError as exc:
            skipped.append(f"{arc}: {exc}")
            return False

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        logs = base / "logs"
        if logs.is_dir():
            for path in sorted(logs.glob("*.log")):
                if _mtime(path) >= cutoff and add_file(zf, path, f"logs/{path.name}"):
                    counts["logs"] += 1

        runs = base / "runs"
        if runs.is_dir():
            index = runs / "runs-index.jsonl"
            if index.is_file():
                kept = [
                    line
                    for line in index.read_text(encoding="utf-8", errors="replace").splitlines()
                    if line.strip() and ((_utc_of(line) or now) >= cutoff)
                ]
                add_text(zf, "runs/runs-index.jsonl", "\n".join(kept) + ("\n" if kept else ""))
            for folder in sorted(p for p in runs.iterdir() if p.is_dir()):
                started = _run_started(folder.name) or _mtime(folder)
                if started < cutoff:
                    continue
                for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                    add_file(zf, path, f"runs/{folder.name}/{path.relative_to(folder).as_posix()}")
                counts["runs"] += 1

        history = base / "history"
        if history.is_dir():
            for path in sorted(history.glob("*.jsonl")):
                if _mtime(path) >= cutoff and add_file(zf, path, f"history/{path.name}"):
                    counts["history"] += 1

        instances = base / "instances"
        if instances.is_dir():
            for path in sorted(instances.glob("*.json")):
                if add_file(zf, path, f"instances/{path.name}"):
                    counts["instances"] += 1

        config = base / "config.json"
        if config.is_file() and add_file(zf, config, "config.json"):
            counts["config"] = 1

        manifest = {
            "kind": "rift-logs",
            "exported_utc": now.isoformat(),
            "days": days,
            "since_utc": cutoff.isoformat(),
            "rift_mcp": __version__,
            "protocol": PROTOCOL_VERSION,
            "python": sys.version.split()[0],
            "os": f"{platform.system()} {platform.release()} {platform.version()}",
            "counts": counts,
            "excluded": list(EXCLUDED),
            "redaction": {"user": USER_MARK, "machine": HOST_MARK},
            "skipped": skipped,
        }
        if source:
            manifest["source"] = source
        add_text(zf, "manifest.json", json.dumps(manifest, indent=2))

    return {
        "ok": True,
        "path": str(zip_path),
        "bytes": zip_path.stat().st_size,
        "days": days,
        "counts": counts,
        "excluded": list(EXCLUDED),
        "skipped": skipped,
    }
