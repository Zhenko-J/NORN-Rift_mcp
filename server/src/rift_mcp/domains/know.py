# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``know`` (ADR-043): the assistant knows instead of guessing.

* ``describe_api``: the Revit API of the running Revit, read from the metadata of the API
  assemblies it loaded (C# operation ``api.describe``, ``DescribeApiOp``; logic in
  ``Rift.Scripting/Know``), with what Heimdall refuses to scripts and the text of the XML
  documentation installed beside them (``ApiDocs``, read on the machine, never shipped);
* a lint warning (W040) when a script names ``<Type>.<Member>`` the API does not have, from an
  index of the reference assembly shipped with the server (``_know_api_index.json.gz``);
* ``import_parameters``: parameter values from a CSV or XLSX file, through the typed write path
  (``find_elements_by_key`` matches the rows);
* toolsets switched on and off during a session, and ``describe_tool``;
* ``read_many``: several read-only tools in one call (``_know_read_many``).
"""

from __future__ import annotations

from typing import Any

from ..fragment import (
    REQUIRED,
    Fragment,
    Op,
    SelftestCheck,
    SelftestContext,
    Served,
    operation,
    read,
    served,
)
from ._know_lint import pattern as _api_member_pattern


async def _import_parameters(client: Any, **kwargs: Any) -> dict[str, Any]:
    from ._know_import import import_parameters

    return await import_parameters(client, **kwargs)


def _list_toolsets(query: str = "") -> dict[str, Any]:
    from ._know_toolsets import list_toolsets

    return list_toolsets(query)


async def _enable_toolsets(toolsets: list[str]) -> dict[str, Any]:
    from ._know_toolsets import enable_toolsets

    return await enable_toolsets(toolsets)


async def _disable_toolsets(toolsets: list[str]) -> dict[str, Any]:
    from ._know_toolsets import disable_toolsets

    return await disable_toolsets(toolsets)


def _describe_tool(name: str) -> dict[str, Any]:
    from ._know_toolsets import describe_tool

    return describe_tool(name)


async def _read_many(calls: list[dict[str, Any]]) -> dict[str, Any]:
    from ._know_read_many import read_many

    return await read_many(calls)


async def _check_describe_api(ctx: SelftestContext) -> str:
    """describe_api answers from the loaded API: Wall has static Create overloads, and the enum
    DimensionStyleType has no member Aligned."""
    from ..tools import operations

    wall = await operations.call_op(ctx.client, "describe_api", {"name": "Wall.Create"})
    members = wall["result"]["members"]
    assert members and all(m["name"] == "Create" and m.get("static") for m in members), wall
    dim = await operations.call_op(ctx.client, "describe_api", {"name": "DimensionStyleType"})
    names = {m["name"] for m in dim["result"]["members"]}
    assert "Linear" in names and "Aligned" not in names, sorted(names)
    return f"Wall.Create: {len(members)} overload(s); API {dim['result'].get('api_version')}"


async def _check_keys(ctx: SelftestContext) -> str:
    """find_elements_by_key resolves an id that does not exist to nothing (and reads only)."""
    from ..tools import typed

    out = await typed.call_typed(
        ctx.client, "find_elements_by_key", False, {"keys": ["-12345"], "by": "id"}
    )
    result = out["result"]
    assert result["missing"] == 1 and result["matches"][0]["ids"] == [], result
    return "an unknown id matches nothing"


_ARGS_NAME = (
    "name",
    str,
    REQUIRED,
    "a type (full or short name, any case: 'Wall', 'Autodesk.Revit.DB.Wall'), 'Type.Member' "
    "(every overload of that member), a namespace ('Autodesk.Revit.DB.Architecture'), or part "
    "of a type name ('TypeId')",
)

FRAGMENT = Fragment(
    domain="know",
    title="know rather than guess: the loaded Revit API, tool schemas, values from spreadsheets",
    tools=(
        operation(
            "describe_api",
            "code",
            "The Revit API of the running Revit, read from the metadata of the API assemblies it "
            "loaded (always this Revit year): a type's kind, base, constructors, every overload "
            "with parameters and return type, properties with get/set, fields, events, enum "
            "values with their integers, and whether Heimdall refuses a member to scripts or the "
            "guard blocks it in a run; with the text of the XML documentation Revit installs "
            "beside them (summary; with docs full: parameters, returns, exceptions, remarks, "
            "since); a namespace or a search lists types; a miss suggests close names. Only the "
            "Revit API assemblies; nothing is invoked. Call it before naming an API member you "
            "are not sure of in run_query or run_modify.",
            "api.describe",
            risk="auto",
            read_only=True,
        ),
        read(
            "find_elements_by_key",
            "elements",
            "Element ids for a list of keys as a spreadsheet names its rows: element ids, "
            "UniqueIds, or the value of a parameter (Mark, Sheet Number, ...), optionally within "
            "a category; several elements for one key are all returned.",
        ),
        served(
            "import_parameters",
            "parameters",
            "Parameter values from a CSV or XLSX file the user named: rows matched to elements by "
            "a key column (id, UniqueId, or a parameter such as Mark), columns to parameters "
            "('Type: <name>' sets the type's, as export_elements_csv writes them); every cell is "
            "checked first, then the changed values are written in ONE set_element_parameters "
            "call: dry run by default with its change receipt, one undo entry when kept, "
            "Heimdall's rules. Reports per row: to apply/applied, unchanged, not found, ambiguous "
            "key, missing or read-only parameter, wrong unit or type.",
            risk="never_auto",
            destructive=True,
        ),
        served(
            "list_toolsets",
            "session",
            "The toolsets of this server, with their tool count, one line each, and whether they "
            "are listed now (serve --toolsets-on-demand starts with the core only). With query: "
            "the tools whose name or description holds every word, each with its toolset and "
            "whether it is listed now, and under not_offered what RIFT does not do, with the "
            "reason and the way round.",
            risk="auto",
            read_only=True,
        ),
        served(
            "enable_toolsets",
            "session",
            "List the tools of these toolsets again (the client is told the tool list changed).",
        ),
        served(
            "disable_toolsets",
            "session",
            "Stop listing the tools of these toolsets, to spare the context; the core toolsets "
            "(session, safety, documents, code...) cannot be switched off.",
        ),
        served(
            "describe_tool",
            "session",
            "One tool's full contract: risk, toolset, annotations, input schema, whether it is "
            "listed now, and an example call.",
            risk="auto",
            read_only=True,
        ),
        served(
            "read_many",
            "session",
            "Run up to ten read-only tools in one call, in order: calls [{tool, arguments}], one "
            "result per call (the tool's own answer, or its error; a call that fails does not "
            "stop the others). Only tools annotated read-only and listed now; each runs under "
            "the same guards as a direct call. A tool that writes is refused: call it on its "
            "own, or several in batch.",
            risk="auto",
            read_only=True,
        ),
    ),
    args={
        "find_elements_by_key": [
            ("keys", list[str], REQUIRED, "the keys, as written in the file (at most 5000)"),
            ("by", str, "id", "id, unique_id or parameter"),
            ("parameter", str | None, None, "by parameter: its name (Mark, Sheet Number...)"),
            ("category", str | None, None, "only elements of this category"),
            ("include_types", bool, False, "by parameter: search element types too"),
        ],
    },
    ops={
        "describe_api": Op(
            "api.describe",
            [
                _ARGS_NAME,
                (
                    "member_like",
                    str | None,
                    None,
                    "only members whose name contains this text (any case; * and ? wildcards)",
                ),
                (
                    "member_kind",
                    str | None,
                    None,
                    "only constructor, method, property, field, event or value",
                ),
                ("inherited", bool, True, "include members inherited from API base types"),
                ("limit", int, 100, "members (or types) per page, 1-500"),
                ("offset", int, 0, "first member (or type) of the page"),
                (
                    "docs",
                    str | None,
                    None,
                    "API documentation shown: none, summary (default) or full (parameters, "
                    "returns, exceptions, remarks, since; default for 'Type.Member')",
                ),
            ],
            timeout_s=60,
        ),
    },
    served={
        "import_parameters": Served(
            _import_parameters,
            [
                ("path", str, REQUIRED, "absolute path of the .csv, .tsv, .txt or .xlsx file"),
                ("expected_document", str, REQUIRED, "path or title of the document to change"),
                ("key_column", str, "id", "the column that names each row's element"),
                (
                    "match_by",
                    str,
                    "id",
                    "id (element ids), unique_id, or parameter (the key is a parameter value)",
                ),
                (
                    "key_parameter",
                    str | None,
                    None,
                    "match_by parameter: the parameter compared (default: the key column's name)",
                ),
                ("category", str | None, None, "only elements of this category"),
                (
                    "columns",
                    list[str] | None,
                    None,
                    "columns to apply (default: all but the key and id, name, category, type_id)",
                ),
                ("sheet", str | None, None, "XLSX: the sheet to read (default: the first)"),
                (
                    "lengths_in_mm",
                    bool,
                    False,
                    "plain numbers of length parameters are mm (default: Revit parses them in "
                    "the project's units, as the export writes them)",
                ),
                ("max_rows", int, 1000, "refuse a file with more data rows (at most 10000)"),
                ("dry_run", bool, True, "true: report and receipt only; false: keep the change"),
                ("timeout_s", int, 300, "deadline of each call to Revit, s"),
            ],
        ),
        "list_toolsets": Served(
            _list_toolsets,
            [
                (
                    "query",
                    str,
                    "",
                    "words to find a tool by (English, any case): every word must be in its name, "
                    "toolset or description; empty lists the toolsets",
                )
            ],
            revit=False,
        ),
        "enable_toolsets": Served(
            _enable_toolsets,
            [("toolsets", list[str], REQUIRED, "toolset names, as list_toolsets shows them")],
            revit=False,
        ),
        "disable_toolsets": Served(
            _disable_toolsets,
            [("toolsets", list[str], REQUIRED, "toolset names, as list_toolsets shows them")],
            revit=False,
        ),
        "describe_tool": Served(
            _describe_tool,
            [("name", str, REQUIRED, "the tool's name")],
            revit=False,
        ),
        # revit=False: read_many holds no client itself; each call takes the guarded path of the
        # tool it names, exactly as a direct call does.
        "read_many": Served(
            _read_many,
            [
                (
                    "calls",
                    list[dict[str, Any]],
                    REQUIRED,
                    "[{tool, arguments}]: read-only tools with their own arguments, run in "
                    "order (at most 10)",
                )
            ],
            revit=False,
        ),
    },
    lint_rules=(
        (
            "W040",
            "warning",
            _api_member_pattern(),
            "this names a member that the Revit API type does not have (index of the Revit 2026 "
            "API): check the name with describe_api 'Type.Member'",
        ),
    ),
    # rift-mcp selftest --tools (integration): an id that does not exist matches nothing.
    selftest_args={"find_elements_by_key": {"keys": ["-12345"], "by": "id"}},
    selftest=(
        SelftestCheck("describe_api_wall_and_enum", _check_describe_api),
        SelftestCheck("find_elements_by_key_unknown_id", _check_keys),
    ),
    to_check_in_revit=(
        "describe_api name 'Wall' in Revit 2026: kind class, base HostObject, every Wall.Create "
        "overload static with its parameters; the answer comes in under 2 s on the first call "
        "and under 0.3 s afterwards (metadata cached).",
        "describe_api name 'DimensionStyleType.Aligned': total 0 and suggestions; "
        "'DimensionStyleType' lists Linear, Angular... with their integers.",
        "describe_api name 'UIApplication.PostCommand': heimdall says refused; "
        "'Document.Save': blocked_in_run says save.",
        "import_parameters on a CSV written by export_elements_csv (Walls, Comments changed on "
        "three rows, one id deleted from the model): dry run reports 3 to_apply, 1 not_found, "
        "the rest unchanged; kept with dry_run false: one undo entry 'Agent: "
        "set_element_parameters', Comments as in the file.",
        "import_parameters on an XLSX saved by Excel with match_by parameter, key_column Mark: "
        "a duplicated Mark is reported ambiguous_key; a read-only column (Area) read_only.",
        "serve --toolsets-on-demand in Claude Code: the first tool list holds the core only; "
        "enable_toolsets ['model'] makes create_wall callable without restarting the client "
        "(tools/list_changed honoured).",
    ),
)
