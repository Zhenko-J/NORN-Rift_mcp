# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""What the server publishes of its tools' schemas.

FastMCP derives a tool's input schema from its signature with pydantic. The result is correct
and heavy for a client that receives every schema at once: each property carries a ``title``
nobody reads, each optional argument is an ``anyOf`` with a ``null`` branch and a ``null``
default, and two write arguments that no longer do anything sit on every write tool.

``publish`` rewrites the schema of each registered tool once, when the server is built. What
``tools/list`` sends, what ``describe_tool`` returns and what ``docs/pamphlet/schemas.json``
shows are all that rewritten schema: one function, so they cannot disagree.

Argument validation is not touched. It runs on the argument model FastMCP built from the
signature, which still declares every argument: an explicit ``null`` and the two hidden keys
are accepted exactly as before.
"""

from __future__ import annotations

from typing import Any

#: Arguments still accepted and no longer published: ``allow_reference`` has had no effect since
#: ADR-037, and ``policy`` (``ask``: the Keep/Discard dialog in Revit) is never needed. A call
#: that carries them is served as before; ``fragment.RESERVED_ARGS`` keeps a fragment from
#: giving either name to an argument of its own.
HIDDEN = frozenset({"allow_reference", "policy"})

#: JSON Schema keywords whose value holds schemas: a map of them, a list of them, or one. Every
#: other value (``default``, ``enum``, ``const``, ``required``…) is data and is copied as it is;
#: the names under ``properties`` are argument names, and one of them may be ``title``.
_MAPS = frozenset({"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"})
_LISTS = frozenset({"anyOf", "oneOf", "allOf", "prefixItems"})
_SINGLE = frozenset(
    {
        "items",
        "additionalProperties",
        "unevaluatedProperties",
        "unevaluatedItems",
        "propertyNames",
        "contains",
        "not",
        "if",
        "then",
        "else",
    }
)
_NULL = {"type": "null"}


def without_titles(node: Any) -> Any:
    """``node`` without the ``title`` keyword, at every depth a schema can sit."""
    return _rewrite(node, collapse=False)


def lighter(node: Any) -> Any:
    """``node`` without ``title`` keywords and without ``null`` branches: ``anyOf: [X, null]``
    becomes ``X`` (several other branches stay an ``anyOf``), and a ``default`` of ``null`` is
    dropped wherever the schema no longer admits ``null``. The argument stays optional: it is
    not in ``required``."""
    return _rewrite(node, collapse=True)


def _rewrite(node: Any, *, collapse: bool) -> Any:
    if not isinstance(node, dict):
        return node  # a boolean schema, or data
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "title":
            continue
        if key in _MAPS and isinstance(value, dict):
            out[key] = {name: _rewrite(sub, collapse=collapse) for name, sub in value.items()}
        elif key in _LISTS and isinstance(value, list):
            out[key] = [_rewrite(sub, collapse=collapse) for sub in value]
        elif key in _SINGLE:
            out[key] = _rewrite(value, collapse=collapse)
        else:
            out[key] = value
    if not collapse:
        return out
    nullable = False
    branches = out.get("anyOf")
    if isinstance(branches, list) and _NULL in branches:
        rest = [b for b in branches if b != _NULL]
        if rest:
            del out["anyOf"]
            only = rest[0]
            if len(rest) == 1 and isinstance(only, dict) and not set(only) & set(out):
                out = dict(sorted({**only, **out}.items()))
            else:
                out["anyOf"] = rest
                out = dict(sorted(out.items()))
        else:
            nullable = True
    kind = out.get("type")
    if kind is None and "anyOf" not in out:
        nullable = True  # no constraint on the type: null is a value like another
    elif kind == "null" or (isinstance(kind, list) and "null" in kind):
        nullable = True
    if not nullable and "default" in out and out["default"] is None:
        del out["default"]
    return out


def published_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The input schema a client is given for a tool whose signature yields ``schema``."""
    out: dict[str, Any] = lighter(schema)
    properties = out.get("properties")
    if isinstance(properties, dict):
        out["properties"] = {k: v for k, v in properties.items() if k not in HIDDEN}
    required = out.get("required")
    if isinstance(required, list):
        out["required"] = [k for k in required if k not in HIDDEN]
    return out


def publish(mcp: Any) -> None:
    """Rewrites the schemas of every tool registered on ``mcp`` (called once by
    ``server.build_server``, before toolsets are narrowed, so that a tool switched on later is
    published the same way). An output schema only loses its titles: what a tool returns may
    be ``null``."""
    for tool in mcp._tool_manager.list_tools():
        tool.parameters = published_schema(tool.parameters)
        meta = tool.fn_metadata
        if meta.output_schema is not None:
            meta.output_schema = without_titles(meta.output_schema)
            tool.__dict__.pop("output_schema", None)  # a cached property of the tool
