# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Counts quoted in prose follow the registry (rift_mcp.counts)."""

from __future__ import annotations

from pathlib import Path

import pytest

from rift_mcp import catalog, counts

DOC = {
    "tools": [{"status": "implemented"}, {"status": "implemented"}, {"status": "designed"}],
    "prompts": [{}, {}, {}],
    "resources": [{}],
}


def test_values_count_shipped_tools_only() -> None:
    assert counts.values(DOC) == {"tools": 2, "prompts": 3, "resources": 1}


def test_apply_rewrites_markers_and_the_tool_badge() -> None:
    text = (
        "![Tools](https://img.shields.io/badge/tools-999-informational)\n"
        "<!--count:tools-->999<!--/count--> tools and "
        "<!--count:prompts-->1<!--/count--> prompts; 999 elsewhere stays.\n"
    )
    out = counts.apply(text, counts.values(DOC))
    assert "badge/tools-2-informational" in out
    assert "<!--count:tools-->2<!--/count--> tools" in out
    assert "<!--count:prompts-->3<!--/count--> prompts" in out
    assert "999 elsewhere stays" in out


def test_apply_is_stable_when_counts_are_current() -> None:
    text = "<!--count:tools-->2<!--/count-->"
    assert counts.apply(text, counts.values(DOC)) == text


def test_an_unknown_count_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown count 'tolls'"):
        counts.apply("<!--count:tolls-->3<!--/count-->", counts.values(DOC))


def test_stale_then_write_then_current(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    readme = tmp_path / "README.md"
    readme.write_text("<!--count:tools-->1<!--/count--> tools\n", encoding="utf-8")
    (tmp_path / "docs" / "OVERVIEW.md").write_text("no count here\n", encoding="utf-8")

    assert counts.stale(tmp_path, DOC) == ["README.md"]
    assert counts.write(tmp_path, DOC) == ["README.md"]
    assert readme.read_text(encoding="utf-8") == "<!--count:tools-->2<!--/count--> tools\n"
    assert counts.stale(tmp_path, DOC) == []


def test_the_committed_documents_quote_the_registry() -> None:
    assert counts.stale(catalog.repo_root(), catalog.to_document()) == []


def test_the_readme_marks_its_tool_count() -> None:
    readme = (catalog.repo_root() / "README.md").read_text(encoding="utf-8")
    assert "<!--count:tools-->" in readme
    assert "img.shields.io/badge/tools-" in readme
