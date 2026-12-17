# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Counts written in prose are kept equal to the registry.

A count typed by hand goes stale the day a tool is added. In the documents listed in
``FILES`` a count sits between two HTML comments that Markdown does not render::

    <!--count:tools-->344<!--/count--> tools

and the tool badge of the README carries the same number in its URL. ``rift-mcp tools
--check`` fails when one of them differs from the registry; ``rift-mcp tools --format md
--write`` rewrites them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

#: Documents whose counts are checked, relative to the repository root.
FILES: tuple[str, ...] = ("README.md", "docs/OVERVIEW.md", "docs/TOOLS.md", "docs/COMPARISON.md")

_MARKER = re.compile(r"<!--count:([a-z_]+)-->(\d+)<!--/count-->")
_BADGE = re.compile(r"(img\.shields\.io/badge/tools-)(\d+)(-)")


def values(doc: dict[str, Any]) -> dict[str, int]:
    """The counts a document may quote, from the canonical catalogue document."""
    return {
        "tools": sum(1 for t in doc["tools"] if t["status"] == "implemented"),
        "prompts": len(doc["prompts"]),
        "resources": len(doc["resources"]),
    }


def apply(text: str, counts: dict[str, int]) -> str:
    """``text`` with every marked count and the tool badge set to ``counts``.

    A marker naming a count that does not exist is a mistake in the document, not a
    number to guess: it raises ``ValueError``.
    """

    def marker(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in counts:
            known = ", ".join(sorted(counts))
            raise ValueError(f"unknown count '{key}' (known: {known})")
        return f"<!--count:{key}-->{counts[key]}<!--/count-->"

    text = _MARKER.sub(marker, text)
    return _BADGE.sub(lambda m: f"{m.group(1)}{counts['tools']}{m.group(3)}", text)


def stale(root: Path, doc: dict[str, Any]) -> list[str]:
    """The documents of ``FILES`` whose marked counts differ from the registry."""
    counts = values(doc)
    out: list[str] = []
    for rel in FILES:
        path = root / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        if apply(text, counts) != text:
            out.append(rel)
    return out


def write(root: Path, doc: dict[str, Any]) -> list[str]:
    """Rewrites the marked counts; returns the documents that changed."""
    counts = values(doc)
    changed: list[str] = []
    for rel in FILES:
        path = root / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        new = apply(text, counts)
        if new != text:
            path.write_text(new, encoding="utf-8", newline="\n")
            changed.append(rel)
    return changed
