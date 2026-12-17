# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""``read_many``: several read-only tools in one call, one answer (M8 fragment ``know``).

An audit reads a model with a dozen calls that depend on nothing but each other's absence;
``batch`` takes write tools only. ``read_many {calls: [{tool, arguments}]}`` runs up to
``MAX_CALLS`` reads in order and returns one result per call.

Nothing new reaches the add-in: each call goes through the tool the server already registered
(its argument validation, then the same guarded client path as a direct call: target, host,
lease, read guard, working mode, journal). What ``read_many`` refuses, call by call:

* a tool that is not annotated read-only (``readOnlyHint``): writes run on their own, or in
  ``batch``;
* a read the generated client permission list asks about (risk other than ``auto``, e.g.
  ``capture_view`` or ``get_file_info``): ``read_many`` is allowed in that list, so it must not
  run for the client what the client would have asked the user about;
* a tool not listed now (a toolset switched off, or left out by ``serve --profile``): it is not
  a way round the tool list;
* itself.

A refused or failed call does not stop the others: reads change nothing, so each result stands
alone (``ok`` true with the tool's own answer, or ``ok`` false with the error).
"""

from __future__ import annotations

from typing import Any

from ..errors import RiftError

#: A longer list is refused whole, before anything runs.
MAX_CALLS = 10
#: The keys of one call.
CALL_KEYS = frozenset({"tool", "arguments"})


def _refused(tool: Any, message: str) -> dict[str, Any]:
    return {"tool": tool, "ok": False, "error": {"code": "BAD_REQUEST", "message": message}}


def check_call(session: Any, call: Any) -> tuple[str, dict[str, Any]] | dict[str, Any]:
    """The tool name and arguments of one call, or the refusal that is its result."""
    from ..registry import TOOLS

    if not isinstance(call, dict):
        return _refused(None, "a call is {tool, arguments}")
    name = call.get("tool")
    if not isinstance(name, str) or not name.strip():
        return _refused(None, "a call is {tool, arguments}: tool is the tool's name")
    name = name.strip()
    unknown = sorted(set(call) - CALL_KEYS)
    if unknown:
        return _refused(
            name, f"unknown key {', '.join(map(repr, unknown))}: a call is {{tool, arguments}}"
        )
    arguments = call.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return _refused(name, "arguments is an object: the tool's arguments by name")
    if name == "read_many":
        return _refused(name, "read_many does not run itself")
    spec = next((t for t in TOOLS if t.name == name), None)
    if spec is None or name not in session.toolset_of:
        return _refused(name, f"no tool {name!r} (list_toolsets with a query finds one)")
    if not spec.read_only:
        return _refused(
            name,
            f"{name} is not a read-only tool: read_many runs read-only tools only; call it on "
            "its own (several writes: batch)",
        )
    if spec.risk != "auto":
        return _refused(
            name,
            f"{name} is a read the client may ask the user about (risk {spec.risk}): call it on "
            "its own",
        )
    if name in session.locked:
        return _refused(name, f"{name} is not served in this session")
    if name in session.hidden:
        return _refused(
            name, f"{name} is switched off: enable_toolsets(['{spec.toolset}']) lists it"
        )
    return name, arguments


async def run_call(session: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """One read through the tool the server registered, as a direct call would run it."""
    from mcp.server.fastmcp.exceptions import ToolError

    tool = session.mcp._tool_manager.get_tool(name)
    if tool is None:  # switched off between the check and the call
        return _refused(name, f"{name} is not listed now")
    try:
        out = await tool.run(arguments)
    except ToolError as exc:
        return _failed(name, exc.__cause__ or exc)
    if not isinstance(out, dict):
        return {"tool": name, "ok": True, "result": out}
    return {"tool": name, **out, "ok": out.get("ok") is not False}


def _failed(name: str, cause: BaseException) -> dict[str, Any]:
    """A call the tool itself did not answer: arguments that do not fit its schema (nothing was
    sent: ``BAD_REQUEST`` naming each argument), or an error a direct call would have raised."""
    from pydantic import ValidationError

    if isinstance(cause, ValidationError):
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'arguments'}: {e['msg']}"
            for e in cause.errors()[:10]
        )
        return _refused(name, f"{name}: {problems} (describe_tool gives the schema)")
    error = {"code": "INTERNAL", "message": f"{type(cause).__name__}: {cause}"[:500]}
    return {"tool": name, "ok": False, "error": error}


async def read_many(calls: list[dict[str, Any]]) -> dict[str, Any]:
    from ._know_toolsets import current

    session = current()
    if not isinstance(calls, list) or not calls:
        raise RiftError("BAD_REQUEST", "calls is a list of {tool, arguments}, at least one")
    if len(calls) > MAX_CALLS:
        raise RiftError(
            "BAD_REQUEST",
            f"{len(calls)} calls: read_many runs at most {MAX_CALLS} in one call; split the list",
        )
    results: list[dict[str, Any]] = []
    for call in calls:
        checked = check_call(session, call)
        if isinstance(checked, dict):
            results.append(checked)
            continue
        results.append(await run_call(session, *checked))
    failed = sum(1 for r in results if r["ok"] is False)
    return {"ok": True, "calls": len(results), "failed": failed, "results": results}
