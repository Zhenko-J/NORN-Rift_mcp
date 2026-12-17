# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""What the server publishes of its tools' schemas, and the argument keys it accepts
(pro-grade phase 1): lighter schemas, the same validation."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from test_tools import COMPILE_OK, LEASE_OK, FakeAddin, _client

from rift_mcp import catalog, publish
from rift_mcp.domains import _know_toolsets
from rift_mcp.server import ClientPool, build_server

NULL = {"type": "null"}


def _server(addin: FakeAddin, **kwargs: Any) -> Any:
    return build_server(ClientPool(lambda _pid: _client(addin)), **kwargs)


def _payload(out: Any) -> dict[str, Any]:
    if isinstance(out, tuple):
        return out[1] if isinstance(out[1], dict) else json.loads(out[0][0].text)
    return json.loads(out[0].text)


def _find_elements_addin() -> FakeAddin:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "ok",
            "result": {"tool": "find_elements", "result": {"total": 3}, "run": {"outcome": "ok"}},
        },
    )
    return addin


def _nodes(node: Any) -> Iterator[dict[str, Any]]:
    """Every schema inside ``node``, itself included (argument names are not keywords)."""
    if not isinstance(node, dict):
        return
    yield node
    for key, value in node.items():
        if key in ("properties", "$defs", "patternProperties") and isinstance(value, dict):
            for sub in value.values():
                yield from _nodes(sub)
        elif key in ("anyOf", "oneOf", "allOf", "prefixItems") and isinstance(value, list):
            for sub in value:
                yield from _nodes(sub)
        elif key in ("items", "additionalProperties"):
            yield from _nodes(value)


# -- the rewrite itself -------------------------------------------------------------------------


def test_titles_go_and_an_argument_called_title_stays() -> None:
    schema = {
        "title": "run_queryArguments",
        "type": "object",
        "properties": {
            "title": {"title": "Title", "type": "string", "default": "query"},
            "inputs": {
                "title": "Inputs",
                "type": "object",
                "additionalProperties": {"title": "Value", "type": "integer"},
                "default": {"title": "kept: a default is data, not a schema"},
            },
            "rows": {"title": "Rows", "type": "array", "items": {"title": "Row", "type": "string"}},
        },
        "required": ["title"],
    }
    assert publish.lighter(schema) == {
        "type": "object",
        "properties": {
            "title": {"type": "string", "default": "query"},
            "inputs": {
                "type": "object",
                "additionalProperties": {"type": "integer"},
                "default": {"title": "kept: a default is data, not a schema"},
            },
            "rows": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["title"],
    }
    assert "title" in schema  # the schema given is not changed in place


def test_a_null_branch_is_collapsed_and_its_null_default_dropped() -> None:
    one = {
        "anyOf": [{"type": "integer", "minimum": 1}, NULL],
        "default": None,
        "description": "view id",
        "title": "View",
    }
    assert publish.lighter(one) == {"description": "view id", "minimum": 1, "type": "integer"}
    several = {"anyOf": [{"type": "integer"}, {"type": "string"}, NULL], "default": None}
    assert publish.lighter(several) == {"anyOf": [{"type": "integer"}, {"type": "string"}]}
    # A default that is not null is kept; so is a branch list without null.
    assert publish.lighter({"anyOf": [{"type": "boolean"}, NULL], "default": True}) == {
        "default": True,
        "type": "boolean",
    }
    plain = {"anyOf": [{"type": "integer"}, {"type": "string"}], "description": "id or name"}
    assert publish.lighter(plain) == plain
    # Nested: the items of a list, a branch of a branch.
    nested = {"type": "array", "items": {"anyOf": [{"type": "number"}, NULL]}}
    assert publish.lighter(nested) == {"type": "array", "items": {"type": "number"}}


def test_a_null_default_is_kept_only_where_null_is_a_value() -> None:
    assert publish.lighter({"type": "array", "default": None}) == {"type": "array"}
    assert publish.lighter({"default": None, "description": "anything"}) == {
        "default": None,
        "description": "anything",
    }
    assert publish.lighter({"type": ["string", "null"], "default": None}) == {
        "type": ["string", "null"],
        "default": None,
    }
    assert publish.lighter({"anyOf": [NULL], "default": None}) == {"anyOf": [NULL], "default": None}
    # A branch that shares a keyword with its parent is not merged into it.
    clash = {"anyOf": [{"type": "string", "description": "inner"}, NULL], "description": "outer"}
    assert publish.lighter(clash) == {
        "anyOf": [{"type": "string", "description": "inner"}],
        "description": "outer",
    }


def test_an_output_schema_only_loses_its_titles() -> None:
    out = {
        "title": "xOutput",
        "type": "object",
        "properties": {"n": {"anyOf": [NULL], "title": "N"}},
    }
    assert publish.without_titles(out) == {
        "type": "object",
        "properties": {"n": {"anyOf": [NULL]}},
    }


# -- what the server publishes ------------------------------------------------------------------


async def test_no_published_schema_carries_a_title_or_a_null_branch() -> None:
    tools = await _server(FakeAddin()).list_tools()
    assert len(tools) > 300
    for tool in tools:
        for node in _nodes(tool.inputSchema):
            assert "title" not in node, tool.name
            assert NULL not in node.get("anyOf", []), tool.name
            if "default" in node and node["default"] is None:
                assert "type" not in node and "anyOf" not in node, tool.name
        for node in _nodes(tool.outputSchema or {}):
            assert "title" not in node, tool.name
    by_name = {t.name: t for t in tools}
    props = by_name["run_query"].inputSchema["properties"]
    assert props["title"] == {"default": "query", "type": "string"}  # the argument, not a keyword
    assert props["pid"] == {"type": "integer"}
    assert by_name["run_query"].inputSchema["required"] == ["script"]
    view = by_name["find_elements"].inputSchema["properties"]["view"]
    assert view == {
        "anyOf": [{"type": "integer"}, {"type": "string"}],
        "description": "only what this view shows",
    }
    assert by_name["get_context"].outputSchema == {"additionalProperties": True, "type": "object"}


async def test_the_listing_the_description_and_the_served_list_show_the_same_schema() -> None:
    tools = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    listed = json.loads(catalog.schemas_path().read_text(encoding="utf-8"))["tools"]
    assert {t["name"] for t in listed} == set(tools)
    for entry in listed:
        assert entry["inputSchema"] == tools[entry["name"]].inputSchema, entry["name"]
    for name in ("find_elements", "create_wall", "run_modify"):
        described = _know_toolsets.describe_tool(name)
        assert described["input_schema"] == tools[name].inputSchema, name


async def test_a_tool_switched_on_later_is_published_the_same_way() -> None:
    full = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    server = _server(FakeAddin(), on_demand=True)
    assert "create_wall" not in {t.name for t in await server.list_tools()}
    _know_toolsets.current().enable(["model"])
    later = {t.name: t for t in await server.list_tools()}
    assert later["create_wall"].inputSchema == full["create_wall"].inputSchema


async def test_an_explicit_null_is_still_accepted() -> None:
    """The published schema no longer shows the null branch; validation still takes null and
    treats it as the argument left out."""
    addin = _find_elements_addin()
    args = {"category": "Walls", "view": None, "rules": None, "expected_document": None}
    out = _payload(await _server(addin).call_tool("find_elements", {**args, "pid": None}))
    assert out["ok"] is True
    assert addin.calls[1]["args"]["inputs"] == {"category": "Walls", "limit": 500, "offset": 0}


async def test_the_two_dead_write_arguments_are_not_published() -> None:
    tools = await _server(FakeAddin()).list_tools()
    for tool in tools:
        assert not publish.HIDDEN & set(tool.inputSchema.get("properties", {})), tool.name
        assert not publish.HIDDEN & set(tool.inputSchema.get("required", [])), tool.name
    by_name = {t.name: t for t in tools}
    # What a write still shows of the shared arguments.
    assert list(by_name["create_sheet"].inputSchema["properties"])[-4:] == [
        "expected_document",
        "dry_run",
        "timeout_s",
        "pid",
    ]
    assert "dry_run" in by_name["run_modify"].inputSchema["properties"]
    assert "dry_run" in by_name["run_baked_tool"].inputSchema["properties"]


async def test_the_shared_arguments_say_little_and_the_instructions_explain_them_once() -> None:
    from rift_mcp.server import INSTRUCTIONS
    from rift_mcp.tools import operations, typed

    tools = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    write = tools["create_sheet"].inputSchema["properties"]
    assert write["expected_document"] == {"description": "document to change", "type": "string"}
    assert write["dry_run"] == {
        "default": True,
        "description": "false keeps the change",
        "type": "boolean",
    }
    assert write["timeout_s"] == {
        "default": 120,
        "description": "deadline, s",
        "maximum": 3600,
        "minimum": 1,
        "type": "integer",
    }
    assert write["pid"] == {"type": "integer"}
    read = tools["find_elements"].inputSchema["properties"]
    assert read["expected_document"] == {"description": "refused unless active", "type": "string"}
    # On every typed tool and every add-in operation, the shared arguments stay a few words.
    for name in typed.ARGS:
        props = tools[name].inputSchema["properties"]
        assert {"timeout_s", "pid"} <= set(props), name
        for key in ("expected_document", "dry_run", "timeout_s", "pid"):
            assert len(props.get(key, {}).get("description", "")) <= 24, (name, key)
    for name in operations.OPS:
        props = tools[name].inputSchema["properties"]
        assert {"timeout_s", "pid"} <= set(props), name
        for key in ("expected_document", "timeout_s", "pid"):
            assert len(props.get(key, {}).get("description", "")) <= 24, (name, key)
    # The long form is said once, to every session.
    for sentence in (
        "expected_document: title, file name or full path",
        "dry_run (true by default) rolls a change back and returns only its receipt",
        "dry_run false keeps a change at once",
        "A read given expected_document is refused unless that document is active",
        "timeout_s is a call's deadline in seconds",
        "pid sends one call to one instance",
        "switch_target pins one",
    ):
        assert sentence in INSTRUCTIONS, sentence
        assert INSTRUCTIONS.count(sentence) == 1, sentence
    assert len(INSTRUCTIONS) < 5000


async def test_a_typed_write_called_with_both_hidden_keys_is_served_as_before() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    run = {"outcome": "rolled_back", "reason": "dry_run", "dry_run": True, "history_id": "h7"}
    addin.answer(
        "tool",
        {"status": "ok", "result": {"tool": "create_sheet", "result": {"id": 9}, "run": run}},
    )
    out = _payload(
        await _server(addin).call_tool(
            "create_sheet",
            {
                "number": "A101",
                "name": "Plans",
                "expected_document": "PLAN_SANDBOX",
                "policy": "ask",
                "allow_reference": True,
            },
        )
    )
    assert out["ok"] is True and out["history_id"] == "h7"
    sent = addin.calls[1]["args"]
    assert (sent["policy"], sent["allow_reference"], sent["dry_run"]) == ("ask", True, True)
    assert sent["inputs"] == {"number": "A101", "name": "Plans", "placeholder": False}


async def test_run_modify_and_a_baked_command_take_both_hidden_keys_too() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer("run", {"status": "ok", "result": {"outcome": "rolled_back"}, "target": {}})
    addin.answer("tool", {"status": "ok", "result": {"outcome": "rolled_back"}})
    server = _server(addin)
    hidden = {"policy": "auto", "allow_reference": True, "expected_document": "PLAN_SANDBOX"}
    script = "t = Transaction(doc, 'x')\nt.Start()\nt.Commit()\nresult = 1\n"
    out = _payload(await server.call_tool("run_modify", {"script": script, **hidden}))
    assert out["ok"] is True, out
    run = next(c for c in addin.calls if c["op"] == "run")
    assert (run["args"]["policy"], run["args"]["allow_reference"]) == ("auto", True)
    out = _payload(await server.call_tool("run_baked_tool", {"name": "tidy", **hidden}))
    assert out["ok"] is True, out
    baked = next(c for c in addin.calls if c["op"] == "tool")
    assert (baked["args"]["policy"], baked["args"]["allow_reference"]) == ("auto", True)


# -- argument keys ------------------------------------------------------------------------------


async def test_a_misspelt_argument_key_is_refused_and_nothing_is_sent() -> None:
    """Supposition S3 of the pro-grade audit held until this check: `limt` was dropped by the
    argument model and find_elements ran with its default limit of 500, answering ok. The call
    is now refused before anything reaches the add-in."""
    addin = _find_elements_addin()
    out = _payload(
        await _server(addin).call_tool("find_elements", {"category": "Walls", "limt": 10})
    )
    assert out["ok"] is False
    error = out["error"]
    assert error["code"] == "BAD_REQUEST"
    assert "find_elements: unknown argument 'limt'" in error["message"]
    assert "did you mean 'limit'?" in error["message"]
    assert error["details"]["unknown"] == ["limt"]
    assert error["details"]["accepted"] == [
        "category",
        "view",
        "type",
        "rules",
        "limit",
        "offset",
        "link",
        "expected_document",
        "timeout_s",
        "pid",
    ]
    assert all(key in error["message"] for key in error["details"]["accepted"])
    assert addin.calls == []


async def test_every_kind_of_tool_refuses_an_unknown_key() -> None:
    addin = FakeAddin()
    server = _server(addin)
    for tool, arguments, unknown in (
        ("create_sheet", {"number": "A1", "name": "x", "expected_doc": "P"}, "expected_doc"),
        ("run_query", {"script": "result = 1", "timeout": 5}, "timeout"),  # written by hand
        ("save_document", {"expected_document": "Tower"}, "expected_document"),  # an operation
        ("describe_tool", {"name": "create_wall", "verbose": True}, "verbose"),  # served here
        ("list_targets", {"pid": 1}, "pid"),  # takes no argument at all
    ):
        out = _payload(await server.call_tool(tool, arguments))
        assert out["error"]["code"] == "BAD_REQUEST", (tool, out)
        assert out["error"]["details"]["unknown"] == [unknown], tool
        assert f"{tool}: unknown argument {unknown!r}" in out["error"]["message"], tool
    assert "it takes no argument" in out["error"]["message"]
    assert addin.calls == []
    # The document of save_document is `document`: the refusal says so.
    out = _payload(await server.call_tool("save_document", {"expected_document": "Tower"}))
    assert "did you mean 'document'?" in out["error"]["message"]


async def test_a_tool_switched_on_later_refuses_an_unknown_key_too() -> None:
    server = _server(FakeAddin(), on_demand=True)
    _know_toolsets.current().enable(["elements"])
    out = _payload(await server.call_tool("find_elements", {"category": "Walls", "limt": 10}))
    assert out["error"]["details"]["unknown"] == ["limt"]


async def test_the_hidden_keys_are_never_unknown_and_known_keys_pass() -> None:
    """allow_reference and policy are taken by every tool, as before: a write forwards them, a
    read that never declared them drops them."""
    addin = _find_elements_addin()
    arguments = {"category": "Walls", "limit": 10, "policy": "auto", "allow_reference": False}
    out = _payload(await _server(addin).call_tool("find_elements", arguments))
    assert out["ok"] is True
    assert addin.calls[1]["args"]["inputs"] == {"category": "Walls", "limit": 10, "offset": 0}
    assert "policy" not in addin.calls[1]["args"]


async def test_the_keys_accepted_are_the_keys_published_and_the_hidden_ones() -> None:
    server = _server(FakeAddin())
    published = {
        t.name: list(t.inputSchema.get("properties", {})) for t in await server.list_tools()
    }
    for tool in server._tool_manager.list_tools():
        accepted = publish.accepted_keys(tool)
        assert [k for k in accepted if k not in publish.HIDDEN] == published[tool.name], tool.name
        assert publish.unknown_keys(tool, dict.fromkeys(accepted)) is None, tool.name
        assert publish.unknown_keys(tool, None) is None, tool.name
