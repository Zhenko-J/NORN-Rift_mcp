# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""``rift-mcp selftest``: the acceptance checks of M1-M3 against the Revit that is open.

Every check goes through the same functions as the MCP tools. By default only reads run (plus a
query that tries to write, which the read guard must roll back) and a change sent without a
working mode, which the add-in must refuse with ``MODE_REQUIRED`` (ADR-037). With ``--write`` and
a SANDBOX copy active, write tools run as **dry runs** only in the Heimdall mode (nothing is
kept): the guard, the policy and the receipt are exercised without changing the model. With
``--keep`` one change is dry-run then kept (Heimdall's rule), so that its single undo entry can be
checked in Revit by hand. The selftest keeps its own rule: it never writes outside a SANDBOX copy.

On a document that is not a SANDBOX copy (a reference template, a client project), only pure
reads run: the read-guard check (a transaction rolled back) and the timeout check (two seconds of
busy Revit) are skipped, and so is every write.

The report says, per check, ok / failed / skipped with the reason; the exit code is 0 only when
no check failed. Nothing is written outside the run journal.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from .errors import RiftError
from .fragment import Fragment, SelftestContext, SkipCheck, load_fragments
from .mode import HEIMDALL, ModeState
from .tools import audit as _audit
from .tools import run_modify as _run_modify
from .tools import run_query as _run_query
from .tools import typed as _typed
from .tools.run_query import Caller

#: ADR-041: generic model family templates, by Revit's language (the first found is used).
FAMILY_TEMPLATES = (
    "Metric Generic Model",
    "Modèle générique métrique",
    "Generic Model",
)

#: Typed read tools exercised with no argument (they must answer on any project).
READS = (
    "list_levels",
    "list_views",
    "list_view_templates",
    "list_view_filters",
    "list_sheets",
    "list_titleblocks",
    "list_schedules",
    "list_materials",
    "list_loaded_families",
    "list_shared_parameters",
    "list_project_parameters",
    "get_warnings_summary",
    "audit_model",
)


@dataclass
class Check:
    name: str
    status: str  # ok | failed | skipped
    detail: str = ""
    ms: int = 0


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)
    document: dict[str, Any] | None = None

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if c.status == "failed"]

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for c in self.checks:
            counts[c.status] = counts.get(c.status, 0) + 1
        return {
            "document": self.document,
            "summary": counts,
            "checks": [c.__dict__ for c in self.checks],
        }


async def _run(report: Report, name: str, fn: Callable[[], Awaitable[str]]) -> None:
    started = time.monotonic()
    try:
        detail = await fn()
        report.checks.append(Check(name, "ok", detail, int((time.monotonic() - started) * 1000)))
    except _Skip as skip:
        report.checks.append(Check(name, "skipped", str(skip)))
    except RiftError as exc:
        report.checks.append(
            Check(
                name,
                "failed",
                f"{exc.code}: {exc.message}",
                int((time.monotonic() - started) * 1000),
            )
        )
    except (AssertionError, KeyError, TypeError, ValueError) as exc:
        report.checks.append(
            Check(
                name,
                "failed",
                f"{type(exc).__name__}: {exc}",
                int((time.monotonic() - started) * 1000),
            )
        )


#: A check that does not apply here; fragments raise :class:`rift_mcp.fragment.SkipCheck`.
_Skip = SkipCheck


def fragment_checks() -> tuple[Fragment, ...]:
    """The fragments whose checks the selftest runs (ADR-043): all of them."""
    return load_fragments()


async def run_fragment_checks(report: Report, ctx: SelftestContext, fragment: Fragment) -> None:
    """One fragment's checks, named ``<domain>.<check>``; a check that writes runs only with
    ``--write`` on a SANDBOX copy (dry runs), like the selftest's own."""
    for check in fragment.selftest:

        async def run(check=check) -> str:  # noqa: ANN001 - bound in the loop
            if check.writes and not ctx.write:
                raise _Skip("pass --write to exercise the write path (dry runs only)")
            if check.writes and not ctx.sandbox:
                raise _Skip("writes are tested on a SANDBOX copy only")
            return await check.run(ctx)

        await _run(report, f"{fragment.domain}.{check.name}", run)


async def selftest(client: Caller, *, write: bool = False, keep: bool = False) -> Report:
    report = Report()
    context: dict[str, Any] = {}

    async def get_context() -> str:
        response = await client.call("context", {}, timeout_s=60, tool="selftest")
        context.update(response.get("result") or {})
        doc = context.get("document")
        assert doc, "no active document: open a SANDBOX copy first"
        report.document = {"title": doc.get("title"), "class": doc.get("class")}
        engine = context.get("engine") or {}
        assert engine.get("timeout_available", True), "TIMEOUT_UNAVAILABLE: scripts are refused"
        version = (context.get("revit") or {}).get("version")
        return f"{doc.get('title')} ({doc.get('class')}), Revit {version}"

    await _run(report, "get_context", get_context)
    if report.failed:
        return report
    held = (context.get("mode") or {}).get("mode")
    if held in (HEIMDALL, "loki") and hasattr(client, "modes"):
        # ADR-037 (revision 2026-10-30): the add-in holds a mode chosen by another client or from
        # the ribbon; a request in another mode answers MODE_CHANGED, so the selftest follows it.
        client.modes = ModeState(mode=held, chosen_by="add-in")
    sandbox = (report.document or {}).get("class") == "sandbox"

    def guarded_check(fn: Callable[[], Awaitable[str]]) -> Callable[[], Awaitable[str]]:
        """Checks that open a transaction or hold Revit busy run on a SANDBOX copy only: on any
        other document (a reference template, a client project) the user may be working."""

        async def wrapped() -> str:
            if not sandbox:
                raise _Skip("needs a SANDBOX copy: this check opens a transaction or holds Revit")
            return await fn()

        return wrapped

    def heimdall_only(fn: Callable[[], Awaitable[str]]) -> Callable[[], Awaitable[str]]:
        """Checks of the script guard: Loki trusts assistant scripts (ADR-054), so a script that
        Heimdall refuses runs there and the check does not apply."""

        async def wrapped() -> str:
            if held == "loki":
                raise _Skip("Loki trusts scripts: this guard is Heimdall's")
            return await fn()

        return wrapped

    async def query_ok() -> str:
        out = await _run_query.run_query(
            client, _run_query.RunQueryInput(script="result = doc.Title", title="selftest")
        )
        assert out["run"]["outcome"] == "ok", out["run"].get("outcome")
        return f"{out['run']['timing']['run_ms']} ms"

    async def query_write_is_rolled_back() -> str:
        script = (
            "from Autodesk.Revit.DB import Transaction\n"
            "t = Transaction(doc, 'selftest')\nt.Start()\nt.Commit()\nresult = 1\n"
        )
        try:
            # The server lint refuses this script as a write (E019) before Revit is called: the
            # check is of the add-in's read guard, so the script is sent all the same.
            await _run_query.run_query(
                client,
                _run_query.RunQueryInput(script=script, title="selftest", refuse_writes=False),
            )
        except RiftError as exc:
            assert exc.code == "WRITE_IN_QUERY", exc.code
            return "WRITE_IN_QUERY, rolled back"
        raise AssertionError("a committed transaction in a query was not reported")

    async def import_guard() -> str:
        try:
            await _run_query.run_query(client, _run_query.RunQueryInput(script="import ctypes\n"))
        except RiftError as exc:
            assert "import:ctypes" in (exc.details or {}).get("blocked", []), exc.details
            return "import ctypes refused"
        raise AssertionError("import ctypes was not refused")

    async def deferred_code_refused() -> str:
        # ADR-036 (F-R1): a Revit event handler would run after the run and its guard.
        script = "def later(sender, args):\n    pass\nuiapp.Idling += later\n"
        out = await _run_query.run_query(client, _run_query.RunQueryInput(script=script))
        assert out.get("ok") is False, out
        message = out["error"]["message"]
        assert message.startswith("PolicyError") and "Idling" in message, message
        return "Idling subscription refused before compilation"

    async def system_facade() -> str:
        # ADR-036 (F-R2): no files, environment or reflection behind System.
        script = (
            "result = [hasattr(System, 'IO'), hasattr(System, 'Environment'), "
            "hasattr(System, 'Math')]\n"
        )
        out = await _run_query.run_query(client, _run_query.RunQueryInput(script=script))
        assert out["run"]["outcome"] == "ok", out["run"].get("outcome")
        assert out["run"]["result"] == [False, False, True], out["run"]["result"]
        return "System.IO and System.Environment absent, System.Math present"

    async def timeout() -> str:
        try:
            await _run_query.run_query(
                client, _run_query.RunQueryInput(script="while True:\n    pass\n", timeout_s=2)
            )
        except RiftError as exc:
            assert exc.code == "TIMEOUT", exc.code
            return "infinite loop stopped"
        raise AssertionError("an infinite loop was not stopped")

    async def audit_all() -> str:
        out = await _audit.audit(client, _audit.AuditInput(preset="all", timeout_s=300))
        resume = out["documents"]["00_TOUT"].get("resume", {})
        return ", ".join(f"{k} {v}" for k, v in sorted(resume.items())) or "empty project"

    for name, fn in (
        ("run_query", query_ok),
        ("read_guard_write_in_query", guarded_check(query_write_is_rolled_back)),
        ("import_guard", heimdall_only(import_guard)),
        ("deferred_code_refused", heimdall_only(deferred_code_refused)),
        ("system_facade", heimdall_only(system_facade)),
        ("cooperative_timeout", guarded_check(timeout)),
        ("audit_template_all", audit_all),
    ):
        await _run(report, name, fn)

    for tool in READS:

        async def read(tool: str = tool) -> str:
            out = await _typed.call_typed(client, tool, False, {})
            result = out["result"]
            size = len(result) if isinstance(result, list | dict) else 1
            return f"{size} item(s)"

        await _run(report, tool, read)

    doc_class = (report.document or {}).get("class")
    title = (report.document or {}).get("title") or ""

    async def write_refused_without_mode() -> str:
        # ADR-037: a client that declares no working mode reads only; refused before compiling.
        if getattr(client, "modes", None) is not None:
            raise _Skip("this client declares a working mode")
        try:
            await _run_modify.run_modify(
                client,
                _run_modify.RunModifyInput(script="result = 1\n", expected_document=title),
            )
        except RiftError as exc:
            assert exc.code in ("MODE_REQUIRED",), exc.code
            return "MODE_REQUIRED before anything ran"
        raise AssertionError("a change without a working mode was not refused")

    await _run(report, "policy_refuses_without_mode", write_refused_without_mode)
    if (write or keep) and doc_class == "sandbox" and hasattr(client, "modes"):
        # The write checks below run in Heimdall: dry runs, and a kept change after its dry run.
        client.modes = ModeState(mode=HEIMDALL, chosen_by="selftest")

    async def dry_run(tool: str, args: dict[str, Any], expect: str) -> str:
        if not write:
            raise _Skip("pass --write to exercise the write path (dry runs only)")
        if doc_class != "sandbox":
            raise _Skip("writes are tested on a SANDBOX copy only")
        out = await _typed.call_typed(
            client, tool, True, {**args, "expected_document": title, "dry_run": True}
        )
        assert (out["outcome"], out["reason"]) == ("rolled_back", "dry_run"), (
            out["outcome"],
            out["reason"],
        )
        changes = out.get("changes") or {}
        assert changes.get(expect, 0) >= 1, changes
        return f"rolled back, receipt {expect}={changes.get(expect)}"

    stamp = time.strftime("%H%M%S")
    await _run(
        report,
        "dry_run_create_material",
        lambda: dry_run("create_material", {"name": f"RIFT selftest {stamp}"}, "added"),
    )
    await _run(
        report,
        "dry_run_create_sheet",
        lambda: dry_run("create_sheet", {"number": f"RIFT-{stamp}", "name": "selftest"}, "added"),
    )

    async def family_call(dry: bool) -> dict[str, Any]:
        # ADR-041: the family template's name depends on the language Revit installed.
        last: RiftError | None = None
        for template in FAMILY_TEMPLATES:
            args = {"template": template, "name": f"RIFT selftest family {stamp}"}
            try:
                return await _typed.call_typed(
                    client,
                    "create_family",
                    True,
                    {**args, "expected_document": title, "dry_run": dry},
                )
            except RiftError as exc:
                if "no family template named" not in str(exc) + json.dumps(exc.details or {}):
                    raise
                last = exc
        raise AssertionError(f"no generic model family template found: {last}")

    async def family_lifecycle() -> str:
        # ADR-041 / R1: NewFamilyDocument during a run, LoadFamily under the open group,
        # the family document closed by the guard.
        if not write:
            raise _Skip("pass --write to exercise the write path (dry runs only)")
        if doc_class != "sandbox":
            raise _Skip("writes are tested on a SANDBOX copy only")
        out = await family_call(True)
        assert (out["outcome"], out["reason"]) == ("rolled_back", "dry_run"), (
            out["outcome"],
            out["reason"],
        )
        documents = (out.get("run") or {}).get("documents") or []
        assert documents and all(d.get("closed") for d in documents), documents
        assert (out.get("changes") or {}).get("added", 0) >= 1, out.get("changes")
        return f"family created, loaded and rolled back; {len(documents)} family document(s) closed"

    await _run(report, "family_lifecycle", family_lifecycle)

    async def family_keep_undo() -> str:
        # ADR-041 / R3: kept after its dry run, one undo entry 'Agent: create_family'.
        if not keep:
            raise _Skip("pass --keep to keep one family (one undo entry to check in Revit)")
        if doc_class != "sandbox":
            raise _Skip("writes are tested on a SANDBOX copy only")
        await family_call(True)
        out = await family_call(False)
        assert out["outcome"] == "committed", out["outcome"]
        return f"committed: undo entry 'Agent: create_family', history {out['history_id']}"

    await _run(report, "family_keep_undo", family_keep_undo)

    async def paginated_read() -> str:
        # ADR-042 §2: one page, then the next one, without overlap.
        views = await _typed.call_typed(
            client, "find_elements", False, {"category": "Views", "limit": 1, "offset": 0}
        )
        page = views.get("result") or {}
        assert "next_offset" in page and "total" in page, sorted(page)
        if page.get("truncated"):
            nxt = await _typed.call_typed(
                client,
                "find_elements",
                False,
                {"category": "Views", "limit": 1, "offset": page["next_offset"]},
            )
            a = page["elements"][0]["id"]
            b = (nxt.get("result") or {})["elements"][0]["id"]
            assert a != b, (a, b)
        return f"{page.get('total')} views read one page at a time"

    await _run(report, "paginated_read", paginated_read)

    async def model_create_dry_run() -> str:
        # ADR-042 §1: a model element created and rolled back, with its receipt.
        if not write:
            raise _Skip("pass --write to exercise the write path (dry runs only)")
        if doc_class != "sandbox":
            raise _Skip("writes are tested on a SANDBOX copy only")
        out = await _typed.call_typed(
            client,
            "create_level",
            True,
            {"elevation_mm": 98765, "view_plans": True, "expected_document": title},
        )
        assert (out["outcome"], out["reason"]) == ("rolled_back", "dry_run"), out["outcome"]
        assert (out.get("changes") or {}).get("added", 0) >= 1, out.get("changes")
        return "level and its plans created and rolled back"

    await _run(report, "model_create_dry_run", model_create_dry_run)

    async def kept_change() -> str:
        if not keep:
            raise _Skip("pass --keep to keep one change (one undo entry to check in Revit)")
        if doc_class != "sandbox":
            raise _Skip("writes are tested on a SANDBOX copy only")
        args = {"name": f"RIFT selftest kept {stamp}", "expected_document": title}
        await _typed.call_typed(client, "create_material", True, {**args, "dry_run": True})
        out = await _typed.call_typed(client, "create_material", True, {**args, "dry_run": False})
        assert out["outcome"] == "committed", out["outcome"]
        return f"committed: undo entry 'Agent: create_material', history {out['history_id']}"

    await _run(report, "kept_change", kept_change)

    # ADR-043: the checks the M8 fragments declare, in fragment order.
    ctx = SelftestContext(
        client=client,
        title=title,
        stamp=stamp,
        sandbox=doc_class == "sandbox",
        write=write,
        keep=keep,
    )
    for fragment in fragment_checks():
        await run_fragment_checks(report, ctx, fragment)
    return report
