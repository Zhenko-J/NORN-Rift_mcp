# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The field share (ADR-047): pushes to a shared folder, incremental, never the keys."""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from rift_mcp import field, share
from rift_mcp.cli import main

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def _run(root: Path, when: datetime, run_id: str, response: dict) -> str:
    folder = f"{when.strftime('%Y%m%dT%H%M%SZ')}-{run_id}"
    path = root / "runs" / folder
    path.mkdir(parents=True)
    (path / "response.json").write_text(json.dumps(response), encoding="utf-8")
    with (root / "runs" / "runs-index.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"utc": when.isoformat(), "folder": folder}) + "\n")
    return folder


def _data(root: Path) -> None:
    (root / "instances").mkdir(parents=True)
    (root / "instances" / "revit-1.json").write_text('{"pid":1}', encoding="utf-8")
    (root / "instances" / "revit-1.key").write_text("SECRET", encoding="utf-8")
    (root / "runs").mkdir()


@pytest.fixture(autouse=True)
def _no_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(share.ENV_DIR, raising=False)


def test_no_folder_pushes_nothing(tmp_path: Path) -> None:
    result = share.push(root=tmp_path, now=NOW)
    assert result["ok"] and not result["pushed"]


def test_a_missing_share_is_not_created(tmp_path: Path) -> None:
    root = tmp_path / "rift"
    _data(root)
    share.configure(str(tmp_path / "offline"), root=root)
    result = share.push(root=root, now=NOW)
    assert not result["ok"] and not result["pushed"]
    assert not (tmp_path / "offline").exists()
    assert share.load(root)["last_push_utc"] is None


def test_push_is_incremental_and_leaves_keys_out(tmp_path: Path) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    share.configure(str(shared), "pc-a", root=root)
    old = _run(root, NOW - timedelta(days=20), "old", {"outcome": "ok"})
    first = _run(root, NOW - timedelta(days=1), "aaa", {"outcome": "error", "reason": "x"})

    r1 = share.push(root=root, now=NOW, user="Alice", host="PC-ALICE")
    assert r1["pushed"] and r1["source"] == "pc-a" and r1["counts"]["runs"] == 1
    path = Path(r1["path"])
    assert path.parent == shared / "pc-a" and path.suffix == ".zip"
    assert not list((shared / "pc-a").glob("*.part"))
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
    assert f"runs/{first}/response.json" in names
    assert f"runs/{old}/response.json" not in names
    assert not any(n.endswith(".key") for n in names)
    assert manifest["source"] == "pc-a"

    # Within 15 minutes: nothing; later: only the new run (plus the overlap).
    assert not share.push(root=root, now=NOW + timedelta(minutes=5))["pushed"]
    second = _run(root, NOW + timedelta(hours=2), "bbb", {"outcome": "ok"})
    r2 = share.push(root=root, now=NOW + timedelta(hours=3))
    with zipfile.ZipFile(r2["path"]) as zf:
        names = set(zf.namelist())
    assert f"runs/{second}/response.json" in names
    assert f"runs/{first}/response.json" not in names

    # Nothing new: no zip, the date moves on.
    r3 = share.push(root=root, now=NOW + timedelta(hours=5))
    assert not r3["pushed"] and r3["reason"] == "nothing new"
    assert len(list((shared / "pc-a").glob("*.zip"))) == 2


def test_a_folder_with_a_variable_is_kept_as_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RIFT_TEST_PROFILE", str(tmp_path))
    root = tmp_path / "rift"
    settings = share.configure("%RIFT_TEST_PROFILE%/shared", root=root)
    assert settings["dir"] == str(tmp_path / "shared") and not settings["from_env"]
    stored = json.loads((root / share.SHARE_FILE).read_text(encoding="utf-8"))
    assert stored["dir"] == "%RIFT_TEST_PROFILE%/shared"
    (tmp_path / "shared").mkdir()
    _data(root)
    _run(root, NOW - timedelta(hours=1), "v1", {"outcome": "ok"})
    assert share.push(root=root, now=NOW)["pushed"]
    stored = json.loads((root / share.SHARE_FILE).read_text(encoding="utf-8"))
    assert stored["dir"] == "%RIFT_TEST_PROFILE%/shared"  # a push keeps the variable
    with pytest.raises(ValueError):
        share.configure("%RIFT_UNSET_VARIABLE%/x", root=root)


def test_machine_id_is_stable_and_hides_the_names() -> None:
    a = share.machine_id("Alice", "PC-ALICE")
    assert a == share.machine_id("alice", "pc-alice") and len(a) == 12
    assert "alice" not in a.lower()


def test_environment_folder_and_bad_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(share.ENV_DIR, str(tmp_path))
    assert share.load(tmp_path / "rift")["dir"] == str(tmp_path)
    assert share.status(tmp_path / "rift")["from_env"]
    with pytest.raises(ValueError):
        share.configure("relative", root=tmp_path / "rift")
    with pytest.raises(ValueError):
        share.configure(label="../x", root=tmp_path / "rift")


def test_field_report_groups_every_source(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    for name, error in (
        ("pc-a", "Value cannot be null. Parameter 12"),
        ("pc-b", "Value cannot be null. Parameter 7"),
    ):
        root = tmp_path / name
        _data(root)
        share.configure(str(shared), name, root=root)
        _run(
            root,
            NOW - timedelta(hours=3),
            "e1",
            {
                "outcome": "error",
                "reason": "script_error",
                "title": "create_family",
                "error": {"type": "Exception", "message": "Exception: " + error},
            },
        )
        _run(root, NOW - timedelta(hours=4), "d1", {"outcome": "rolled_back", "reason": "dry_run"})
        _run(
            root,
            NOW - timedelta(hours=2),
            "f1",
            {
                "outcome": "rolled_back",
                "reason": "revit_failure",
                "title": "create_wall",
                "guard_notes": ["failure_rolled_back"],
                "failure_messages": [
                    {
                        "severity": "error",
                        "text": "Walls overlap.",
                        "definition_id": "walls-overlap",
                    }
                ],
            },
        )
        _run(
            root, NOW - timedelta(hours=1), "ok1", {"outcome": "committed", "title": "create_wall"}
        )
        pushed = Path(share.push(root=root, now=NOW)["path"])
        # A second, overlapping zip holding the same runs counts them once.
        (pushed.parent / "rift-logs-20261209T130000Z.zip").write_bytes(pushed.read_bytes())

    report = field.build(shared, 7, now=NOW + timedelta(hours=1))
    assert report["runs"] == 8
    assert report["sources"]["pc-a"] == {"committed": 1, "error": 1, "rolled_back": 2}
    errors = report["errors"]
    assert len(errors) == 1 and errors[0]["count"] == 2
    assert errors[0]["key"] == "Exception: Value cannot be null. Parameter #"
    assert errors[0]["sources"] == ["pc-a", "pc-b"]
    failures = report["revit_failures"]
    assert failures[0]["key"] == "walls-overlap" and failures[0]["count"] == 2
    assert failures[0]["text"] == "Walls overlap."
    assert {g["key"] for g in report["reasons"]} == {"script_error", "revit_failure"}

    out = tmp_path / "report" / "field.md"
    written = field.write(report, out)
    assert written == [str(out), str(out.with_suffix(".json"))]
    text = out.read_text(encoding="utf-8")
    assert "walls-overlap" in text
    # Every table has as many separator cells as header cells.
    rows = text.splitlines()
    for i, row in enumerate(rows[:-1]):
        if row.startswith("| ") and rows[i + 1].startswith("|---"):
            assert row.count(" | ") + 1 == rows[i + 1].count("|---")


def test_cli_share_and_field_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    root = tmp_path / "rift"
    _data(root)
    _run(root, datetime.now(UTC) - timedelta(hours=1), "c1", {"outcome": "ok", "title": "t"})
    shared = tmp_path / "shared"
    shared.mkdir()
    monkeypatch.setenv("RIFT_HOME", str(root))
    assert main(["share", "--dir", str(shared), "--label", "pc-c", "--push"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["settings"]["source"] == "pc-c" and report["push"]["pushed"]
    assert main(["share"]) == 0
    assert json.loads(capsys.readouterr().out)["settings"]["reachable"]
    assert main(["field-report", "--from", str(shared)]) == 0
    assert json.loads(capsys.readouterr().out)["runs"] == 1
    assert main(["share", "--off"]) == 0
    assert json.loads(capsys.readouterr().out)["settings"]["dir"] is None
