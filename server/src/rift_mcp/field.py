# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Field report (ADR-047): what went wrong on every machine, from the zips of the field share.

``rift-mcp field-report --from DIR [--days N] [--out FILE]`` reads every ``rift-logs-*.zip``
under ``DIR/<source>/`` (what ``share.push`` writes), keeps each run once (the newest zip wins,
pushes overlap), and groups, over the last N days:

- runs per source and outcome (ok, committed, rolled_back, error, timeout);
- runs that did not succeed per reason and per title (the tool or script name); a dry run,
  rolled back by design, is not one of them;
- script errors per exception type and message, numbers folded;
- Revit failures per definition id or text (``failure_messages`` of the receipts);
- guard notes and blocked operations;
- the failure rate (``rates``): calls, failures and rate overall, per tool and per code, the
  share of tasks that succeeded at the first call, and the ten worst tools.

Each group keeps its count, the sources it was seen on, the first and last time, and up to three
example runs (``<source>/<run folder>``) to open. The report is a JSON document; ``--out`` with a
``.md`` suffix writes it as Markdown too. The zips are only read.

What the rate counts. A call is a run the add-in journaled: a typed tool is named by its title;
free code (``run_query``, ``run_modify``, and the audit presets and baked commands, which run on
the same path) is counted as ``script:query`` or ``script:modify`` from the run's ``mode``, and
as ``script`` when the response has none (the field share pushes no ``mode``, ADR-049; a zip of
``export-logs`` has it). A call
refused before a run exists (a busy answer, a bad argument refused by the server, a lint error)
leaves no journal, so it is in no count: the rate here is lower than the one an assistant sees.
A failure is a run that did not succeed (as in ``reasons``), a dry run rolled back by design
excepted. Its code is the protocol code its reason maps to (``script_error`` is ``SCRIPT_ERROR``),
or the reason itself when the call answered without an error (``revit_failure``).
A task is one tool called on one machine until it succeeds: a failure followed within
:data:`RETRY_WINDOW` by another call of the same tool is a retry of the same task.
"""

from __future__ import annotations

import json
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SUCCESS = {"ok", "committed"}
#: A response.json larger than this (once unpacked) is skipped, with a warning (zip bomb).
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
EXAMPLES = 3
TOP = 25

#: A rolled-back run with one of these reasons did what was asked (a dry run is rolled back).
EXPECTED_REASONS = {"dry_run"}

#: A failure followed within this delay by a call of the same tool on the same machine is a retry.
RETRY_WINDOW = timedelta(minutes=30)
#: A tool needs this many calls to be ranked among the worst (one failure of one call is noise).
WORST_MIN_CALLS = 5
WORST = 10
#: Free code, named from the mode of the run (the title of a script is whatever its author wrote).
SCRIPT = "script"
#: The protocol code a run's reason stands for; any other reason is shown as it is.
CODE_OF_REASON = {
    "script_error": "SCRIPT_ERROR",
    "syntax_error": "SCRIPT_ERROR",
    "cooperative_timeout": "TIMEOUT",
    "cancelled": "CANCELLED",
    "other_document_write": "OTHER_DOCUMENT_WRITE",
    "document_opened": "OTHER_DOCUMENT_WRITE",
    "owned_document_left_open": "OTHER_DOCUMENT_WRITE",
}
RATES_SCOPE = (
    "calls are the runs the add-in journaled; a call refused before a run (busy answer, bad "
    "argument, lint error) is not counted; free code is script, or script:query and "
    "script:modify when the response says its mode"
)

_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_SPACES = re.compile(r"\s+")


def fold(message: str, error_type: str = "") -> str:
    """One line, numbers as ``#``, without a repeated ``Type:`` prefix, at most 200 characters.

    Quoted names are kept: which member or name was missing is what the report is for."""
    text = _SPACES.sub(" ", message or "").strip()
    if error_type and text.startswith(error_type + ":"):
        text = text[len(error_type) + 1 :].strip()
    text = _NUMBER.sub("#", text)
    return text[:200]


@dataclass
class Group:
    key: str
    count: int = 0
    sources: set[str] = field(default_factory=set)
    first: datetime | None = None
    last: datetime | None = None
    examples: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def add(self, source: str, when: datetime | None, example: str) -> None:
        self.count += 1
        self.sources.add(source)
        if when is not None:
            self.first = when if self.first is None or when < self.first else self.first
            self.last = when if self.last is None or when > self.last else self.last
        if len(self.examples) < EXAMPLES:
            self.examples.append(example)

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "key": self.key,
            "count": self.count,
            "sources": sorted(self.sources),
            "first_utc": self.first.isoformat() if self.first else None,
            "last_utc": self.last.isoformat() if self.last else None,
            "examples": self.examples,
        }
        out.update(self.extra)
        return out


class Groups:
    def __init__(self) -> None:
        self._by_key: dict[str, Group] = {}

    def add(self, key: str, source: str, when: datetime | None, example: str, **extra: Any) -> None:
        group = self._by_key.get(key)
        if group is None:
            group = self._by_key[key] = Group(key, extra=dict(extra))
        group.add(source, when, example)

    def top(self, n: int = TOP) -> list[dict[str, Any]]:
        ranked = sorted(self._by_key.values(), key=lambda g: (-g.count, g.key))
        return [g.as_json() for g in ranked[:n]]

    def __len__(self) -> int:
        return len(self._by_key)


def tool_of(title: str, mode: Any, tools: frozenset[str]) -> str:
    """The tool a run counts for: its title when it is a tool's name, ``batch``, otherwise free
    code (``script:query``, ``script:modify``, or ``script`` when the run's mode is not known)."""
    if title in tools:
        return title
    if title.startswith("batch:"):
        return "batch"
    return f"{SCRIPT}:{mode}" if mode in ("query", "modify") else SCRIPT


def _ratio(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


@dataclass
class _ToolRate:
    calls: int = 0
    failures: int = 0
    codes: dict[str, int] = field(default_factory=dict)
    sources: set[str] = field(default_factory=set)
    #: ``(source, folder, when, failed)`` of every call; the folder name sorts by time.
    runs: list[tuple[str, str, datetime | None, bool]] = field(default_factory=list)

    def first_try(self) -> tuple[int, int]:
        """``(tasks, tasks whose first call succeeded)``."""
        tasks = succeeded = 0
        source = None
        last_failed = False  # the call before, on the same machine, failed
        last_when: datetime | None = None
        for run_source, _folder, when, failed in sorted(self.runs, key=lambda r: (r[0], r[1])):
            if run_source != source:
                source, last_failed = run_source, False
            soon = last_when is None or when is None or when - last_when <= RETRY_WINDOW
            if not (last_failed and soon):  # not a retry: a new task begins
                tasks += 1
                succeeded += 0 if failed else 1
            last_failed, last_when = failed, when
        return tasks, succeeded

    def as_json(self, tool: str) -> dict[str, Any]:
        tasks, succeeded = self.first_try()
        return {
            "tool": tool,
            "calls": self.calls,
            "failures": self.failures,
            "rate": _ratio(self.failures, self.calls),
            "first_try_tasks": tasks,
            "first_try_share": _ratio(succeeded, tasks),
            "codes": dict(sorted(self.codes.items(), key=lambda kv: (-kv[1], kv[0]))),
            "sources": sorted(self.sources),
        }


class Rates:
    """Calls and failures per tool and per code."""

    def __init__(self) -> None:
        self._tools: dict[str, _ToolRate] = {}

    def add(
        self, tool: str, source: str, folder: str, when: datetime | None, code: str | None
    ) -> None:
        rate = self._tools.setdefault(tool, _ToolRate())
        rate.calls += 1
        rate.sources.add(source)
        rate.runs.append((source, folder, when, code is not None))
        if code is not None:
            rate.failures += 1
            rate.codes[code] = rate.codes.get(code, 0) + 1

    def as_json(self) -> dict[str, Any]:
        rows = [rate.as_json(tool) for tool, rate in self._tools.items()]
        calls = sum(r["calls"] for r in rows)
        failures = sum(r["failures"] for r in rows)
        tasks = sum(r["first_try_tasks"] for r in rows)
        firsts = sum(rate.first_try()[1] for rate in self._tools.values())
        codes: dict[str, dict[str, int]] = {}
        for row in rows:
            for code, count in row["codes"].items():
                entry = codes.setdefault(code, {"failures": 0, "tools": 0})
                entry["failures"] += count
                entry["tools"] += 1
        by_calls = sorted(rows, key=lambda r: (-r["calls"], r["tool"]))
        ranked = [r for r in rows if r["failures"] and r["calls"] >= WORST_MIN_CALLS]
        worst = sorted(ranked, key=lambda r: (-r["rate"], -r["failures"], r["tool"]))
        return {
            "scope": RATES_SCOPE,
            "calls": calls,
            "failures": failures,
            "rate": _ratio(failures, calls),
            "first_try": {
                "tasks": tasks,
                "succeeded": firsts,
                "share": _ratio(firsts, tasks),
                "retry_window_min": int(RETRY_WINDOW.total_seconds() // 60),
            },
            "tool_count": len(rows),
            "tools": by_calls[:TOP],
            "codes": [
                {
                    "code": code,
                    "failures": entry["failures"],
                    "share_of_calls": _ratio(entry["failures"], calls),
                    "tools": entry["tools"],
                }
                for code, entry in sorted(codes.items(), key=lambda kv: (-kv[1]["failures"], kv[0]))
            ],
            "worst_min_calls": WORST_MIN_CALLS,
            "worst_tools": worst[:WORST],
        }


def _tool_names() -> frozenset[str]:
    from .registry import TOOLS  # the registry is heavy: loaded when a report is built

    return frozenset(t.name for t in TOOLS)


def _when(folder: str) -> datetime | None:
    try:
        return datetime.strptime(folder[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _zips(share: Path) -> Iterator[tuple[str, Path]]:
    for source_dir in sorted(p for p in share.iterdir() if p.is_dir()):
        for path in sorted(source_dir.glob("rift-logs-*.zip")):
            yield source_dir.name, path


def _responses(share: Path, cutoff: datetime) -> dict[tuple[str, str], tuple[Path, str]]:
    """``(source, run folder)`` → the newest zip holding its response (zips sort by time)."""
    found: dict[tuple[str, str], tuple[Path, str]] = {}
    for source, path in _zips(share):
        try:
            with zipfile.ZipFile(path) as zf:
                for name in zf.namelist():
                    parts = name.split("/")
                    if len(parts) == 3 and parts[0] == "runs" and parts[2] == "response.json":
                        when = _when(parts[1])
                        if when is not None and when >= cutoff:
                            found[(source, parts[1])] = (path, name)
        except (OSError, zipfile.BadZipFile):
            continue
    return found


def build(
    share: str | Path,
    days: int = 7,
    *,
    now: datetime | None = None,
    tools: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Reads the share and returns the report (a JSON-ready dict). ``tools``: the names counted
    as tools in the failure rate (default: the registry's)."""
    if days < 1:
        raise ValueError("days must be 1 or more")
    root = Path(share)
    if not root.is_dir():
        raise ValueError(f"not a folder: {share}")
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=days)
    tools = _tool_names() if tools is None else tools

    outcomes: dict[str, dict[str, int]] = {}
    reasons, titles, errors, failures, notes, blocked = (Groups() for _ in range(6))
    rates = Rates()
    unreadable = 0
    skipped_large = 0
    warnings: list[str] = []
    runs = _responses(root, cutoff)
    open_zips: dict[Path, zipfile.ZipFile] = {}
    try:
        for (source, folder), (path, name) in sorted(runs.items()):
            zf = open_zips.get(path)
            if zf is None:
                zf = open_zips[path] = zipfile.ZipFile(path)
            try:
                with zf.open(name) as handle:  # bounded: the header's size is not trusted
                    data = handle.read(MAX_RESPONSE_BYTES + 1)
                if len(data) > MAX_RESPONSE_BYTES:
                    skipped_large += 1
                    warnings.append(f"{source}/{folder}: response.json over 8 MB, skipped")
                    continue
                response = json.loads(data.decode("utf-8", errors="replace"))
            except (KeyError, ValueError, OSError, zipfile.BadZipFile):
                unreadable += 1
                continue
            if not isinstance(response, dict):
                unreadable += 1
                continue
            when = _when(folder)
            example = f"{source}/{folder}"
            outcome = str(response.get("outcome") or "unknown")
            per_source = outcomes.setdefault(source, {})
            per_source[outcome] = per_source.get(outcome, 0) + 1
            title = str(response.get("title") or "?")
            reason = str(response.get("reason") or outcome)
            failed = outcome not in SUCCESS and reason not in EXPECTED_REASONS
            if failed:
                reasons.add(reason, source, when, example)
                titles.add(f"{title} — {reason}", source, when, example)
            rates.add(
                tool_of(title, response.get("mode"), tools),
                source,
                folder,
                when,
                CODE_OF_REASON.get(reason, reason) if failed else None,
            )
            error = response.get("error")
            if isinstance(error, dict):
                kind = str(error.get("type") or "Error")
                key = f"{kind}: {fold(str(error.get('message') or ''), kind)}"
                errors.add(key, source, when, example, title=title)
            for note in response.get("failure_messages") or []:
                if not isinstance(note, dict):
                    continue
                key = str(note.get("definition_id") or fold(str(note.get("text") or "")))
                failures.add(
                    key,
                    source,
                    when,
                    example,
                    severity=note.get("severity"),
                    text=str(note.get("text") or "")[:300],
                )
            for note in response.get("guard_notes") or []:
                notes.add(str(note), source, when, example)
            for item in response.get("blocked") or []:
                label = item if isinstance(item, str) else json.dumps(item, sort_keys=True)[:200]
                blocked.add(str(label), source, when, example)
    finally:
        for zf in open_zips.values():
            zf.close()

    total = sum(sum(v.values()) for v in outcomes.values())
    return {
        "kind": "rift-field-report",
        "generated_utc": now.isoformat(),
        "days": days,
        "since_utc": cutoff.isoformat(),
        "runs": total,
        "unreadable": unreadable,
        "skipped_large": skipped_large,
        "warnings": warnings[:TOP],
        "sources": {s: dict(sorted(v.items())) for s, v in sorted(outcomes.items())},
        "rates": rates.as_json(),
        "reasons": reasons.top(),
        "titles": titles.top(),
        "errors": errors.top(),
        "revit_failures": failures.top(),
        "guard_notes": notes.top(),
        "blocked": blocked.top(),
    }


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _percent(ratio: Any) -> str:
    return f"{100 * float(ratio or 0):.1f} %"


def _codes_cell(codes: dict[str, int]) -> str:
    return _cell(", ".join(f"{code} {count}" for code, count in codes.items()))


def _rates_markdown(rates: dict[str, Any] | None) -> list[str]:
    """The failure-rate sections (a report written before they existed has none)."""
    if not rates:
        return []
    first = rates["first_try"]
    lines = [
        "",
        "## Failure rate",
        "",
        f"{rates['calls']} call(s), {rates['failures']} failed: {_percent(rates['rate'])}. "
        f"First try: {first['succeeded']} of {first['tasks']} task(s) succeeded at the first "
        f"call ({_percent(first['share'])}); a failure followed within "
        f"{first['retry_window_min']} min by a call of the same tool is a retry.",
        "",
        f"Scope: {rates['scope']}.",
    ]

    def tools_table(heading: str, rows: list[dict[str, Any]], empty: str) -> None:
        lines.extend(["", f"## {heading}", ""])
        if not rows:
            lines.append(empty)
            return
        lines.append("| Tool | Calls | Failures | Rate | First try | Codes |")
        lines.append("|---" * 6 + "|")
        for r in rows:
            lines.append(
                f"| {_cell(r['tool'])} | {r['calls']} | {r['failures']} | {_percent(r['rate'])} "
                f"| {_percent(r['first_try_share'])} | {_codes_cell(r['codes'])} |"
            )

    shown, every = len(rates["tools"]), rates["tool_count"]
    of = f" (the {shown} most called of {every})" if shown < every else ""
    tools_table(f"Failure rate per tool{of}", rates["tools"], "None.")
    lines += ["", "## Failures per code", ""]
    if rates["codes"]:
        lines.append("| Code or reason | Failures | Share of calls | Tools |")
        lines.append("|---" * 4 + "|")
        for c in rates["codes"]:
            lines.append(
                f"| {_cell(c['code'])} | {c['failures']} | {_percent(c['share_of_calls'])} "
                f"| {c['tools']} |"
            )
    else:
        lines.append("None.")
    tools_table(
        f"Ten worst tools (at least {rates['worst_min_calls']} calls)",
        rates["worst_tools"],
        "None.",
    )
    return lines


def markdown(report: dict[str, Any]) -> str:
    lines = [
        "# RIFT field report",
        "",
        f"Generated {report['generated_utc']}, last {report['days']} day(s): "
        f"{report['runs']} run(s) from {len(report['sources'])} source(s).",
        "",
        *(
            [f"Warning: {w}" for w in report.get("warnings", [])] + [""]
            if report.get("warnings")
            else []
        ),
        "## Runs per source",
        "",
    ]
    outcomes = sorted({o for v in report["sources"].values() for o in v})
    lines.append("| Source | " + " | ".join(outcomes) + " |")
    lines.append("|---" * (len(outcomes) + 1) + "|")
    for source, counts in report["sources"].items():
        lines.append(f"| {source} | " + " | ".join(str(counts.get(o, 0)) for o in outcomes) + " |")
    lines += _rates_markdown(report.get("rates"))
    sections = (
        ("Runs that did not succeed, per reason", "reasons"),
        ("Runs that did not succeed, per title", "titles"),
        ("Script errors", "errors"),
        ("Revit failures", "revit_failures"),
        ("Guard notes", "guard_notes"),
        ("Blocked operations", "blocked"),
    )
    for heading, key in sections:
        lines += ["", f"## {heading}", ""]
        groups = report[key]
        if not groups:
            lines.append("None.")
            continue
        detail = key == "revit_failures"
        head = "| Count | Key | " + ("Severity | Text | " if detail else "")
        lines.append(head + "Sources | Last seen | Examples |")
        lines.append("|---" * (7 if detail else 5) + "|")
        for g in groups:
            row = f"| {g['count']} | {_cell(g['key'])} | "
            if detail:
                row += f"{_cell(g.get('severity'))} | {_cell(g.get('text'))} | "
            examples = "<br>".join(g["examples"])
            row += f"{', '.join(g['sources'])} | {g['last_utc'] or ''} | {examples} |"
            lines.append(row)
    return "\n".join(lines) + "\n"


def write(report: dict[str, Any], out: str | Path) -> list[str]:
    """Writes ``out`` (JSON, or Markdown when it ends in .md, plus the JSON beside it)."""
    path = Path(out)
    if not path.is_absolute():
        raise ValueError(f"the report path must be absolute: {out}")
    path.parent.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    if path.suffix.lower() == ".md":
        path.write_text(markdown(report), encoding="utf-8")
        written.append(str(path))
        path = path.with_suffix(".json")
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    written.append(str(path))
    return written
