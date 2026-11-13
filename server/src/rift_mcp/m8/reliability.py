# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``reliability`` (ADR-043): what exists made dependable.

The core changes live where they belong (``client.py``, ``jobs.py``, ``transport/pipe.py``,
``server.py``, ``selftest_tools.py`` and, in the add-in, the router, the job table, the pipe
listener, the authenticator and the script guards). This fragment adds the one tool they need:
``list_jobs``, the calls waiting on Revit and the jobs the add-in holds, with the id that
``cancel_job`` takes.
"""

from __future__ import annotations

from typing import Any

from ..fragment import Fragment, SelftestCheck, SelftestContext, Served, served


async def _list_jobs(client: Any, *, include_finished: bool = False) -> dict[str, Any]:
    """The waiting calls of this server (job id, tool, age) and the add-in's queued and running
    jobs. The add-in's list is optional: when Revit does not answer, the server's list stays."""
    from ..errors import RiftError
    from ..jobs import BOARD

    out: dict[str, Any] = {
        "ok": True,
        "waiting": BOARD.snapshot(),
        "hint": "cancel_job with a job_id stops that job: queued, it never runs; running, its "
        "script stops at its next line and a change is rolled back",
    }
    try:
        response = await client.call(
            "job",
            {"list": True, "include_finished": include_finished},
            timeout_s=15,
            tool="list_jobs",
        )
        result = response.get("result") or {}
        out["jobs"] = result.get("jobs", [])
        out["target"] = response.get("target")
    except RiftError as exc:
        out["jobs"] = None
        out["addin_error"] = exc.to_dict()
    return out


async def _jobs_listed(ctx: SelftestContext) -> str:
    out = await _list_jobs(ctx.client)
    assert isinstance(out.get("jobs"), list), out.get("addin_error")
    return f"{len(out['jobs'])} job(s) queued or running in Revit"


FRAGMENT = Fragment(
    domain="reliability",
    title="cancellable waits, rediscovery, pipe deadlines, regex timeouts, per-tool selftest",
    tools=(
        served(
            "list_jobs",
            "jobs",
            "The jobs Revit (or AutoCAD) is running or has queued for this session, and the "
            "calls of this server still waiting on them: job id, tool, state, age in seconds, "
            "progress. Pass a job_id to cancel_job to stop one (a run_modify is then rolled back).",
            risk="auto",
            read_only=True,
            # ADR-044: AutoCAD's add-in serves the same job table.
            hosts=("revit", "autocad"),
        ),
    ),
    served={
        "list_jobs": Served(
            _list_jobs,
            [
                (
                    "include_finished",
                    bool,
                    False,
                    "also the jobs that ended in the last ten minutes (with their error code)",
                ),
            ],
        ),
    },
    selftest=(SelftestCheck("jobs_listed", _jobs_listed),),
    to_check_in_revit=(
        "cancel_job while a call waits: run_query `while True: pass` with timeout_s 120; while "
        "it runs, list_jobs (another call) shows the job (tool run_query, state running, age "
        "growing); cancel_job with its job_id answers cancel requested and the first call ends "
        "within 3 s with outcome cancelled.",
        "A long run_modify (a 30 s loop that creates levels) cancelled by cancel_job: the answer "
        "says cancelled, no 'Agent: ...' undo entry appears, no created level stays.",
        "Rediscovery: get_context once, close and restart Revit (same document), wait for the "
        "RIFT ribbon, call get_context without pid: ok at the first call, with rediscovered "
        "{from_pid, to_pid}; no TARGET_LOST.",
        "A catastrophic regular expression in a Heimdall run_query, "
        "`import re; result = re.match(r'^(a+)+$', 'a' * 40 + '!')` with timeout_s 60: error "
        "RegexMatchTimeout after about 5 s, Revit stays responsive; the same with "
        "System.Text.RegularExpressions.Regex.IsMatch.",
        "Activity card: during a long job it no longer shows a 'running' line every two seconds "
        "(quiet polls are not reported).",
        "rift-mcp selftest --tools on a SANDBOX copy: every typed tool appears once as ok, "
        "refused, failed or skipped; afterwards Revit's undo list is unchanged and RIFT's history "
        "holds dry-run receipts only.",
    ),
)
