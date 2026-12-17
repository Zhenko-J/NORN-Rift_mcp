# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The records the registry is made of: ``ToolSpec``, ``PromptSpec``, ``ResourceSpec``.

They live in their own module, which imports nothing of RIFT, so that the M8 fragments
(``rift_mcp.domains.<domain>``, ADR-043) can build them without importing the registry, which itself
loads the fragments. ``registry`` re-exports every name defined here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Risk = Literal["auto", "ask", "never_auto"]
Status = Literal["implemented", "designed"]
Wave = Literal["M1", "M2", "M3", "M4", "M6", "M7", "M8"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    wave: Wave
    toolset: str
    risk: Risk
    description: str
    remote_op: str
    read_only: bool = False
    destructive: bool = False
    idempotent: bool = False
    origin: tuple[str, ...] = ("rift",)
    status: Status = "designed"
    #: ADR-038: the hosts whose add-in serves this tool. ``acad_*`` tools are AutoCAD's only.
    hosts: tuple[str, ...] = ("revit",)
    #: The generated client permission list allows this ``ask`` tool: its side effect touches only
    #: what RIFT made itself, nothing the user opened or drew. The risk stays ``ask`` (ADR-012
    #: keeps ``auto`` for fixed reads); ``registry.validate`` refuses the flag on any other risk.
    client_allow: bool = False


@dataclass(frozen=True)
class PromptSpec:
    """An MCP prompt: a guided procedure the client offers to the user (ADR-026 §2, ADR-030)."""

    name: str
    wave: Wave
    description: str
    origin: tuple[str, ...] = ("rift",)
    status: Status = "designed"


@dataclass(frozen=True)
class ResourceSpec:
    """An MCP resource: read-only context the client can attach (ADR-030)."""

    name: str
    uri: str
    wave: Wave
    description: str
    origin: tuple[str, ...] = ("rift",)
    status: Status = "designed"
