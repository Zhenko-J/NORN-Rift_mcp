# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The lint rule of the ``know`` domain (ADR-043): ``<KnownType>.<Member>`` that the Revit API does
not have, such as ``DimensionStyleType.Aligned``.

The names come from ``_know_api_index.json.gz`` (UTF-8 JSON in gzip), generated from the Revit API
reference assembly by the add-in's tests (``ApiIndexTests``; ``RIFT_WRITE_API_INDEX=1`` rewrites it)
and shipped with the server: enumerations, and classes or structures with static members whose
base is not an API type (their member list is complete without the hierarchy). The rule is one
regular expression, built as a trie so that it stays fast (a few ms for a long script): a type
name not preceded by a dot or a word character, a dot, then a member name that is not one of that
type's. Standard library only: this module is imported by the fragment at its top.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

INDEX = Path(__file__).with_name("_know_api_index.json.gz")

#: Members every .NET type or enumeration answers, whatever the index says.
COMMON = frozenset(
    {
        "Equals",
        "GetHashCode",
        "GetType",
        "ToString",
        "ReferenceEquals",
        "CompareTo",
        "GetTypeCode",
        "HasFlag",
        "Format",
        "GetName",
        "GetNames",
        "GetValues",
        "IsDefined",
        "Parse",
        "TryParse",
        "GetUnderlyingType",
        "ToObject",
        "Overloads",
        "MemberwiseClone",
    }
)


@cache
def _data() -> dict[str, Any]:
    try:
        return json.loads(gzip.decompress(INDEX.read_bytes()).decode("utf-8"))
    except (OSError, ValueError, EOFError):
        return {}


@cache
def index() -> dict[str, frozenset[str]]:
    """Short type name -> its member names (empty when the index file is missing)."""
    types = _data().get("types") or {}
    return {name: frozenset(str(members).split()) for name, members in types.items()}


def source() -> str:
    """The assemblies the index was generated from (``RevitAPI 26.3.0.0, ...``)."""
    return str(_data().get("source") or "")


def _trie(words: list[str]) -> dict[str, dict]:
    root: dict[str, dict] = {}
    for w in words:
        node = root
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}
    return root


def _regex(node: dict[str, dict]) -> str:
    end = "" in node
    alts = [re.escape(ch) + _regex(child) for ch, child in sorted(node.items()) if ch]
    if not alts:
        return ""
    body = alts[0] if len(alts) == 1 else "(?:" + "|".join(alts) + ")"
    return "(?:" + body + ")?" if end else body


def pattern(types: dict[str, frozenset[str]] | None = None) -> re.Pattern[str]:
    """``Type.Member`` where Member is not one of Type's (nor a dunder or a common .NET member)."""
    types = index() if types is None else types
    if not types:
        return re.compile(r"(?!)")  # no index: the rule never fires
    parts = []
    for name in sorted(types):
        allowed = sorted(types[name] | COMMON)
        parts.append(re.escape(name) + r"\.(?!" + _regex(_trie(allowed)) + r"\b)")
    return re.compile(r"(?<![\w.])(?:" + "|".join(parts) + r")(?!_)[A-Za-z]\w*")
