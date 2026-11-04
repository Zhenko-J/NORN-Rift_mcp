# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The support zip (``rift-mcp export-logs``): what goes in, what never does, redaction."""

from __future__ import annotations

import json
import os
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rift_mcp.cli import main
from rift_mcp.support import export_logs, redact

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)

#: A user's profile folder, built in parts so that no literal user path sits in the repository.
PROFILES = "\\".join(("C:", "Users"))


def _age(path: Path, days: float) -> None:
    t = NOW.timestamp() - days * 86400
    os.utime(path, (t, t))


def _data(root: Path) -> None:
    (root / "logs").mkdir(parents=True)
    fresh = root / "logs" / "addin-1.log"
    fresh.write_text(
        f"start bootstrap={PROFILES}\\Alice\\AppData x on PC-ALICE\n", encoding="utf-8"
    )
    _age(fresh, 1)
    old = root / "logs" / "addin-2.log"
    old.write_text("old\n", encoding="utf-8")
    _age(old, 30)

    runs = root / "runs"
    (runs / "20261103T100000Z-aaa").mkdir(parents=True)
    (runs / "20261103T100000Z-aaa" / "request.json").write_text(
        '{"user":"alice"}', encoding="utf-8"
    )
    (runs / "20261001T100000Z-bbb").mkdir()
    (runs / "20261001T100000Z-bbb" / "request.json").write_text("{}", encoding="utf-8")
    (runs / "runs-index.jsonl").write_text(
        '{"utc":"2026-11-03T10:00:00Z","folder":"20261103T100000Z-aaa"}\n'
        '{"utc":"2026-10-01T10:00:00Z","folder":"20261001T100000Z-bbb"}\n',
        encoding="utf-8",
    )

    (root / "history").mkdir()
    h = root / "history" / "0123456789abcdef.jsonl"
    h.write_text('{"tool":"x"}\n', encoding="utf-8")
    _age(h, 2)

    (root / "instances").mkdir()
    (root / "instances" / "revit-1.json").write_text('{"pid":1}', encoding="utf-8")
    (root / "instances" / "revit-1.key").write_text("SECRET", encoding="utf-8")
    (root / "private-terms.txt").write_text("client", encoding="utf-8")
    (root / "baked").mkdir()
    (root / "baked" / "tool.py").write_text("x", encoding="utf-8")
    (root / "config.json").write_text('{"developer": false}', encoding="utf-8")


def test_redact_is_case_insensitive_and_skips_short_names() -> None:
    names = [("Alice", "<USER>"), ("PC-ALICE", "<HOST>"), ("x", "<NO>")]
    text = f"{PROFILES}\\ALICE on pc-alice x"
    assert redact(text, names) == f"{PROFILES}\\<USER> on pc-<USER> x"


def test_export_keeps_the_last_days_redacts_and_leaves_secrets_out(tmp_path: Path) -> None:
    root = tmp_path / "rift"
    _data(root)
    out = tmp_path / "out"
    report = export_logs(7, out, root=root, now=NOW, user="Alice", host="PC-ALICE")

    path = Path(report["path"])
    assert path.parent == out and path.name == "rift-logs-20261104T120000Z.zip"
    assert report["counts"] == {"logs": 1, "runs": 1, "history": 1, "instances": 1, "config": 1}
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        log = zf.read("logs/addin-1.log").decode()
        request = zf.read("runs/20261103T100000Z-aaa/request.json").decode()
        index = zf.read("runs/runs-index.jsonl").decode()
        manifest = json.loads(zf.read("manifest.json"))
    assert names == {
        "logs/addin-1.log",
        "runs/runs-index.jsonl",
        "runs/20261103T100000Z-aaa/request.json",
        "history/0123456789abcdef.jsonl",
        "instances/revit-1.json",
        "config.json",
        "manifest.json",
    }
    assert "Alice" not in log and "<USER>" in log
    assert "<USER>" in request
    assert "bbb" not in index and "aaa" in index
    assert manifest["days"] == 7 and manifest["kind"] == "rift-logs"
    # The data folder is left as it was.
    assert (root / "logs" / "addin-2.log").is_file()
    assert (root / "runs" / "20261001T100000Z-bbb").is_dir()


def test_export_refuses_a_relative_folder_and_zero_days(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        export_logs(7, "relative", root=tmp_path, now=NOW)
    with pytest.raises(ValueError):
        export_logs(0, tmp_path, root=tmp_path, now=NOW)


def test_cli_export_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    root = tmp_path / "rift"
    _data(root)
    for p in (root / "logs").glob("*.log"):
        os.utime(p, (time.time(), time.time()))
    monkeypatch.setenv("RIFT_HOME", str(root))
    assert main(["export-logs", "--days", "3", "--out", str(tmp_path / "out")]) == 0
    report = json.loads(capsys.readouterr().out)
    assert Path(report["path"]).is_file() and report["days"] == 3
