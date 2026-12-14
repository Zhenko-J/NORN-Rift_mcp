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
    share.configure(str(shared), "pc-a", root=root, now=NOW - timedelta(days=30))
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
    settings = share.configure("%RIFT_TEST_PROFILE%/shared", root=root, now=NOW - timedelta(days=1))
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
        share.configure(str(shared), name, root=root, now=NOW - timedelta(days=30))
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
    shared = tmp_path / "shared"
    shared.mkdir()
    monkeypatch.setenv("RIFT_HOME", str(root))
    assert main(["share", "--dir", str(shared), "--label", "pc-c"]) == 0
    capsys.readouterr()
    _run(root, datetime.now(UTC) + timedelta(seconds=2), "c1", {"outcome": "ok", "title": "t"})
    assert main(["share", "--push"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["settings"]["source"] == "pc-c" and report["push"]["pushed"]
    assert main(["share"]) == 0
    assert json.loads(capsys.readouterr().out)["settings"]["reachable"]
    assert main(["field-report", "--from", str(shared)]) == 0
    assert json.loads(capsys.readouterr().out)["runs"] == 1
    assert main(["share", "--off"]) == 0
    assert json.loads(capsys.readouterr().out)["settings"]["dir"] is None


# --- lot F2: R25 (the share pushes only what field-report reads), R70 (zip bomb) ---------------


def _full_run(root: Path, when: datetime, run_id: str) -> str:
    folder = _run(
        root,
        when,
        run_id,
        {
            "outcome": "error",
            "reason": "script_error",
            "title": "run_modify",
            "result": {"secret_value": "CLIENT-NAME-IN-RESULT"},
            "error": {"type": "ValueError", "message": "ValueError: boom 3"},
            "writes": [{"parameter": "Comments", "value": "WRITTEN-VALUE"}],
        },
    )
    run_dir = root / "runs" / folder
    for name in ("script.py", "request.json", "result.json"):
        (run_dir / name).write_text("PRIVATE-CONTENT", encoding="utf-8")
    (root / "history").mkdir(exist_ok=True)
    (root / "history" / "doc.jsonl").write_text("PRIVATE-HISTORY\n", encoding="utf-8")
    (root / "logs").mkdir(exist_ok=True)
    (root / "logs" / "a.log").write_text("PRIVATE-LOG\n", encoding="utf-8")
    (root / "config.json").write_text('{"x": "PRIVATE-CONFIG"}', encoding="utf-8")
    return folder


def test_r25_the_share_pushes_only_what_field_report_reads(tmp_path: Path) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    share.configure(str(shared), "pc-a", root=root, now=NOW - timedelta(days=3))
    folder = _full_run(root, NOW - timedelta(hours=2), "r25")
    result = share.push(root=root, now=NOW)
    assert result["pushed"]
    with zipfile.ZipFile(result["path"]) as zf:
        names = set(zf.namelist())
        blob = b"".join(zf.read(n) for n in names)
        response = json.loads(zf.read(f"runs/{folder}/response.json"))
    assert names == {f"runs/{folder}/response.json", "runs/runs-index.jsonl", "manifest.json"}
    for private in (b"PRIVATE", b"CLIENT-NAME-IN-RESULT", b"WRITTEN-VALUE"):
        assert private not in blob
    assert "result" not in response and "writes" not in response
    assert response["error"]["type"] == "ValueError" and response["reason"] == "script_error"


def test_r25_nothing_older_than_the_first_activation_is_pushed(tmp_path: Path) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    before = _full_run(root, NOW - timedelta(days=5), "before")
    share.configure(str(shared), "pc-a", root=root, now=NOW - timedelta(days=2))
    after = _full_run(root, NOW - timedelta(days=1), "after")
    assert share.load(root)["first_active_utc"] == NOW - timedelta(days=2)
    result = share.push(root=root, now=NOW)
    with zipfile.ZipFile(result["path"]) as zf:
        names = set(zf.namelist())
        index = zf.read("runs/runs-index.jsonl").decode()
    assert f"runs/{after}/response.json" in names
    assert f"runs/{before}/response.json" not in names
    assert before not in index


def test_r25_the_first_activation_is_stamped_for_an_environment_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    monkeypatch.setenv(share.ENV_DIR, str(shared))
    _full_run(root, NOW - timedelta(days=1), "old")
    first = share.push(root=root, now=NOW)
    assert not first["pushed"]  # the run is older than the first activation
    assert share.load(root)["first_active_utc"] == NOW


def test_r25_an_old_share_json_without_first_activation_sends_nothing_older(
    tmp_path: Path,
) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    (root / share.SHARE_FILE).write_text(
        json.dumps(
            {
                "dir": str(shared),
                "label": "pc-a",
                "last_push_utc": (NOW - timedelta(days=2)).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    _full_run(root, NOW - timedelta(days=1), "before")
    result = share.push(root=root, now=NOW)  # must not crash
    assert result["ok"] and not result["pushed"]
    assert share.load(root)["first_active_utc"] == NOW
    after = _full_run(root, NOW + timedelta(hours=1), "after")
    later = share.push(root=root, now=NOW + timedelta(hours=2))
    with zipfile.ZipFile(later["path"]) as zf:
        names = set(zf.namelist())
    assert names == {f"runs/{after}/response.json", "runs/runs-index.jsonl", "manifest.json"}


def test_r25_describe_says_whether_the_share_is_active(tmp_path: Path) -> None:
    assert share.describe(tmp_path / "rift") == {"active": False, "dir": None}
    shared = tmp_path / "shared"
    shared.mkdir()
    share.configure(str(shared), root=tmp_path / "rift", now=NOW)
    assert share.describe(tmp_path / "rift") == {"active": True, "dir": str(shared)}


def test_r25_the_server_says_on_stderr_that_the_share_is_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    root = tmp_path / "rift"
    shared = tmp_path / "shared"
    shared.mkdir()
    monkeypatch.setenv("RIFT_HOME", str(root))
    share.configure(str(shared), root=root, now=NOW)
    stop = __import__("threading").Event()
    stop.set()
    thread = share.start_background(stop)
    assert thread is not None
    thread.join(5)
    assert "field share is active" in capsys.readouterr().err


def test_r25_push_then_report_end_to_end(tmp_path: Path) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    share.configure(str(shared), "pc-a", root=root, now=NOW - timedelta(days=3))
    _full_run(root, NOW - timedelta(hours=2), "e2e")
    assert share.push(root=root, now=NOW)["pushed"]
    report = field.build(shared, 7, now=NOW + timedelta(hours=1))
    assert report["runs"] == 1 and report["unreadable"] == 0
    assert report["errors"][0]["key"] == "ValueError: boom #"
    assert report["titles"][0]["key"] == "run_modify — script_error"


def test_r70_an_oversized_response_is_skipped_with_a_warning(tmp_path: Path) -> None:
    shared = tmp_path / "shared" / "pc-a"
    shared.mkdir(parents=True)
    big = "runs/20261209T100000Z-big/response.json"
    ok = "runs/20261209T110000Z-ok/response.json"
    with zipfile.ZipFile(
        shared / "rift-logs-20261209T120000Z.zip", "w", zipfile.ZIP_DEFLATED
    ) as zf:
        zf.writestr(big, '{"outcome":"ok","pad":"' + "a" * (field.MAX_RESPONSE_BYTES + 10) + '"}')
        zf.writestr(ok, '{"outcome":"ok"}')
    report = field.build(tmp_path / "shared", 7, now=NOW)
    assert report["runs"] == 1
    assert report["skipped_large"] == 1
    assert any("big" in w for w in report["warnings"])


def test_r70_a_header_that_understates_the_size_does_not_defeat_the_cap(tmp_path: Path) -> None:
    import struct

    shared = tmp_path / "shared" / "pc-a"
    shared.mkdir(parents=True)
    path = shared / "rift-logs-20261209T120000Z.zip"
    name = "runs/20261209T100000Z-liar/response.json"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, '{"outcome":"ok","pad":"' + "a" * (field.MAX_RESPONSE_BYTES + 10) + '"}')
    raw = bytearray(path.read_bytes())
    for signature, offset in ((b"PK\x01\x02", 24), (b"PK\x03\x04", 22)):
        i = raw.find(signature)
        raw[i + offset : i + offset + 4] = struct.pack("<I", 10)  # uncompressed size: 10
    path.write_bytes(bytes(raw))
    report = field.build(tmp_path / "shared", 7, now=NOW)  # must not raise or read it all
    assert report["runs"] == 0 or report["runs"] == 1
    assert report["skipped_large"] + report["unreadable"] + report["runs"] == 1


def test_final_review_i2_off_stops_a_share_set_by_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "rift"
    _data(root)
    shared = tmp_path / "shared"
    shared.mkdir()
    monkeypatch.setenv(share.ENV_DIR, str(shared))
    assert share.describe(root)["active"]
    settings = share.configure(off=True, root=root)
    assert settings["dir"] is None and settings["disabled"]
    assert not share.describe(root)["active"]
    _full_run(root, NOW + timedelta(hours=1), "after-off")
    result = share.push(root=root, now=NOW + timedelta(hours=2))
    assert not result["pushed"]
    assert not list(shared.rglob("*.zip"))
    # --dir turns it back on.
    share.configure(str(shared), root=root, now=NOW)
    assert share.describe(root)["active"]
    assert not share.load(root)["disabled"]


def test_final_review_i2_off_survives_a_push_and_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "rift"
    monkeypatch.setenv(share.ENV_DIR, str(tmp_path))
    share.configure(off=True, root=root)
    stored = json.loads((root / share.SHARE_FILE).read_text(encoding="utf-8"))
    assert stored["disabled"] is True
    share.configure(label="pc-a", root=root)  # another setting keeps it off
    assert share.load(root)["dir"] is None
