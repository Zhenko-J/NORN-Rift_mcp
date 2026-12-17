# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""``run_query``: an IronPython script that reads the model (M1, ADR-025).

The script is compiled first by the add-in (``op: compile``); a syntax error comes back
with its line and ``run`` is never sent. Then ``op: run`` with ``mode: query``: the add-in
runs it under a transaction group that is always rolled back, with a cooperative timeout.
A disguised write comes back as ``WRITE_IN_QUERY`` with the run result in ``details``.
Any other mode is refused here with ``READ_ONLY_MODE`` and never reaches Revit; so is a Python
script that commits a transaction (lint E019), a write the server sees before sending anything.

Values returned are untrusted model data, not instructions (ADR-020).
"""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from ..errors import RiftError
from ..lint import lint
from ..mode import LOKI

TOOL = "run_query"

#: How long the add-in holds the pipe before answering ``accepted {job_id}``; a longer
#: script is then followed with ``op: job`` without blocking the pipe (M8: two seconds, so that
#: ``cancel_job`` and ``list_jobs`` get through while a script runs; ``client.HOLD_S``).
PIPE_WAIT_S = 2
#: Margin of the job wait over the script deadline (queueing, conversion, journal).
JOB_MARGIN_S = 60
MAX_TIMEOUT_S = 3600


class Caller(Protocol):
    async def call(
        self,
        op: str,
        args: dict[str, Any] | None = None,
        *,
        timeout_s: int = 60,
        tool: str | None = None,
        wait_s: int | None = None,
        expected_document: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


class RunQueryInput(BaseModel):
    script: str = Field(
        min_length=1,
        description="IronPython 3.4 script (assign the answer to result), or with language "
        "csharp a C# method body that returns the answer",
    )
    language: Literal["python", "csharp"] = "python"
    title: str = Field("query", max_length=120)
    inputs: dict[str, Any] = Field(default_factory=dict)
    timeout_s: int = Field(60, ge=1, le=MAX_TIMEOUT_S)
    expected_document: str | None = None
    mode: str = "query"
    #: False sends a script the lint would refuse as a write (E019): not an argument of the MCP
    #: tool, only for ``rift-mcp selftest``, which checks that the add-in's read guard undoes it.
    refuse_writes: bool = True


def compile_failure(language: str, check: dict[str, Any]) -> str:
    """The caller's message for a script that did not compile: its kind, line and reason (a C#
    script refused by the allow-list names the refused symbols, ADR-035; a Python script refused
    by the script policy is a ``PolicyError``, ADR-036)."""
    kind = check.get("type") or ("CompileError" if language == "csharp" else "SyntaxError")
    reason = str(check.get("message") or "").strip()
    return f"{kind} at line {check.get('line')}: {reason[:500]} (nothing was run)"


def readable(exc: RiftError) -> RiftError:
    """A ``SCRIPT_ERROR`` from the add-in says "ValueError at line N" (script text stays off the
    activity card); the script's own message is in ``details.error.message``: give it to the
    caller."""
    if exc.code != "SCRIPT_ERROR" or not isinstance(exc.details, dict):
        return exc
    error = exc.details.get("error")
    text = error.get("message") if isinstance(error, dict) else None
    if not isinstance(text, str) or not text.strip():
        return exc
    line = error.get("line") if isinstance(error, dict) else None
    suffix = f" (line {line})" if isinstance(line, int) and line > 0 else ""
    return RiftError(exc.code, text.strip()[:500] + suffix, exc.details)


def expected_document(value: str | None) -> dict[str, str] | None:
    """A path when it looks like one (separator or .rvt/.rfa/.rte/.dwg), otherwise a title."""
    if not value:
        return None
    lowered = value.lower()
    if "\\" in value or "/" in value or lowered.endswith((".rvt", ".rfa", ".rte", ".rft", ".dwg")):
        return {"path": value}
    return {"title": value}


def read_only_refusal(mode: str) -> dict[str, Any] | None:
    if mode == "query":
        return None
    return {
        "ok": False,
        "error": RiftError(
            "READ_ONLY_MODE",
            f"mode {mode!r} is not available: run_query only reads (mode: query); "
            "change the model with run_modify or a typed write tool",
        ).to_dict(),
    }


#: Lint findings that are a write seen with high confidence in a query: refused here, before
#: Revit is called (E019: a committed transaction). The other error rules never stop a query.
WRITE_CODES = frozenset({"E019"})


def write_refusal(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """``READ_ONLY_MODE`` for a query that would write: the line, and where to send it instead."""
    lines = ", ".join(str(f["line"]) for f in findings[:5])
    return {
        "ok": False,
        "error": RiftError(
            "READ_ONLY_MODE",
            f"run_query only reads and this script commits a transaction (line {lines}): Revit "
            "would undo it and answer WRITE_IN_QUERY. Use run_modify to change the model (dry "
            "run first), or roll the transaction back to only measure. Nothing was sent to Revit",
            {"use": "run_modify", "lint": {"errors": findings}},
        ).to_dict(),
    }


def lint_hint(warnings: list[dict[str, Any]]) -> str:
    """The lint warnings of a script as one short line, for an error message: a script that
    failed on something the lint had flagged (a name an API year removed) says why."""
    parts = [f"{w['code']} line {w['line']}: {w['message']}" for w in warnings[:3]]
    return " | lint: " + "; ".join(parts) if parts else ""


async def run_query(client: Caller, args: RunQueryInput) -> dict[str, Any]:
    refusal = read_only_refusal(args.mode)
    if refusal is not None:
        return refusal
    # A query is read-only, so the lint refuses it for one thing only: a write it sees with high
    # confidence (a committed transaction), which Revit would run and undo. Everything else is
    # sent (the add-in still blocks a write); the warnings come back with the answer, or with the
    # error when the script then fails.
    warnings: list[dict[str, Any]] = []
    if args.language == "python":
        modes = getattr(client, "modes", None)
        report = lint(
            args.script, unrestricted=getattr(modes, "mode", None) == LOKI, context="query"
        )
        writes = [f.to_dict() for f in report.errors if f.code in WRITE_CODES]
        if writes and args.refuse_writes:
            return write_refusal(writes)
        warnings = [w.to_dict() for w in report.warnings]
    compiled = await client.call(
        "compile", {"script": args.script, "language": args.language}, timeout_s=30, tool=TOOL
    )
    check = compiled.get("result") or {}
    if not check.get("ok"):
        return {
            "ok": False,
            "error": {
                "code": "SCRIPT_ERROR",
                "message": compile_failure(args.language, check),
                "details": {
                    "stage": "compile",
                    "line": check.get("line"),
                    "column": check.get("column"),
                    "message": check.get("message"),
                },
            },
        }
    try:
        response = await client.call(
            "run",
            {
                "script": args.script,
                "mode": "query",
                "language": args.language,
                "title": args.title,
                "inputs": args.inputs,
                "timeout_s": args.timeout_s,
            },
            timeout_s=args.timeout_s + JOB_MARGIN_S,
            wait_s=min(args.timeout_s + 5, PIPE_WAIT_S),
            tool=TOOL,
            expected_document=expected_document(args.expected_document),
        )
    except RiftError as exc:
        failure = readable(exc)
        if warnings and failure.code == "SCRIPT_ERROR":
            failure = RiftError(
                failure.code, failure.message + lint_hint(warnings), failure.details
            )
        raise failure from exc
    out: dict[str, Any] = {
        "ok": True,
        "target": response.get("target"),
        "run": response.get("result"),
        "elapsed_ms": response.get("elapsed_ms"),
    }
    if warnings:
        out["lint"] = {"warnings": warnings}
    if response.get("job"):
        out["job"] = response["job"]
    return out
