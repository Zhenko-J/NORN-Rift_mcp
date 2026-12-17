# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""What the server publishes of its tools' schemas, and the argument keys a call may carry.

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

One thing is added in front of that validation (``refuse_unknown_keys``): a call that carries a
key the tool does not take is refused with ``BAD_REQUEST``, naming the key and the keys the tool
takes. The argument model used to drop such a key silently, and the call ran with a default the
caller had not chosen.
"""

from __future__ import annotations

import difflib
from typing import Any

from .errors import RiftError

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


# -- argument keys ----------------------------------------------------------------------------


def accepted_keys(tool: Any) -> list[str]:
    """The argument keys a call of ``tool`` may carry, in the order of its signature and as a
    client writes them (FastMCP renames a field that would shadow a pydantic attribute and keeps
    the argument's name as its alias)."""
    fields = tool.fn_metadata.arg_model.model_fields
    return [field.alias or name for name, field in fields.items()]


def unknown_keys(tool: Any, arguments: dict[str, Any] | None) -> dict[str, Any] | None:
    """The refusal a call of ``tool`` gets when it carries a key the tool does not take, or
    None. The argument model drops such a key without a word, so a misspelt argument used to
    run with its default; the keys of ``HIDDEN`` are taken by every tool, as they always were.
    """
    accepted = accepted_keys(tool)
    unknown = [k for k in arguments or {} if k not in accepted and k not in HIDDEN]
    if not unknown:
        return None
    shown = [k for k in accepted if k not in HIDDEN]
    hints = []
    for key in unknown:
        close = difflib.get_close_matches(str(key), shown, n=1)
        if close:
            hints.append(f"{key!r}: did you mean {close[0]!r}?")
    error = RiftError(
        "BAD_REQUEST",
        f"{tool.name}: unknown argument {', '.join(repr(k) for k in unknown)}"
        + (f" ({' '.join(hints)})" if hints else "")
        + f"; it takes {', '.join(shown) or 'no argument'}. Nothing was run.",
        {"unknown": unknown, "accepted": shown},
    )
    return {"ok": False, "error": error.to_dict()}


def refuse_unknown_keys(mcp: Any) -> None:
    """Makes every tool of ``mcp`` answer ``BAD_REQUEST`` to a call that carries an unknown key,
    before anything is validated or sent (called once by ``server.build_server``). The check
    sits where calls arrive, so it also covers a tool switched on later."""
    manager = mcp._tool_manager
    call = manager.call_tool

    async def call_tool(
        name: str, arguments: dict[str, Any], context: Any = None, convert_result: bool = False
    ) -> Any:
        tool = manager.get_tool(name)
        refusal = unknown_keys(tool, arguments) if tool is not None else None
        if refusal is None:
            return await call(name, arguments, context=context, convert_result=convert_result)
        return tool.fn_metadata.convert_result(refusal) if convert_result else refusal

    manager.call_tool = call_tool
