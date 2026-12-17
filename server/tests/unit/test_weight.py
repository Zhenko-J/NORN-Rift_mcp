# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The weight of the tool list is measured and held under ceilings (pro-grade phase 1).

A client pays for every byte of ``tools/list`` before the first question. ``rift-mcp tools
--weight`` measures it; the ceilings below sit just above the measured values, so that a new
tool or a longer description shows up here instead of growing the list unnoticed. Raising a
ceiling is allowed: it is a decision, made in the change that needs it.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from rift_mcp import catalog
from rift_mcp.cli import main
from rift_mcp.server import ALWAYS_SERVED, ClientPool, build_server

#: Bytes, as ``tools/list`` sends them. Measured on 2026-12-17: 404,255 in total, 43,232 for the
#: core, 3,233 for the heaviest tool (``create_stairs``); 608,025, 55,196 and 4,659 before the
#: schemas lost their titles, their null branches, two arguments that do nothing and the long
#: descriptions of the arguments every tool shares.
CEILING_TOTAL = 406_000
CEILING_CORE = 43_500
CEILING_TOOL = 3_300

HOW = "shorten the schema or the description, or raise the ceiling in this file knowingly"


@pytest.fixture(scope="module")
def doc() -> dict[str, Any]:
    return catalog.weight()


def _never(_pid: int | None) -> Any:
    raise RuntimeError("the weight never talks to Revit")


def _wire(tool: Any) -> bytes:
    dumped = tool.model_dump(by_alias=True, mode="json", exclude_none=True)
    return json.dumps(dumped, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def test_the_whole_catalogue_stays_under_its_ceiling(doc: dict[str, Any]) -> None:
    assert doc["bytes"] <= CEILING_TOTAL, f"{doc['bytes']:,} bytes > {CEILING_TOTAL:,}: {HOW}"


def test_the_core_stays_under_its_ceiling(doc: dict[str, Any]) -> None:
    core = doc["core"]["bytes"]
    assert core <= CEILING_CORE, f"core: {core:,} bytes > {CEILING_CORE:,}: {HOW}"


def test_no_tool_goes_over_the_ceiling_of_one_tool(doc: dict[str, Any]) -> None:
    top = doc["per_tool"]["heaviest"][0]
    assert top["bytes"] == doc["per_tool"]["max"]
    assert top["bytes"] <= CEILING_TOOL, f"{top['name']}: {top['bytes']:,} bytes: {HOW}"


async def test_the_weight_is_what_tools_list_sends(doc: dict[str, Any]) -> None:
    tools = await build_server(ClientPool(_never)).list_tools()
    assert doc["tools"] == len(tools)
    assert doc["bytes"] == sum(len(_wire(t)) for t in tools)
    assert sum(t["bytes"] for t in doc["toolsets"]) == doc["bytes"]
    assert sum(t["tools"] for t in doc["toolsets"]) == doc["tools"]
    # The envelope and the commas aside, the sum is the answer itself.
    whole = json.dumps(
        [t.model_dump(by_alias=True, mode="json", exclude_none=True) for t in tools],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    assert len(whole) == doc["bytes"] + len(tools) + 1


async def test_the_core_is_what_on_demand_lists_at_start_up(doc: dict[str, Any]) -> None:
    listed = await build_server(ClientPool(_never), on_demand=True).list_tools()
    assert doc["core"]["tools"] == len(listed)
    assert doc["core"]["bytes"] == sum(len(_wire(t)) for t in listed)
    assert doc["core"]["toolsets"] == sorted(ALWAYS_SERVED)
    assert {t["toolset"] for t in doc["toolsets"] if t["core"]} == set(ALWAYS_SERVED)


def test_tools_weight_prints_json_and_markdown(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools", "--weight", "--format", "json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["bytes"] > printed["core"]["bytes"] > printed["per_tool"]["max"] > 0
    assert printed["per_tool"]["median"] <= printed["per_tool"]["p90"] <= printed["per_tool"]["max"]
    assert [t["bytes"] for t in printed["toolsets"]] == sorted(
        (t["bytes"] for t in printed["toolsets"]), reverse=True
    )
    assert {"inputSchema", "description", "name", "annotations"} <= set(printed["fields"])

    assert main(["tools", "--weight"]) == 0
    text = capsys.readouterr().out
    assert f"{printed['tools']} tools, {printed['bytes']:,} bytes" in text
    assert "| Toolset | Tools | Bytes | Core |" in text
    assert f"{printed['core']['bytes']:,} bytes" in text


def test_tools_weight_only_prints(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools", "--weight", "--check"]) == 2
    assert main(["tools", "--weight", "--write"]) == 2
    assert main(["tools", "--weight", "--format", "claude"]) == 2
    assert "--weight" in capsys.readouterr().err
