# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The failure rate of the field report: calls, failures and rate per tool and per code, the
share of first-try successes, the ten worst tools, in the JSON and in the Markdown. The journal
is built here, run by run; nothing comes from a real one."""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from rift_mcp import field

T0 = datetime(2026, 12, 9, 8, 0, tzinfo=UTC)
NOW = T0 + timedelta(hours=10)
TOOLS = frozenset({"create_wall", "list_levels", "create_family"})

OK = {"outcome": "ok"}
KEPT = {"outcome": "committed"}
DRY = {"outcome": "rolled_back", "reason": "dry_run"}
SCRIPT_ERROR = {
    "outcome": "error",
    "reason": "script_error",
    "error": {"type": "Exception", "message": "no such level"},
}
REVIT_FAILURE = {"outcome": "rolled_back", "reason": "revit_failure"}
WRITE = {"outcome": "rolled_back", "reason": "WRITE_IN_QUERY"}
TIMEOUT = {"outcome": "error", "reason": "cooperative_timeout"}

#: (source, minutes after T0, title, mode, response)
RUNS = [
    # create_wall on pc-a: two failures then a success (one task, not at the first try), a
    # success, a failure, and two hours later a success (a new task: too late to be a retry).
    ("pc-a", 0, "create_wall", None, SCRIPT_ERROR),
    ("pc-a", 2, "create_wall", None, SCRIPT_ERROR),
    ("pc-a", 4, "create_wall", None, KEPT),
    ("pc-a", 120, "create_wall", None, KEPT),
    ("pc-a", 180, "create_wall", None, REVIT_FAILURE),
    ("pc-a", 300, "create_wall", None, KEPT),
    # The same tool on another machine is another task.
    ("pc-b", 1, "create_wall", None, SCRIPT_ERROR),
    *(("pc-a", 10 + i, "list_levels", None, OK) for i in range(5)),
    ("pc-a", 20, "create_family", None, SCRIPT_ERROR),
    ("pc-a", 25, "create_family", None, SCRIPT_ERROR),
    # Free code: the title is the author's, the mode says which tool ran it.
    ("pc-a", 30, "count the walls", "query", WRITE),
    ("pc-a", 32, "count the walls", "query", OK),
    ("pc-a", 40, "rename the views", "modify", DRY),
    ("pc-b", 50, "a script without its mode", None, OK),
    ("pc-b", 60, "batch: create_wall, create_level", None, TIMEOUT),
]


def _share(root: Path, runs: list[tuple] = RUNS) -> Path:
    """A shared folder: one zip per source, one ``response.json`` per run."""
    by_source: dict[str, list[tuple[str, dict]]] = {}
    for index, (source, minutes, title, mode, response) in enumerate(runs):
        when = T0 + timedelta(minutes=minutes)
        folder = f"{when.strftime('%Y%m%dT%H%M%SZ')}-r{index:03d}"
        body = {**response, "title": title, **({"mode": mode} if mode else {})}
        by_source.setdefault(source, []).append((folder, body))
    for source, entries in by_source.items():
        (root / source).mkdir(parents=True)
        with zipfile.ZipFile(root / source / "rift-logs-20261209T180000Z.zip", "w") as zf:
            for folder, body in entries:
                zf.writestr(f"runs/{folder}/response.json", json.dumps(body))
    return root


def _rates(tmp_path: Path) -> dict:
    report = field.build(_share(tmp_path / "shared"), 7, now=NOW, tools=TOOLS)
    assert report["runs"] == len(RUNS) == 19
    return report["rates"]


def test_calls_failures_and_rate_overall_and_per_tool(tmp_path: Path) -> None:
    rates = _rates(tmp_path)
    assert (rates["calls"], rates["failures"], rates["rate"]) == (19, 8, 0.4211)
    assert rates["tool_count"] == 7
    tools = {row["tool"]: row for row in rates["tools"]}
    assert list(tools)[:2] == ["create_wall", "list_levels"]  # most called first
    wall = tools["create_wall"]
    assert (wall["calls"], wall["failures"], wall["rate"]) == (7, 4, 0.5714)
    assert wall["codes"] == {"SCRIPT_ERROR": 3, "revit_failure": 1}
    assert wall["sources"] == ["pc-a", "pc-b"]
    assert (tools["list_levels"]["failures"], tools["list_levels"]["rate"]) == (0, 0.0)
    assert (tools["create_family"]["calls"], tools["create_family"]["rate"]) == (2, 1.0)


def test_free_code_is_counted_by_mode_and_a_dry_run_is_not_a_failure(tmp_path: Path) -> None:
    tools = {row["tool"]: row for row in _rates(tmp_path)["tools"]}
    assert set(tools) == {
        "create_wall",
        "list_levels",
        "create_family",
        "script:query",
        "script:modify",
        "script",
        "batch",
    }
    assert tools["script:query"]["calls"] == 2
    assert tools["script:query"]["codes"] == {"WRITE_IN_QUERY": 1}
    assert (tools["script:modify"]["calls"], tools["script:modify"]["failures"]) == (1, 0)
    assert (tools["script"]["calls"], tools["script"]["failures"]) == (1, 0)
    assert tools["batch"]["codes"] == {"TIMEOUT": 1}


def test_failures_per_code(tmp_path: Path) -> None:
    codes = _rates(tmp_path)["codes"]
    assert [(c["code"], c["failures"], c["tools"]) for c in codes] == [
        ("SCRIPT_ERROR", 5, 2),
        ("TIMEOUT", 1, 1),
        ("WRITE_IN_QUERY", 1, 1),
        ("revit_failure", 1, 1),
    ]
    assert codes[0]["share_of_calls"] == 0.2632
    assert sum(c["failures"] for c in codes) == 8


def test_the_share_of_first_try_successes(tmp_path: Path) -> None:
    rates = _rates(tmp_path)
    tools = {row["tool"]: row for row in rates["tools"]}
    # pc-a: fail, fail, ok (one task), ok, fail (one task), ok two hours later; pc-b: one failure.
    assert (tools["create_wall"]["first_try_tasks"], tools["create_wall"]["first_try_share"]) == (
        5,
        0.4,
    )
    assert (tools["list_levels"]["first_try_tasks"], tools["list_levels"]["first_try_share"]) == (
        5,
        1.0,
    )
    assert tools["create_family"]["first_try_tasks"] == 1  # the second failure is a retry
    assert tools["create_family"]["first_try_share"] == 0.0
    assert tools["script:query"]["first_try_tasks"] == 1
    assert rates["first_try"] == {
        "tasks": 15,
        "succeeded": 9,
        "share": 0.6,
        "retry_window_min": 30,
    }


def test_the_worst_tools_need_enough_calls_and_at_least_one_failure(tmp_path: Path) -> None:
    rates = _rates(tmp_path)
    # create_family fails every time but was called twice; list_levels never fails.
    assert [row["tool"] for row in rates["worst_tools"]] == ["create_wall"]
    assert rates["worst_min_calls"] == field.WORST_MIN_CALLS == 5


def test_the_ten_worst_tools_are_ranked_by_rate_then_by_failures() -> None:
    rates = field.Rates()
    when = T0
    for n in range(1, 13):  # tool_01 fails once in twelve calls, tool_12 every time
        for call in range(12):
            folder = f"{when.strftime('%Y%m%dT%H%M%SZ')}-t{n:02d}c{call:02d}"
            rates.add(f"tool_{n:02d}", "pc-a", folder, when, "SCRIPT_ERROR" if call < n else None)
    for call in range(24):  # the same rate as tool_06, twice the failures: ranked before it
        rates.add("tool_big", "pc-a", f"x{call:02d}", when, "TIMEOUT" if call < 12 else None)
    out = rates.as_json()
    worst = [row["tool"] for row in out["worst_tools"]]
    assert len(worst) == field.WORST == 10
    assert worst[:3] == ["tool_12", "tool_11", "tool_10"]
    assert worst.index("tool_big") + 1 == worst.index("tool_06")
    assert "tool_01" not in worst and "tool_02" not in worst and "tool_03" not in worst
    assert [row["rate"] for row in out["worst_tools"]] == sorted(
        (row["rate"] for row in out["worst_tools"]), reverse=True
    )


def test_the_markdown_has_the_rate_sections_and_well_formed_tables(tmp_path: Path) -> None:
    report = field.build(_share(tmp_path / "shared"), 7, now=NOW, tools=TOOLS)
    text = field.markdown(report)
    for heading in (
        "## Failure rate",
        "## Failure rate per tool",
        "## Failures per code",
        "## Ten worst tools (at least 5 calls)",
    ):
        assert f"\n{heading}\n" in text, heading
    assert "19 call(s), 8 failed: 42.1 %" in text
    assert "9 of 15 task(s) succeeded at the first call (60.0 %)" in text
    assert "| create_wall | 7 | 4 | 57.1 % | 40.0 % | SCRIPT_ERROR 3, revit_failure 1 |" in text
    assert "| SCRIPT_ERROR | 5 | 26.3 % | 2 |" in text
    assert "is not counted" in text  # the scope: what never reached a run
    rows = text.splitlines()
    tables = 0
    for i, row in enumerate(rows[:-1]):
        if row.startswith("| ") and rows[i + 1].startswith("|---"):
            tables += 1
            assert row.count(" | ") + 1 == rows[i + 1].count("|---"), row
    assert tables >= 4

    out = tmp_path / "report" / "field.md"
    field.write(report, out)
    assert (
        json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["rates"]
        == (report["rates"])
    )


def test_an_empty_share_and_a_report_without_rates_still_render(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    report = field.build(empty, 7, now=NOW, tools=TOOLS)
    rates = report["rates"]
    assert (rates["calls"], rates["failures"], rates["rate"]) == (0, 0, 0.0)
    assert rates["first_try"]["share"] == 0.0 and rates["worst_tools"] == []
    assert "## Failure rate" in field.markdown(report)
    del report["rates"]  # a report written before the rates existed
    assert "## Failure rate" not in field.markdown(report)


def test_by_default_the_tools_are_those_of_the_registry(tmp_path: Path) -> None:
    runs = [
        ("pc-a", 0, "create_wall", None, KEPT),
        ("pc-a", 1, "my own title", "modify", KEPT),
    ]
    report = field.build(_share(tmp_path / "shared", runs), 7, now=NOW)
    assert [row["tool"] for row in report["rates"]["tools"]] == ["create_wall", "script:modify"]
    assert field.tool_of("batch: a, b", None, TOOLS) == "batch"
    assert field.tool_of("anything", "elsewhere", TOOLS) == "script"
