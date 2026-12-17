# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``beyond`` (ADR-043): snapshots and their comparison, revert to a snapshot,
declarative rules, one tool over several documents (with one Heimdall agreement), the prompts and
the selftest checks — against a fake add-in, never Revit."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import selftest
from rift_mcp.domains import _beyond_fleet as fleet
from rift_mcp.domains import _beyond_rules as rules
from rift_mcp.domains import _beyond_served as served
from rift_mcp.domains import _beyond_snapshot as snap
from rift_mcp.domains import beyond
from rift_mcp.errors import RiftError
from rift_mcp.mode import ModeState
from rift_mcp.registry import TOOLS, get
from rift_mcp.tools import typed

# -- fakes -------------------------------------------------------------------------------------


def _tool(name: str, result: Any, run: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"status": "ok", "result": {"tool": name, "result": result, "run": run or {}}}


def _op(result: dict[str, Any]) -> dict[str, Any]:
    return {"status": "ok", "result": result}


def _page(rows: list[dict[str, Any]], next_offset: int | None = None) -> dict[str, Any]:
    return {
        "elements": rows,
        "total": len(rows),
        "next_offset": next_offset,
        "document": {"title": "Project", "path": "C:\\p\\Project.rvt"},
    }


WALL = {
    "id": 10,
    "unique_id": "u-wall",
    "category": "Walls",
    "name": "Basic Wall",
    "class": "Wall",
    "type": "Generic 200",
    "level": "L0",
    "curve_mm": [[0.0, 0.0, 0.0], [5000.0, 0.0, 0.0]],
    "bbox_mm": [[0.0, -100.0, 0.0], [5000.0, 100.0, 3000.0]],
    "parameters": {
        "Comments": {"v": "a", "s": "String", "ref": "ALL_MODEL_INSTANCE_COMMENTS"},
        "Length": {"v": 5000.0, "d": "5000", "s": "Double", "u": "mm", "ro": True},
        "Unconnected Height": {"v": 3000.0, "d": "3000", "s": "Double", "u": "mm"},
    },
}
DOOR = {
    "id": 20,
    "unique_id": "u-door",
    "category": "Doors",
    "name": "Door",
    "point_mm": [1000.0, 0.0, 0.0],
    "parameters": {"Mark": {"v": "D1", "s": "String", "ref": "ALL_MODEL_MARK"}},
}


def _state(rows: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "format": snap.FORMAT,
        "version": 1,
        "scope": {},
        "parameters": None,
        "sections": ["elements"],
        "geometry": True,
        "coverage": {"elements": {"complete": True}},
        "elements": snap._keyed([json.loads(json.dumps(r)) for r in rows]),
        **extra,
    }


def _moved(row: dict[str, Any], dx: float) -> dict[str, Any]:
    out = json.loads(json.dumps(row))
    out["curve_mm"] = [[p[0] + dx, p[1], p[2]] for p in out["curve_mm"]]
    out["bbox_mm"] = [[p[0] + dx, p[1], p[2]] for p in out["bbox_mm"]]
    return out


# -- the fragment ------------------------------------------------------------------------------


def test_the_tools_have_the_risk_their_effect_calls_for() -> None:
    assert (get("snapshot_elements").risk, get("snapshot_elements").read_only) == ("auto", True)
    for name in ("snapshot_model", "compare_snapshots", "check_rules"):
        assert get(name).risk == "ask" and get(name).remote_op == f"server.{name}"
    for name in ("revert_to_snapshot", "for_each_document"):
        assert (get(name).risk, get(name).destructive) == ("never_auto", True)
    assert get("open_background_document").remote_op == "tool:fleet.open"
    assert get("close_background_document").remote_op == "tool:fleet.close"


def test_closing_a_background_document_is_allowed_in_the_client_in_every_profile() -> None:
    # It closes only what open_background_document opened (the add-in refuses any other handle:
    # BackgroundDocumentsTests), so the client has nothing to ask the user about. Its risk stays
    # `ask` (ADR-012 keeps `auto` for fixed reads); opening a file still asks.
    from rift_mcp import cli
    from rift_mcp.settings import PREFIX, PROFILES, profile_rules

    spec = get("close_background_document")
    assert (spec.risk, spec.client_allow, spec.read_only, spec.destructive) == (
        "ask",
        True,
        False,
        False,
    )
    assert not get("open_background_document").client_allow
    rules = cli.permission_rules()
    for profile in PROFILES:
        chosen = profile_rules(rules, profile)
        assert PREFIX + "close_background_document" in chosen["allow"], profile
        assert PREFIX + "close_background_document" not in chosen["ask"], profile
    assert PREFIX + "open_background_document" in rules["ask"]


async def test_snapshot_elements_sends_its_scope() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _tool("snapshot_elements", _page([])))
    await typed.call_typed(
        _client(addin),
        "snapshot_elements",
        False,
        {"categories": ["Walls"], "parameters": [], "limit": 10},
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "snapshot_elements"
    assert sent["inputs"] == {"categories": ["Walls"], "parameters": [], "limit": 10}


_TOOL_NAME = re.compile(r"\b([a-z]+(?:_[a-z]+)+)\b")
#: Named in the prompts as added by other M8 tranches ("if ... is available").
_CONDITIONAL = {"capture_view"}


def test_prompts_format_and_name_only_tools_that_exist() -> None:
    names = {t.name for t in TOOLS}
    words = {
        "expected_document", "dry_run", "next_offset", "max_elements", "budget_s", "save_to",
        "save_rules_to", "rules_file", "delete_added", "incomplete_rules", "has_value",
        "has_no_value", "not_equals", "not_contains", "begins_with", "ends_with", "not_matches",
        "greater_or_equal", "less_or_equal", "not_in",
    }  # fmt: skip
    for p in beyond.FRAGMENT.prompts:
        text = p.template.format(scope="the walls")
        assert "the walls" in text
        for word in set(_TOOL_NAME.findall(text)) - words:
            if word in names or word in _CONDITIONAL:
                continue
            tool_like = ("create_", "list_", "get_", "export_", "set_", "find_")
            assert not word.startswith(tool_like), f"{p.spec.name} names {word}, not a tool"


# -- snapshots ---------------------------------------------------------------------------------


async def test_snapshot_model_pages_the_model_and_writes_a_deterministic_file(
    tmp_path: Path,
) -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _tool("snapshot_elements", {**_page([WALL], next_offset=1), "total": 2}),
        _tool("snapshot_elements", {**_page([DOOR]), "total": 2}),
        _tool("list_views", [{"id": 1, "name": "L0", "view_type": "FloorPlan"}]),
    )
    out = await served.snapshot_model(
        _client(addin),
        folder=str(tmp_path),
        name="before",
        categories=["Walls", "Doors"],
        sections=["elements", "views"],
    )
    assert out["ok"] and out["counts"] == {"elements": 2, "views": 1}
    assert out["coverage"]["elements"] == {
        "total": 2,
        "read": 2,
        "complete": True,
        "stopped_by": None,
    }
    calls = [c["args"] for c in addin.calls if c["op"] == "tool"]
    assert calls[0]["inputs"]["limit"] == snap.PAGE_ALL_PARAMETERS
    assert calls[1]["inputs"]["offset"] == 1
    assert calls[0]["inputs"]["categories"] == ["Doors", "Walls"]
    data = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    assert list(data["elements"]) == ["u-door", "u-wall"]
    wall = data["elements"]["u-wall"]["parameters"]
    assert wall["Comments"] == "a" and wall["Length"] == [5000.0, "5000"]
    assert snap.load(out["path"])["scope"] == {"categories": ["Doors", "Walls"]}


async def test_an_existing_snapshot_file_is_refused_before_reading(tmp_path: Path) -> None:
    (tmp_path / "before.json").write_text("{}", encoding="utf-8")
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await served.snapshot_model(_client(addin), folder=str(tmp_path), name="before")
    assert exc.value.code == "FILE_EXISTS" and addin.calls == []


async def test_a_snapshot_stops_at_max_elements_and_says_so() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _tool("snapshot_elements", {**_page([WALL], 1), "total": 9}))
    state = await snap.take(
        _client(addin), scope={}, sections=["elements"], max_elements=1, parameters=[]
    )
    assert state["coverage"]["elements"]["stopped_by"] == "max_elements"
    assert state["coverage"]["elements"]["complete"] is False


def test_compare_finds_added_removed_moved_and_changed_parameters() -> None:
    wall = _moved(WALL, 1000.0)
    wall["parameters"]["Comments"]["v"] = "b"
    new_door = {**DOOR, "unique_id": "u-door2", "id": 21}
    before = _state([WALL, DOOR])
    after = _state([wall, new_door])
    out = snap.compare(before, after)
    by = {(c["kind"], c["unique_id"]): c for c in out["changes"]}
    moved = by[("changed", "u-wall")]
    assert moved["moved_mm"] == 1000.0
    assert moved["parameters"] == [{"name": "Comments", "before": "a", "after": "b"}]
    assert ("removed", "u-door") in by and ("added", "u-door2") in by
    assert out["summary"]["elements"]["by_category"]["Walls"]["moved"] == 1
    assert out["summary"]["elements"]["totals"] == {
        "added": 1,
        "removed": 1,
        "changed": 1,
        "moved": 1,
    }


def test_compare_ignores_rounding_and_ids_with_the_same_display() -> None:
    a = _state([{**DOOR, "parameters": {"Level": [311, "L0"], "W": 900.0004}}])
    b = _state([{**DOOR, "parameters": {"Level": [977, "L0"], "W": 900.0}}])
    assert snap.compare(a, b)["changes"] == []
    c = _state([{**DOOR, "parameters": {"Level": [978, "L1"], "W": 900.0}}])
    assert snap.compare(a, c)["changes"][0]["parameters"][0]["after"] == "L1"


def test_compare_filters_pages_and_warns_about_incomplete_snapshots() -> None:
    before = _state([WALL, DOOR])
    after = _state([], coverage={"elements": {"complete": False, "stopped_by": "budget"}})
    out = snap.compare(before, after, categories=["Doors"])
    assert [c["unique_id"] for c in out["changes"]] == ["u-door"]
    assert any("budget" in w for w in out["warnings"])
    page = snap.page_of(snap.compare(before, after)["changes"], 1, 0)
    assert (page["returned"], page["truncated"], page["next_offset"]) == (1, True, 1)
    with pytest.raises(RiftError):
        snap.page_of([], 0, 0)
    with pytest.raises(RiftError):
        snap.compare(before, after, kinds=["renamed"])


def test_document_sections_are_compared_by_id_or_name() -> None:
    a = _state(
        [], views=[{"id": 1, "name": "L0"}], project_parameters=[{"name": "P", "binding": "type"}]
    )
    b = _state(
        [],
        views=[{"id": 1, "name": "Level 0"}, {"id": 2, "name": "L1"}],
        project_parameters=[{"name": "P", "binding": "instance"}],
    )
    doc = snap.compare(a, b)["document"]
    assert doc["views"]["counts"] == {"added": 1, "removed": 0, "changed": 1}
    assert doc["project_parameters"]["changed"][0]["fields"][0]["after"] == "instance"


async def test_compare_snapshots_reads_two_files_without_revit(tmp_path: Path) -> None:
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(snap.dumps(_state([WALL])), encoding="utf-8")
    b.write_text(snap.dumps(_state([_moved(WALL, 20.0)])), encoding="utf-8")
    out = await served.compare_snapshots(None, before=str(a), after=str(b), save_to=str(tmp_path))
    assert out["total"] == 1 and out["changes"][0]["moved_mm"] == 20.0
    assert Path(out["saved_to"]).is_file()
    bad = tmp_path / "c.json"
    bad.write_text('{"format": "other"}', encoding="utf-8")
    with pytest.raises(RiftError):
        snap.load(str(bad))


# -- revert ------------------------------------------------------------------------------------


def test_restorable_values_by_storage() -> None:
    assert served.restorable("a", {"s": "String"}) == (True, "a", None)
    assert served.restorable(3000.0, {"s": "Double", "u": "mm"}) == (True, 3000.0, None)
    assert served.restorable([0.5, "0.50 m²"], {"s": "Double", "v": 1.0, "d": "1.00 m²"}) == (
        True,
        "0.50 m²",
        None,
    )
    assert served.restorable("x", {"s": "String", "ro": True})[0] is False
    assert served.restorable([5, "L0"], {"s": "ElementId"}) == (True, 5, None)


async def test_revert_sets_values_back_in_one_batch_dry_run(tmp_path: Path) -> None:
    path = tmp_path / "before.json"
    path.write_text(snap.dumps(_state([WALL, DOOR])), encoding="utf-8")
    live_wall = _moved(WALL, 500.0)
    live_wall["parameters"]["Unconnected Height"] = {
        "v": 2500.0,
        "d": "2500",
        "s": "Double",
        "u": "mm",
    }
    live_wall["parameters"]["Length"]["v"] = 4000.0
    added = {**DOOR, "unique_id": "u-new", "id": 99}
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _tool("snapshot_elements", _page([live_wall, DOOR, added])),
        _tool("batch", {"items": 2}, {"reason": "dry_run", "changes": {"modified": 1}}),
    )
    out = await served.revert_to_snapshot(
        _client(addin), snapshot=str(path), expected_document="Project", delete_added=True
    )
    batch = addin.calls[-1]["args"]
    assert batch["name"] == "batch" and batch["dry_run"] is True
    items = batch["inputs"]["items"]
    assert items[0] == {"tool": "delete_elements", "inputs": {"element_ids": [99]}}
    assert items[1]["inputs"]["items"] == [
        {"id": 10, "parameter": "Unconnected Height", "value": 3000.0}
    ]
    assert out["plan"]["not_revertable"]["moved"] == 1
    assert {"id": 10, "parameter": "Length", "why": "read-only"} in out["skipped"]


async def test_revert_without_changes_sends_no_batch(tmp_path: Path) -> None:
    path = tmp_path / "before.json"
    path.write_text(snap.dumps(_state([DOOR])), encoding="utf-8")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _tool("snapshot_elements", _page([DOOR])))
    out = await served.revert_to_snapshot(_client(addin), snapshot=str(path), expected_document="P")
    assert out["outcome"] == "nothing_to_revert"
    assert [c["args"]["name"] for c in addin.calls if c["op"] == "tool"] == ["snapshot_elements"]


# -- rules -------------------------------------------------------------------------------------

RULES = {
    "name": "checks",
    "rules": [
        {
            "id": "fire",
            "target": "elements",
            "categories": ["Doors"],
            "require": {"parameter": "Fire Rating", "op": "has_value"},
        },
        {
            "id": "views",
            "target": "views",
            "where": {"field": "sheet", "op": "has_value"},
            "require": {"field": "name", "op": "matches", "value": "^A-\\d{3}"},
            "severity": "warning",
        },
    ],
}


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        (
            {
                "target": "elements",
                "categories": ["Doors"],
                "require": {"field": "name", "op": "eval"},
            },
            "op",
        ),
        ({"target": "views", "require": {"parameter": "X", "op": "has_value"}}, "fields only"),
        ({"target": "elements", "require": {"field": "name", "op": "has_value"}}, "categories"),
        (
            {"target": "views", "require": {"field": "name", "op": "matches", "value": "(a+)+"}},
            "nested",
        ),
        (
            {"target": "views", "require": {"field": "name", "op": "greater", "value": "x"}},
            "number",
        ),
        ({"target": "views", "require": {"field": "secret", "op": "has_value"}}, "field"),
        ({"target": "views", "require": {"all": []}}, "non-empty"),
        (
            {"target": "views", "require": {"field": "name", "op": "has_value"}, "code": "x"},
            "unknown",
        ),
    ],
)
def test_a_rule_outside_the_closed_set_is_refused(rule: dict[str, Any], message: str) -> None:
    with pytest.raises(RiftError) as exc:
        rules.validate([rule])
    assert message in exc.value.message


def test_conditions_evaluate_fields_parameters_and_combinators() -> None:
    row = {
        "name": "A-101 Plan",
        "parameters": {"Workset": [3, "Shared Levels"], "Area": 12.5, "Number": ""},
    }
    assert rules.holds(row, {"field": "name", "op": "matches", "value": "^A-\\d{3}"})
    assert rules.holds(row, {"parameter": "Workset", "op": "equals", "value": "shared levels"})
    assert not rules.holds(row, {"parameter": "Number", "op": "has_value"})
    assert rules.holds(row, {"parameter": "Missing", "op": "has_no_value"})
    assert rules.holds(
        row,
        {
            "all": [
                {"parameter": "Area", "op": "greater", "value": 0},
                {"not": {"parameter": "Workset", "op": "in", "value": ["Walls", "X"]}},
            ]
        },
    )
    assert not rules.holds(row, {"parameter": "Missing", "op": "less", "value": 3})


async def test_check_rules_reads_only_named_parameters_and_saves_the_rule_set(
    tmp_path: Path,
) -> None:
    door_ok = {
        "id": 1,
        "unique_id": "d1",
        "category": "Doors",
        "parameters": {"Fire Rating": "EI30"},
    }
    door_bad = {"id": 2, "unique_id": "d2", "category": "Doors", "name": "D2", "parameters": {}}
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _tool("snapshot_elements", _page([door_ok, door_bad])),
        _tool(
            "list_views",
            [{"id": 5, "name": "A-101", "sheet": "S1"}, {"id": 6, "name": "Bad", "sheet": "S1"}],
        ),
    )
    target = tmp_path / "rules.json"
    out = await rules.check_rules(_client(addin), rules=RULES, save_rules_to=str(target))
    sent = addin.calls[1]["args"]["inputs"]
    assert sent["parameters"] == ["Fire Rating"] and sent["geometry"] is False
    assert [r["violations"] for r in out["rules"]] == [1, 1]
    assert (out["errors"], out["warnings"], out["passed"]) == (1, 1, False)
    assert [v["id"] for v in out["violations"]] == [2, 6]
    assert rules.load_file(str(target))["rules"][0]["id"] == "fire"


# -- several documents -------------------------------------------------------------------------


def _files(tmp_path: Path, *names: str) -> list[str]:
    out = []
    for n in names:
        p = tmp_path / n
        p.write_bytes(b"x")
        out.append(str(p))
    return out


def test_files_and_tools_are_checked_before_anything_opens(tmp_path: Path) -> None:
    a, b = _files(tmp_path, "a.rvt", "b.rte")
    assert fleet.check_files([a, b], 5) == [a, b]
    for bad, message in (
        ([a, a], "twice"),
        ([a, b], "max_documents"),
        ([str(tmp_path / "x.rvt")], "no such file"),
        (["a.rvt"], "absolute"),
    ):
        with pytest.raises(RiftError) as exc:
            fleet.check_files(bad, 1 if message == "max_documents" else 5)
        assert message in exc.value.message
    assert fleet.tool_kind("get_warnings_summary") == "read"
    assert fleet.tool_kind("set_element_parameters") == "write"
    assert fleet.tool_kind("check_rules") == "served"
    for tool in ("select_elements", "acad_list_layers", "run_query"):
        with pytest.raises(RiftError):
            fleet.tool_kind(tool)
    with pytest.raises(RiftError, match="dry_run"):
        fleet.check_arguments("set_element_parameters", "write", {"dry_run": False})
    with pytest.raises(RiftError, match="no argument"):
        fleet.check_arguments("get_warnings_summary", "read", {"limit": 3})


def _opened(path: str, handle: str) -> dict[str, Any]:
    return _op(
        {
            "owned": True,
            "already_open": False,
            "handle": handle,
            "path": path,
            "title": Path(path).name,
        }
    )


async def test_a_read_runs_in_each_file_and_leaves_a_user_document_open(tmp_path: Path) -> None:
    a, b = _files(tmp_path, "a.rvt", "b.rvt")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _opened(a, "h1"),
        _tool("get_warnings_summary", {"total": 3}),
        _op({"closed": True}),
        _op({"owned": False, "already_open": True, "path": b, "title": "b.rvt"}),
        _tool("get_warnings_summary", {"total": 0}),
    )
    out = await fleet.for_each_document(_client(addin), files=[a, b], tool="get_warnings_summary")
    names = [c["args"]["name"] for c in addin.calls if c["op"] == "tool"]
    assert names == [
        "fleet.open",
        "get_warnings_summary",
        "fleet.close",
        "fleet.open",
        "get_warnings_summary",
    ]
    assert addin.calls[2]["expected_document"] == {"path": a}
    assert [f["result"] for f in out["files"]] == [{"total": 3}, {"total": 0}]
    assert [f["opened_by"] for f in out["files"]] == ["rift", "user"]
    assert out["completed"] == 2 and out["model_changed"] is False


async def test_on_error_stop_skips_the_rest_and_continue_goes_on(tmp_path: Path) -> None:
    a, b = _files(tmp_path, "a.rvt", "b.rvt")
    for on_error, expected in (("stop", (0, 1, 1)), ("continue", (1, 1, 0))):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        addin.answer(
            "tool",
            {"status": "error", "error": {"code": "BAD_REQUEST", "message": "corrupt file"}},
            _opened(b, "h2"),
            _tool("audit_model", {}),
            _op({"closed": True}),
        )
        out = await fleet.for_each_document(
            _client(addin), files=[a, b], tool="audit_model", on_error=on_error
        )
        assert (out["completed"], out["failed"], out["skipped"]) == expected


async def test_a_write_without_save_is_dry_runs_only(tmp_path: Path) -> None:
    (a,) = _files(tmp_path, "a.rvt")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _opened(a, "h1"),
        _tool("set_project_info", {}, {"reason": "dry_run", "changes": {"modified": 1}}),
        _op({"closed": True}),
    )
    out = await fleet.for_each_document(
        _client(addin), files=[a], tool="set_project_info", arguments={"fields": {"status": "A"}}
    )
    assert out["phase"] == "dry_run" and addin.calls[2]["args"]["dry_run"] is True
    assert out["files"][0]["receipt"] == {"modified": 1}


def _write_answers(addin: FakeAddin, files: list[str], keep: bool) -> None:
    for i, f in enumerate(files):
        run = {"reason": "dry_run", "changes": {"added": 0, "modified": 2, "deleted": 0}}
        addin.answer(
            "tool",
            _opened(f, f"h{i}"),
            _tool("set_element_parameters", {}, run if not keep else {"reason": "kept"}),
        )
        if keep:
            addin.answer("tool", _op({"path": f}))
        addin.answer("tool", _op({"closed": True}))


async def test_heimdall_dry_runs_every_file_then_asks_once_then_keeps_and_saves(
    tmp_path: Path,
) -> None:
    files = _files(tmp_path, "a.rvt", "b.rvt")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    client = _client(addin)
    client.modes = ModeState(mode="heimdall")
    _write_answers(addin, files, keep=False)
    kwargs = {
        "files": files,
        "tool": "set_element_parameters",
        "arguments": {"items": [{"id": 1, "parameter": "Mark", "value": "X"}]},
        "save": True,
    }
    with pytest.raises(RiftError) as exc:
        await fleet.for_each_document(client, **kwargs)
    assert exc.value.code == "CONFIRM_IN_CHAT"
    details = exc.value.details or {}
    assert [f["receipt"]["modified"] for f in details["files"]] == [2, 2]
    assert "undo" in details and "2 file(s)" in exc.value.message
    assert all(c["args"].get("dry_run") is not False for c in addin.calls if c["op"] == "tool")
    client.modes.confirm(details["token"])
    _write_answers(addin, files, keep=False)
    _write_answers(addin, files, keep=True)
    out = await fleet.for_each_document(client, **kwargs)
    assert out["phase"] == "kept" and out["completed"] == 2
    kept = [
        c["args"] for c in addin.calls if c["op"] == "tool" and c["args"].get("dry_run") is False
    ]
    assert len(kept) == 2
    saves = [
        c["args"] for c in addin.calls if c["op"] == "tool" and c["args"]["name"] == "document.save"
    ]
    assert [s["inputs"] for s in saves] == [{"document": f} for f in files]
    assert not [t for t in client.modes.pending_approvals() if t.startswith("run-")]


async def test_heimdall_asks_once_even_for_a_tool_that_deletes(tmp_path: Path) -> None:
    (a,) = _files(tmp_path, "a.rvt")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    client = _client(addin)
    client.modes = ModeState(mode="heimdall")
    run = {"reason": "dry_run", "changes": {"deleted": 1}}
    kwargs = {
        "files": [a],
        "tool": "delete_elements",
        "arguments": {"element_ids": [5]},
        "save": True,
    }
    addin.answer("tool", _opened(a, "h"), _tool("delete_elements", {}, run), _op({"closed": True}))
    with pytest.raises(RiftError) as exc:
        await fleet.for_each_document(client, **kwargs)
    client.modes.confirm((exc.value.details or {})["token"])
    addin.answer("tool", _opened(a, "h"), _tool("delete_elements", {}, run), _op({"closed": True}))
    addin.answer(
        "tool",
        _opened(a, "h"),
        _tool("delete_elements", {}, {"reason": "kept"}),
        _op({"path": a}),
        _op({"closed": True}),
    )
    out = await fleet.for_each_document(client, **kwargs)
    assert out["phase"] == "kept" and out["files"][0]["saved"] == a


async def test_loki_keeps_and_saves_at_once(tmp_path: Path) -> None:
    files = _files(tmp_path, "a.rvt")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    client = _client(addin)
    client.modes = ModeState(mode="loki")
    _write_answers(addin, files, keep=True)
    out = await fleet.for_each_document(
        client,
        files=files,
        tool="set_element_parameters",
        arguments={"items": []},
        save=True,
    )
    assert out["phase"] == "kept" and len(addin.calls) == 5


async def test_a_change_without_a_mode_is_refused_before_opening(tmp_path: Path) -> None:
    files = _files(tmp_path, "a.rvt")
    addin = FakeAddin()
    client = _client(addin)
    client.modes = ModeState()
    with pytest.raises(RiftError) as exc:
        await fleet.for_each_document(
            client, files=files, mode="upgrade", save_to=str(tmp_path / "out")
        )
    assert exc.value.code == "MODE_REQUIRED" and addin.calls == []


async def test_upgrade_saves_under_save_to_and_never_over_the_sources_unasked(
    tmp_path: Path,
) -> None:
    (a,) = _files(tmp_path, "a.rvt")
    with pytest.raises(RiftError, match="overwrite"):
        await fleet.for_each_document(None, files=[a], mode="upgrade")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "a.rvt").write_bytes(b"y")
    with pytest.raises(RiftError) as exc:
        await fleet.for_each_document(None, files=[a], mode="upgrade", save_to=str(out_dir))
    assert exc.value.code == "FILE_EXISTS"
    (out_dir / "a.rvt").unlink()
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _op({**_opened(a, "h")["result"], "upgraded": True, "saved_in_version": "2024"}),
        _op({"path": str(out_dir / "a.rvt")}),
        _op({"closed": True}),
    )
    client = _client(addin)
    client.modes = ModeState(mode="heimdall")
    out = await fleet.for_each_document(client, files=[a], mode="upgrade", save_to=str(out_dir))
    save = addin.calls[2]["args"]
    assert save["name"] == "document.save"
    assert save["inputs"] == {"document": a, "save_as": str(out_dir / "a.rvt")}
    assert out["files"][0]["upgraded"] is True and out["phase"] == "upgraded"


# -- selftest ----------------------------------------------------------------------------------


async def test_the_selftest_checks_read_only() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _tool("snapshot_elements", {**_page([DOOR]), "total": 7}),
        _tool("list_views", [{"id": 1, "name": "A", "sheet": "S"}]),
    )
    report = selftest.Report()
    from rift_mcp import fragment as fr

    ctx = fr.SelftestContext(_client(addin), "P", "1", sandbox=True, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, beyond.FRAGMENT)
    status = {c.name: c.status for c in report.checks}
    assert status == {"beyond.snapshot_elements_page": "ok", "beyond.rules_on_views": "ok"}


# -- get_activity (integration, phase 2) -------------------------------------------------------


def test_get_activity_is_a_fixed_read_of_the_addin() -> None:
    spec = get("get_activity")
    assert (spec.risk, spec.read_only, spec.remote_op) == ("auto", True, "tool:activity.read")
    assert "never listed" in spec.description and "watch_activity" in spec.description


async def test_get_activity_sends_the_cursor_and_names_no_document() -> None:
    from rift_mcp.tools import operations

    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    answer = {"enabled": True, "entries": [], "cursor": 12, "more": False, "lost": False}
    addin.answer("tool", {"status": "ok", "result": answer})
    out = await operations.call_op(_client(addin), "get_activity", {"since": 12, "limit": 50})
    sent = addin.calls[1]
    assert sent["args"]["name"] == "activity.read"
    assert sent["args"]["inputs"] == {"since": 12, "limit": 50}
    assert sent.get("expected_document") is None
    assert out["result"]["cursor"] == 12
