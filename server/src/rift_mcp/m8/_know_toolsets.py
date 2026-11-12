# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Toolsets switched on and off during a session (ADR-043, domain ``know``).

With some 200 tools, a client's context is heavy. ``rift-mcp serve --toolsets a,b`` narrows the
list at start-up (ADR-042); ``serve --toolsets-on-demand`` starts with the core only (the toolsets
``server.ALWAYS_SERVED``: context, session, targets, code, history, jobs, safety, ui, documents) and
the assistant lists the others (``list_toolsets``) and switches them on (``enable_toolsets``) or off
(``disable_toolsets``); the server sends MCP ``notifications/tools/list_changed`` after a change.

What this never does: hide a toolset of the core (the safety tools stay listed), change a risk or
an annotation, or touch the permission list (generated from the registry, it still covers every
tool). A tool switched off is not served until it is switched on again.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

#: One line per toolset; a toolset without one is described by its first tools.
LINES: dict[str, str] = {
    "context": "what the served Revit instance holds: document, view, selection, mode",
    "session": "working mode, confirmations, result references, toolsets and tool schemas",
    "targets": "several Revit or AutoCAD instances: list them, pin one",
    "code": "IronPython or C# scripts (run_query, run_modify) and the API they may name",
    "history": "change receipts and their reasons",
    "jobs": "cancel a long job",
    "safety": "survey a change, batch writes, logs",
    "ui": "show, select, activate in Revit",
    "documents": "open, save, close, synchronise, launch Revit",
    "elements": "find elements and read their parameters, geometry and relations",
    "parameters": "shared and project parameters, values in and out (import_parameters)",
    "exports": "PDF, DWG, IFC, NWC, images, CSV exports",
    "families": "families and types: load, create, edit, rename, duplicate",
    "model": "levels, grids, walls, floors, roofs, ceilings, columns, beams",
    "views and sheets": "views, sheets, viewports, callouts, revisions",
    "view templates": "view templates: list, apply, duplicate, audit",
    "filters and graphics": "view filters, overrides, category visibility",
    "schedules": "schedules: create, read, fields, sort and filter",
    "annotation": "tags, dimensions, text, filled regions, detail lines",
    "rooms": "rooms, areas, boundaries, finishes",
    "materials": "materials and their assets",
    "mep": "ducts, pipes, systems, connectors, fittings",
    "structure": "structural framing, foundations, rebar, loads",
    "links": "Revit links and CAD imports",
    "organisation": "worksets, phases, groups, selection sets, scope boxes",
    "geometry": "measure, ray casting, clashes, volumes",
    "lint": "warnings, untagged and undimensioned elements, purge",
    "audit": "template and model audits",
    "baked commands": "baked commands: propose, review, run",
    "autocad": "AutoCAD drawings: layers, blocks, entities",
}


class SessionToolsets:
    """The toolsets a server lists now; tools switched off are kept to be listed again."""

    def __init__(self, mcp: Any, always: frozenset[str], initial: frozenset[str] | None) -> None:
        from ..registry import TOOLS

        self.mcp = mcp
        self.always = always
        self.mode = "all" if initial is None else "narrowed"
        served = {t.name for t in mcp._tool_manager.list_tools()}
        #: tool name -> toolset, for every tool this server serves (listed or not).
        self.toolset_of: dict[str, str] = {t.name: t.toolset for t in TOOLS if t.name in served}
        self.hidden: dict[str, Any] = {}
        if initial is not None:
            keep = initial | always
            for name, toolset in self.toolset_of.items():
                if toolset not in keep:
                    self.hidden[name] = mcp._tool_manager.get_tool(name)
                    mcp.remove_tool(name)

    def counts(self) -> Counter[str]:
        return Counter(self.toolset_of.values())

    def listed(self, toolset: str) -> bool:
        return any(t == toolset and n not in self.hidden for n, t in self.toolset_of.items())

    def describe(self) -> dict[str, Any]:
        counts = self.counts()
        rows = []
        for toolset in sorted(counts):
            names = sorted(n for n, t in self.toolset_of.items() if t == toolset)
            line = LINES.get(toolset) or ", ".join(names[:4]) + ("…" if len(names) > 4 else "")
            rows.append(
                {
                    "toolset": toolset,
                    "tools": counts[toolset],
                    "enabled": self.listed(toolset),
                    "core": toolset in self.always,
                    "line": line,
                }
            )
        return {
            "ok": True,
            "mode": self.mode,
            "toolsets": rows,
            "tools_listed": len(self.toolset_of) - len(self.hidden),
            "tools_total": len(self.toolset_of),
            "note": "enable_toolsets lists more tools; the core toolsets are always listed",
        }

    def _check(self, toolsets: list[str]) -> list[str]:
        from ..errors import RiftError

        wanted = [str(t).strip() for t in toolsets or [] if str(t).strip()]
        if not wanted:
            raise RiftError("BAD_REQUEST", "name at least one toolset (list_toolsets shows them)")
        known = set(self.toolset_of.values())
        by_lower = {k.lower(): k for k in known}
        unknown = [t for t in wanted if t.lower() not in by_lower]
        if unknown:
            raise RiftError(
                "BAD_REQUEST",
                f"unknown toolset {', '.join(map(repr, unknown))} "
                f"(known: {', '.join(sorted(known))})",
            )
        return [by_lower[t.lower()] for t in wanted]

    def enable(self, toolsets: list[str]) -> list[str]:
        names = set(self._check(toolsets))
        added = []
        for name, toolset in self.toolset_of.items():
            if toolset in names and name in self.hidden:
                self.mcp._tool_manager._tools[name] = self.hidden.pop(name)
                added.append(name)
        return sorted(added)

    def disable(self, toolsets: list[str]) -> list[str]:
        from ..errors import RiftError

        names = set(self._check(toolsets))
        core = sorted(names & self.always)
        if core:
            raise RiftError(
                "BAD_REQUEST",
                f"{', '.join(core)}: core toolsets (session, safety, documents…) stay listed",
            )
        removed = []
        for name, toolset in self.toolset_of.items():
            if toolset in names and name not in self.hidden:
                tool = self.mcp._tool_manager.get_tool(name)
                if tool is not None:
                    self.hidden[name] = tool
                    self.mcp.remove_tool(name)
                    removed.append(name)
        if self.mode == "all":
            self.mode = "narrowed"
        return sorted(removed)

    def tool(self, name: str) -> Any:
        return self.mcp._tool_manager.get_tool(name) or self.hidden.get(name)


_SESSION: SessionToolsets | None = None


def attach(
    mcp: Any, always: frozenset[str], toolsets: frozenset[str] | None, on_demand: bool
) -> SessionToolsets:
    """Called by ``server.build_server`` once every tool is registered: narrows the list (start-up
    ``--toolsets``, or the core only with ``on_demand``) and announces ``tools.listChanged``."""
    from mcp.server.lowlevel.server import NotificationOptions

    global _SESSION
    initial = frozenset() if on_demand else toolsets
    session = SessionToolsets(mcp, always, initial if (on_demand or toolsets) else None)
    if on_demand:
        session.mode = "on_demand"
    low = mcp._mcp_server
    original = low.create_initialization_options

    def options(notification_options: Any = None, experimental_capabilities: Any = None) -> Any:
        notes = notification_options or NotificationOptions()
        notes.tools_changed = True
        return original(notes, experimental_capabilities)

    low.create_initialization_options = options
    _SESSION = session
    return session


def current() -> SessionToolsets:
    from ..errors import RiftError

    if _SESSION is None:
        raise RiftError("BAD_REQUEST", "toolsets are not managed by this server")
    return _SESSION


async def _notify() -> bool:
    """``notifications/tools/list_changed`` to the client of the current request."""
    session = current()
    try:
        await session.mcp.get_context().session.send_tool_list_changed()
    except Exception:  # noqa: BLE001 - no request context (tests), or a closed session
        return False
    return True


def list_toolsets() -> dict[str, Any]:
    return current().describe()


async def enable_toolsets(toolsets: list[str]) -> dict[str, Any]:
    added = current().enable(toolsets)
    notified = await _notify() if added else False
    return {
        "ok": True,
        "enabled": sorted({current().toolset_of[n] for n in added}) or toolsets,
        "tools_added": added,
        "notified": notified,
        "tools_listed": len(current().toolset_of) - len(current().hidden),
    }


async def disable_toolsets(toolsets: list[str]) -> dict[str, Any]:
    removed = current().disable(toolsets)
    notified = await _notify() if removed else False
    return {
        "ok": True,
        "disabled": toolsets,
        "tools_removed": removed,
        "notified": notified,
        "tools_listed": len(current().toolset_of) - len(current().hidden),
    }


def _example(schema: dict[str, Any]) -> dict[str, Any]:
    """Arguments for a first call: the required ones, with a value of their type."""
    props = schema.get("properties") or {}
    out: dict[str, Any] = {}
    for name in schema.get("required") or []:
        p = props.get(name) or {}
        kinds = [p.get("type")] + [a.get("type") for a in p.get("anyOf") or []]
        if "expected_document" == name:
            out[name] = "<document title, as get_context shows it>"
        elif "integer" in kinds:
            out[name] = 0
        elif "number" in kinds:
            out[name] = 0.0
        elif "boolean" in kinds:
            out[name] = False
        elif "array" in kinds:
            out[name] = []
        elif "object" in kinds:
            out[name] = {}
        else:
            out[name] = f"<{name}>"
    if "dry_run" in props:
        out["dry_run"] = True
    return out


def describe_tool(name: str) -> dict[str, Any]:
    """A tool's contract: registry entry, input schema, whether it is listed now, an example."""
    from ..errors import RiftError
    from ..registry import TOOLS

    spec = next((t for t in TOOLS if t.name == name.strip()), None)
    if spec is None:
        close = sorted(t.name for t in TOOLS if name.strip().lower() in t.name)[:10]
        raise RiftError(
            "BAD_REQUEST", f"no tool {name!r}" + (f" (close: {', '.join(close)})" if close else "")
        )
    session = _SESSION
    tool = session.tool(spec.name) if session is not None else None
    out: dict[str, Any] = {
        "ok": True,
        "name": spec.name,
        "toolset": spec.toolset,
        "wave": spec.wave,
        "risk": spec.risk,
        "status": spec.status,
        "read_only": spec.read_only,
        "destructive": spec.destructive,
        "hosts": list(spec.hosts),
        "description": spec.description,
    }
    if tool is not None:
        schema = dict(tool.parameters or {})
        out["input_schema"] = schema
        out["example"] = {"tool": spec.name, "arguments": _example(schema)}
    listed = session is None or spec.name not in session.hidden
    out["listed"] = listed and tool is not None
    if session is not None and spec.name in session.hidden:
        out["hint"] = f"switched off: enable_toolsets(['{spec.toolset}']) lists it again"
    elif tool is None:
        out["hint"] = "not served by this server (status or start-up --toolsets)"
    return out
