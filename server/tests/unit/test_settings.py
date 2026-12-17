# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""P1 of the 2026-10-16 benchmark: permission rules merged on request, audited by doctor."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from rift_mcp import cli
from rift_mcp.settings import PREFIX, audit, install, merge, profile_rules, settings_path

RULES = {
    "allow": [PREFIX + "get_context", PREFIX + "list_views"],
    "ask": [PREFIX + "run_query", PREFIX + "run_modify", PREFIX + "batch"],
}


def test_merge_adds_missing_rules_and_keeps_everything_else() -> None:
    settings = {
        "model": "x",
        "permissions": {"allow": ["Bash(git status)"], "deny": ["Read(.env)"]},
    }
    merged, report = merge(settings, RULES)
    assert merged["model"] == "x"
    assert merged["permissions"]["deny"] == ["Read(.env)"]
    assert merged["permissions"]["allow"][0] == "Bash(git status)"
    assert set(RULES["allow"]) <= set(merged["permissions"]["allow"])
    assert merged["permissions"]["ask"] == RULES["ask"]
    assert report.added_ask == RULES["ask"]
    assert settings["permissions"] == {"allow": ["Bash(git status)"], "deny": ["Read(.env)"]}


def test_merge_moves_a_rift_rule_that_sits_in_the_wrong_list() -> None:
    settings = {"permissions": {"allow": [PREFIX + "run_query"], "ask": [PREFIX + "get_context"]}}
    merged, report = merge(settings, RULES)
    assert PREFIX + "run_query" not in merged["permissions"]["allow"]
    assert PREFIX + "run_query" in merged["permissions"]["ask"]
    assert PREFIX + "get_context" in merged["permissions"]["allow"]
    assert report.moved_to_ask == [PREFIX + "run_query"]
    assert report.moved_to_allow == [PREFIX + "get_context"]


def test_install_writes_a_backup_and_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / ".claude" / "settings.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
    first = install(path, RULES, now=0)
    assert first.written
    assert first.backup is not None
    assert json.loads(first.backup.read_text(encoding="utf-8")) == {
        "permissions": {"allow": ["Bash(ls)"]}
    }
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert "Bash(ls)" in saved["permissions"]["allow"]
    again = install(path, RULES)
    assert not again.written
    assert not again.changed
    assert not list(path.parent.glob("*.tmp"))


def test_install_creates_a_missing_settings_file(tmp_path: Path) -> None:
    path = tmp_path / "new" / ".claude" / "settings.local.json"
    report = install(path, RULES)
    assert report.written
    assert report.backup is None
    assert json.loads(path.read_text(encoding="utf-8"))["permissions"]["ask"] == RULES["ask"]


def test_install_refuses_a_file_that_is_not_a_json_object(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        install(path, RULES)
    assert path.read_text(encoding="utf-8") == "[1, 2]"


def test_audit_says_whether_code_and_writes_ask(tmp_path: Path) -> None:
    missing = tmp_path / "none.json"
    assert audit([missing])["writes_ask"] is False
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"permissions": RULES}), encoding="utf-8")
    ok = audit([missing, good])
    assert ok["writes_ask"] is True
    assert ok["hint"] is None
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"permissions": {"allow": [PREFIX + "run_query"]}}), encoding="utf-8")
    worse = audit([good, bad])
    assert worse["writes_ask"] is False
    assert PREFIX + "run_query" in worse["not_asking"]


def test_settings_paths_by_scope(tmp_path: Path) -> None:
    assert settings_path("user", home=tmp_path) == tmp_path / ".claude" / "settings.json"
    assert settings_path("project", cwd=tmp_path) == tmp_path / ".claude" / "settings.json"
    assert settings_path("local", cwd=tmp_path) == tmp_path / ".claude" / "settings.local.json"
    with pytest.raises(ValueError):
        settings_path("global")


def test_generated_rules_ask_for_code_and_writes() -> None:
    rules = cli.permission_rules()
    for tool in ("run_query", "run_modify", "batch"):
        assert PREFIX + tool in rules["ask"]
        assert PREFIX + tool not in rules["allow"]


def test_permissions_install_from_the_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert cli.main(["permissions", "--install"]) == 0
    saved = json.loads((tmp_path / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert PREFIX + "run_modify" in saved["permissions"]["ask"]


def test_the_session_profile_allows_every_rift_tool_and_doctor_names_it(tmp_path: Path) -> None:
    rules = profile_rules(RULES, "session")
    assert rules["ask"] == []
    assert set(rules["allow"]) == set(RULES["allow"]) | set(RULES["ask"])
    assert profile_rules(RULES, "ask") == RULES
    with pytest.raises(ValueError):
        profile_rules(RULES, "yolo")

    path = tmp_path / "settings.json"
    install(path, RULES)
    install(path, rules)
    saved = json.loads(path.read_text(encoding="utf-8"))["permissions"]
    assert PREFIX + "run_modify" in saved["allow"]
    assert PREFIX + "run_modify" not in saved["ask"]
    report = audit([path])
    assert report["profile"] == "session"
    assert report["writes_ask"] is False
    assert "working mode chosen in the chat" in report["hint"]
    install(path, RULES)
    assert audit([path])["profile"] == "ask"
    assert audit([tmp_path / "none.json"])["profile"] == "none"


# -- the loki profile: asked only for what cannot be undone or is lost


def test_the_loki_profile_asks_only_for_what_cannot_be_undone_or_is_lost() -> None:
    from rift_mcp.settings import LOKI_ASK

    rules = cli.permission_rules()
    loki = profile_rules(rules, "loki")
    assert [r.removeprefix(PREFIX) for r in loki["ask"]] == [
        "delete_view_template",
        "remove_parameter_binding",
        "unload_family",
        "delete_elements",
        "purge_unused",
        "close_document",
        "sync_with_central",
        "acad_erase_entities",
        "acad_purge",
        "acad_close_drawing",
        "enable_worksharing",
        "worksharing_operation",
    ]
    assert {r.removeprefix(PREFIX) for r in loki["ask"]} == set(LOKI_ASK)
    # everything else is allowed: scripts, writes, saving, and what RIFT opened itself
    every = set(rules["allow"]) | set(rules["ask"])
    assert set(loki["allow"]) == every - set(loki["ask"])
    assert not set(loki["allow"]) & set(loki["ask"])
    for tool in ("run_modify", "batch", "save_document", "close_background_document"):
        assert PREFIX + tool in loki["allow"]
    # the three profiles nest: ask asks the most, session nothing
    assert set(loki["ask"]) <= set(rules["ask"])
    assert profile_rules(rules, "session")["ask"] == []


def _needs_a_decision() -> set[str]:
    """Every shipped tool a client could reasonably confirm, derived from the registry: the
    tools annotated destructive that are not typed overwrites (one undo entry brings a value
    back), and the tools Heimdall asks the user's agreement for (by name, by operation, or by an
    argument that removes)."""
    from rift_mcp import mode
    from rift_mcp.registry import OVERWRITING_WRITES, implemented

    found = set(mode.REMOVING_ARGUMENTS)
    for t in implemented():
        typed_overwrite = t.remote_op == f"tool:{t.name}" and t.name in OVERWRITING_WRITES
        heimdall_asks = (
            t.name in mode.DELETES or t.remote_op.removeprefix("tool:") in mode.DOCUMENT_AGREEMENT
        )
        if heimdall_asks or (t.destructive and not typed_overwrite):
            found.add(t.name)
    return found


def test_every_destructive_tool_has_a_decision_in_the_loki_profile() -> None:
    # A new tool that deletes, closes, overwrites beyond the undo or needs the user's yes in
    # Heimdall fails here until it is written in LOKI_ASK (the client asks) or in LOKI_ALLOW
    # (it does not), with the reason.
    from rift_mcp.registry import get
    from rift_mcp.settings import LOKI_ALLOW, LOKI_ASK

    assert not set(LOKI_ASK) & set(LOKI_ALLOW)
    decided = set(LOKI_ASK) | set(LOKI_ALLOW)
    assert _needs_a_decision() - decided == set(), "decide: LOKI_ASK or LOKI_ALLOW (settings.py)"
    assert decided - _needs_a_decision() == set(), "a decision for a tool that needs none"
    for name, reason in (LOKI_ASK | LOKI_ALLOW).items():
        assert get(name).status == "implemented" and reason.strip(), name
    # what the profile asks for is always a write the registry calls destructive
    for name in LOKI_ASK:
        assert (get(name).risk, get(name).destructive) == ("never_auto", True), name


def test_a_new_deleting_tool_without_a_decision_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    from rift_mcp import mode
    from rift_mcp.settings import LOKI_ALLOW, LOKI_ASK

    assert "create_wall" not in _needs_a_decision()
    monkeypatch.setattr(mode, "DELETES", mode.DELETES | {"create_wall"})
    assert _needs_a_decision() - set(LOKI_ASK) - set(LOKI_ALLOW) == {"create_wall"}


def test_doctor_names_the_loki_profile(tmp_path: Path) -> None:
    rules = cli.permission_rules()
    path = tmp_path / "settings.json"
    install(path, profile_rules(rules, "ask"))
    assert audit([path])["profile"] == "ask"
    report = install(path, profile_rules(rules, "loki"))
    assert PREFIX + "run_modify" in report.moved_to_allow
    assert report.moved_to_ask == [] and report.added_ask == []
    loki = audit([path])
    assert (loki["profile"], loki["writes_ask"]) == ("loki", False)
    assert "deleting" in loki["hint"] and "--profile ask" in loki["hint"]
    saved = json.loads(path.read_text(encoding="utf-8"))["permissions"]
    assert PREFIX + "delete_elements" in saved["ask"]
    assert PREFIX + "delete_elements" not in saved["allow"]
    # session allows the rest; coming back to loki moves the twelve tools to ask again
    install(path, profile_rules(rules, "session"))
    assert audit([path])["profile"] == "session"
    back = install(path, profile_rules(rules, "loki"))
    assert len(back.moved_to_ask) == 12
    assert audit([path])["profile"] == "loki"


def test_permissions_prints_a_profile(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["permissions", "--profile", "loki", "--format", "claude"]) == 0
    loki = json.loads(capsys.readouterr().out)["permissions"]
    assert len(loki["ask"]) == 12 and PREFIX + "run_modify" in loki["allow"]
    assert cli.main(["permissions", "--profile", "session"]) == 0
    assert json.loads(capsys.readouterr().out)["permissions"]["ask"] == []
    # the default still prints the generated file, and --check covers it whatever the profile
    assert cli.main(["permissions"]) == 0
    assert PREFIX + "run_modify" in json.loads(capsys.readouterr().out)["permissions"]["ask"]
    assert cli.main(["permissions", "--profile", "loki", "--check"]) == 0
    with pytest.raises(SystemExit):
        cli.main(["permissions", "--profile", "yolo"])


def test_install_with_the_loki_profile_writes_a_temporary_settings_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from rift_mcp import install as registration

    ran: list[str] = []

    def fake_install_claude(scope: str, *, print_only: bool = False) -> Any:
        ran.append(scope)  # the real one runs `claude mcp add`: never from a test
        return registration.InstallReport(["claude", "mcp", "add"], True, hint="not run (test)")

    monkeypatch.setattr(registration, "install_claude", fake_install_claude)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    settings = tmp_path / ".claude" / "settings.json"
    # --profile alone merges nothing: the rules are merged only with --with-permissions
    assert cli.main(["install", "--profile", "loki"]) == 0
    assert "--with-permissions" in capsys.readouterr().err and not settings.exists()
    assert cli.main(["install", "--with-permissions", "--profile", "loki"]) == 0
    assert ran == ["user", "user"]
    saved = json.loads(settings.read_text(encoding="utf-8"))["permissions"]
    assert PREFIX + "sync_with_central" in saved["ask"] and PREFIX + "run_modify" in saved["allow"]
    assert audit([settings])["profile"] == "loki"
    # the older spelling of the flag still works, and the default profile is still ask
    assert cli.main(["install", "--with-permissions", "--permission-profile", "ask"]) == 0
    assert audit([settings])["profile"] == "ask"
