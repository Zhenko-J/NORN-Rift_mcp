# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 integration (ADR-043): what no single domain can check alone once the fragments are merged.

Fragments are written in parallel branches; each checks its own lint codes and tool names against
RIFT as it was when the branch was cut. These tests hold across every fragment merged.
"""

from __future__ import annotations

import collections

import pytest
from test_tools import FakeAddin, _client

from rift_mcp import lint, mode
from rift_mcp.errors import RiftError
from rift_mcp.fragment import load_fragments
from rift_mcp.registry import PROMPTS, TOOLS
from rift_mcp.tools import operations


def _duplicates(names: list[str]) -> list[str]:
    return sorted(n for n, count in collections.Counter(names).items() if count > 1)


def test_no_lint_code_is_declared_twice_across_fragments() -> None:
    codes = [rule[0] for f in load_fragments() for rule in f.lint_rules]
    assert _duplicates(codes) == []


def test_no_lint_code_is_used_twice_in_rift() -> None:
    assert _duplicates([rule[0] for rule in lint.RULES]) == []


def test_guard_rules_name_lint_codes_that_exist() -> None:
    assert lint.GUARD_RULES <= {rule[0] for rule in lint.RULES}


def test_no_tool_name_is_declared_twice_across_fragments() -> None:
    names = [t.name for f in load_fragments() for t in f.tools]
    assert _duplicates(names) == []


def test_no_tool_or_prompt_name_is_used_twice_in_rift() -> None:
    assert _duplicates([t.name for t in TOOLS]) == []
    assert _duplicates([p.name for p in PROMPTS]) == []


def test_no_typed_argument_table_or_operation_is_declared_twice() -> None:
    fragments = load_fragments()
    assert _duplicates([n for f in fragments for n in f.args]) == []
    assert _duplicates([n for f in fragments for n in f.ops]) == []
    assert _duplicates([n for f in fragments for n in f.served]) == []
    assert _duplicates([op.op for f in fragments for op in f.ops.values()]) == []


async def test_heimdall_names_the_button_of_the_dialog_it_asks_about() -> None:
    addin = FakeAddin()
    client = _client(addin)
    state = mode.ModeState()
    state.choose(mode.HEIMDALL, "chat")
    client.modes = state
    with pytest.raises(RiftError) as exc:
        await operations.call_op(
            client,
            "answer_dialog",
            {"button": "Delete Element(s)", "dialog_key": "k", "expected_document": "Tower"},
        )
    assert exc.value.code == "CONFIRM_IN_CHAT"
    assert "press 'Delete Element(s)' in the Revit dialog" in exc.value.message
    assert addin.calls == []


def test_the_server_instructions_stay_under_their_budget_and_name_the_m8_tools() -> None:
    from rift_mcp.server import INSTRUCTIONS

    # 02-architecture.md: one text for the client, under 5000 characters; phase 2 adds to it.
    assert len(INSTRUCTIONS) < 5000
    for name in (
        "list_jobs",
        "cancel_job",
        "describe_api",
        "import_parameters",
        "list_toolsets",
        "describe_tool",
        "capture_view",
        "get_dialog",
        "answer_dialog",
        "create_assembly_views",
    ):
        assert name in INSTRUCTIONS, name
    assert "stairs have no typed tool" not in INSTRUCTIONS
