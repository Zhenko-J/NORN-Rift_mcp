# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragments (ADR-043): one module per domain declares everything that domain adds.

A fragment is a module ``rift_mcp/domains/<domain>.py`` that defines ``FRAGMENT = Fragment(...)``:
its tools (``ToolSpec``, built with :func:`read`, :func:`write`, :func:`operation` or
:func:`served`), the arguments of its typed tools, its add-in operations, the tools the server
serves itself, its prompts, the writes that delete, its exclusions, its lint rules, its selftest
checks and its "to check in Revit" notes. The registry, ``tools/typed.py``,
``tools/operations.py``, ``mode.py``, ``lint.py``, ``server.py`` and ``selftest.py`` find the
fragments with :func:`load_fragments` (sorted by module name, so deterministic), so that adding an
M8 tool never edits a shared file.

Import rule: a fragment module imports only this module (and the standard library) at its top.
Anything else of RIFT (``tools.typed``, ``errors``…) is imported inside the function that needs
it, because those modules load the fragments while they are being imported.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from functools import cache
from typing import Any, Literal

from .spec import PromptSpec, Risk, Status, ToolSpec
from .tools.typed_args import PAGE, REQUIRED, Connector, Ids, Point, Points, Ref, Refs

__all__ = [
    "PAGE",
    "REQUIRED",
    "ArgSpec",
    "Connector",
    "Fragment",
    "FragmentError",
    "Ids",
    "LintRule",
    "Op",
    "Point",
    "Points",
    "PromptText",
    "Ref",
    "Refs",
    "SelftestCheck",
    "SelftestContext",
    "Served",
    "SkipCheck",
    "fragment_problems",
    "load_fragments",
    "operation",
    "prompt",
    "read",
    "served",
    "write",
]

#: The wave every fragment tool belongs to.
WAVE = "M8"
#: The package whose modules are the fragments.
PACKAGE = "rift_mcp.domains"

#: ``(argument, type, default or REQUIRED, description)``, as in ``typed.ARGS``.
ArgSpec = tuple[str, Any, Any, str]
#: ``(code, severity, pattern, message)``, as in ``lint.RULES``.
LintRule = tuple[str, str, "re.Pattern[str]", str]

#: Arguments the server adds itself to a typed tool: a fragment never declares them.
RESERVED_ARGS = frozenset(
    {"expected_document", "dry_run", "policy", "allow_reference", "timeout_s", "pid"}
)
_DOMAIN = re.compile(r"^[a-z][a-z0-9_]*$")
_TOOL = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_OP = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_.]*$")
_LINT = re.compile(r"^[EW]\d{3}$")


class FragmentError(ValueError):
    """A fragment module cannot be loaded (no ``FRAGMENT``, or a domain that is not its name)."""


class SkipCheck(Exception):  # noqa: N818 - a selftest outcome, not an error
    """Raised by a selftest check that does not apply here (the message says why)."""


# -- records ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Op:
    """An add-in operation outside the script guards, served by a C# ``IToolHandler``.

    ``op`` is the add-in name (``prefix.verb``, the prefix routes to the handler); ``document``
    says whether the tool takes ``expected_document`` (``required`` for a change); ``changes``
    says whether it changes a document without a dry run: ``kept`` (kept at once, needs a working
    mode) or ``agreement`` (Heimdall asks the user first, like closing or unloading a link).
    """

    op: str
    args: list[ArgSpec] = field(default_factory=list)
    timeout_s: int = 120
    document: Literal["none", "optional", "required"] = "none"
    changes: Literal["none", "kept", "agreement"] = "none"


@dataclass(frozen=True)
class Served:
    """A tool the server serves itself (no add-in operation of its own).

    ``handler(client, **inputs)`` when ``revit`` is true (it gets a connected client and may call
    typed tools through ``tools.typed.call_typed``), ``handler(**inputs)`` otherwise; sync or
    async; it returns the tool's answer as a dict. ``RiftError`` becomes an error answer,
    ``OSError`` a ``WRITE_FAILED``. ``args`` are its arguments (``pid`` is added when ``revit``).
    ``content``: the handler may return MCP content instead of a dict (an
    ``mcp.server.fastmcp.Image``, or a list of content items), e.g. a view rendered as an image.
    """

    handler: Callable[..., Any]
    args: list[ArgSpec] = field(default_factory=list)
    revit: bool = True
    content: bool = False


@dataclass(frozen=True)
class PromptText:
    """An MCP prompt of a fragment: its spec and its template, formatted with one argument."""

    spec: PromptSpec
    template: str
    argument: str = "scope"


@dataclass
class SelftestContext:
    """What a fragment's selftest check gets: a connected client and the active document."""

    client: Any
    title: str
    stamp: str
    sandbox: bool
    write: bool
    keep: bool


@dataclass(frozen=True)
class SelftestCheck:
    """One acceptance check of ``rift-mcp selftest``, named ``<domain>.<name>`` in the report.

    ``run(ctx)`` returns a one-line detail; it fails by raising (``AssertionError``,
    ``RiftError``…) and is skipped by raising :class:`SkipCheck`. A check that ``writes`` runs
    only with ``--write`` on a SANDBOX copy, as dry runs (the selftest's own rule).
    """

    name: str
    run: Callable[[SelftestContext], Awaitable[str]]
    writes: bool = False


@dataclass(frozen=True)
class Fragment:
    """Everything one M8 domain adds. Only ``domain`` and ``title`` are required."""

    domain: str
    title: str
    tools: tuple[ToolSpec, ...] = ()
    #: Arguments of the typed tools (``remote_op == "tool:<name>"``, one script each).
    args: Mapping[str, list[ArgSpec]] = field(default_factory=dict)
    #: Add-in operations, by tool name.
    ops: Mapping[str, Op] = field(default_factory=dict)
    #: Tools the server serves itself, by tool name.
    served: Mapping[str, Served] = field(default_factory=dict)
    prompts: tuple[PromptText, ...] = ()
    #: Typed writes whose script starts ``# rift-tool: write deletes`` (Heimdall asks first).
    deletes: frozenset[str] = frozenset()
    #: Counterparts of other servers deliberately not taken over, with the reason.
    excluded: Mapping[str, str] = field(default_factory=dict)
    #: Entries of the registry's ``EXCLUDED`` this fragment takes over (they leave the list).
    lifts: frozenset[str] = frozenset()
    #: Counterparts merged into tools that already exist (an argument more), by tool name.
    merged_origins: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: Files Revit reads for a typed write: tool -> (argument, allowed extensions).
    read_paths: Mapping[str, tuple[str, tuple[str, ...]]] = field(default_factory=dict)
    lint_rules: tuple[LintRule, ...] = ()
    #: Lint codes of this fragment that Loki lifts (rules about the import guard or the policy).
    guard_rules: frozenset[str] = frozenset()
    selftest: tuple[SelftestCheck, ...] = ()
    #: Minimal valid arguments of this fragment's typed tools for ``rift-mcp selftest --tools``
    #: (M8, reliability): see :data:`rift_mcp.selftest_tools.SELFTEST_ARGS` for the format
    #: (``$level``-style references to the model, ``{stamp}``, ``_expect``, ``_skip``).
    selftest_args: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    #: Points to check by hand in Revit, gathered into the plan's acceptance file.
    to_check_in_revit: tuple[str, ...] = ()

    @property
    def typed(self) -> tuple[ToolSpec, ...]:
        """The typed tools: one IronPython script each, ``Tools/<Toolset>/<name>.py``."""
        return tuple(t for t in self.tools if t.remote_op == f"tool:{t.name}")

    @property
    def overwriting(self) -> frozenset[str]:
        """Typed writes that overwrite existing state (``write(..., overwrites=True)``)."""
        return frozenset(
            t.name
            for t in self.typed
            if t.risk == "never_auto" and t.destructive and t.name not in self.deletes
        )

    @property
    def agreement_ops(self) -> frozenset[str]:
        return frozenset(o.op for o in self.ops.values() if o.changes == "agreement")

    @property
    def change_ops(self) -> frozenset[str]:
        return frozenset(o.op for o in self.ops.values() if o.changes != "none")


# -- builders ---------------------------------------------------------------------------------


def read(
    name: str,
    toolset: str,
    description: str,
    *origin: str,
    hosts: tuple[str, ...] = ("revit",),
    status: Status = "implemented",
) -> ToolSpec:
    """A typed read: ``auto``, read-only, idempotent, script ``Tools/<Toolset>/<name>.py``."""
    return ToolSpec(
        name,
        WAVE,
        toolset,
        "auto",
        description,
        f"tool:{name}",
        read_only=True,
        idempotent=True,
        origin=origin or ("rift",),
        status=status,
        hosts=hosts,
    )


def write(
    name: str,
    toolset: str,
    description: str,
    *origin: str,
    overwrites: bool = False,
    deletes: bool = False,
    hosts: tuple[str, ...] = ("revit",),
    status: Status = "implemented",
) -> ToolSpec:
    """A typed write: ``never_auto``, dry run by default, one undo entry when kept.

    ``overwrites``: it changes existing state (a value, an assignment, a position), annotated
    ``destructiveHint``. ``deletes``: it deletes (list it in ``Fragment.deletes`` too, and start
    its script with ``# rift-tool: write deletes``)."""
    return ToolSpec(
        name,
        WAVE,
        toolset,
        "never_auto",
        description,
        f"tool:{name}",
        destructive=overwrites or deletes,
        origin=origin or ("rift",),
        status=status,
        hosts=hosts,
    )


def operation(
    name: str,
    toolset: str,
    description: str,
    op: str,
    *origin: str,
    risk: Risk = "ask",
    read_only: bool = False,
    destructive: bool = False,
    hosts: tuple[str, ...] = ("revit",),
    status: Status = "implemented",
    client_allow: bool = False,
) -> ToolSpec:
    """An add-in operation (``op: tool {name: <op>}``) outside the script guards; declare its
    arguments in ``Fragment.ops[name]``. ``risk="auto"`` only for a fixed read (``read_only``).
    ``client_allow``: an ``ask`` operation the generated client permission list allows, because
    it touches only what RIFT made itself."""
    return ToolSpec(
        name,
        WAVE,
        toolset,
        risk,
        description,
        f"tool:{op}",
        read_only=read_only,
        destructive=destructive,
        idempotent=read_only,
        origin=origin or ("rift",),
        status=status,
        hosts=hosts,
        client_allow=client_allow,
    )


def served(
    name: str,
    toolset: str,
    description: str,
    *origin: str,
    risk: Risk = "ask",
    read_only: bool = False,
    destructive: bool = False,
    hosts: tuple[str, ...] = ("revit",),
    status: Status = "implemented",
) -> ToolSpec:
    """A tool the server serves itself (``server.<name>``); declare its handler in
    ``Fragment.served[name]``."""
    return ToolSpec(
        name,
        WAVE,
        toolset,
        risk,
        description,
        f"server.{name}",
        read_only=read_only,
        destructive=destructive,
        idempotent=read_only,
        origin=origin or ("rift",),
        status=status,
        hosts=hosts,
    )


def prompt(
    name: str, description: str, template: str, *origin: str, argument: str = "scope"
) -> PromptText:
    """A guided procedure; ``template`` is formatted with ``{<argument>}`` (default ``{scope}``):
    write any other brace doubled."""
    return PromptText(
        PromptSpec(name, WAVE, description, origin or ("rift",), status="implemented"),
        template,
        argument,
    )


# -- loading and rules ------------------------------------------------------------------------


@cache
def load_fragments(package: str = PACKAGE) -> tuple[Fragment, ...]:
    """The fragments of ``package``, sorted by module name; modules starting with ``_`` are not
    fragments (shared helpers of the package)."""
    pkg = importlib.import_module(package)
    found: list[Fragment] = []
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("_") or info.ispkg:
            continue
        module = importlib.import_module(f"{package}.{info.name}")
        frag = getattr(module, "FRAGMENT", None)
        if not isinstance(frag, Fragment):
            raise FragmentError(f"{package}.{info.name}: define FRAGMENT = Fragment(...)")
        if frag.domain != info.name:
            raise FragmentError(
                f"{package}.{info.name}: FRAGMENT.domain is {frag.domain!r}, not the module name"
            )
        found.append(frag)
    return tuple(found)


def fragment_problems(fragments: tuple[Fragment, ...]) -> list[str]:
    """Rules of ADR-043 a fragment must follow, besides the registry's (ADR-012) checked by
    ``registry.validate`` on every tool. Empty when every fragment is well formed."""
    problems: list[str] = []
    domains: set[str] = set()
    ops: dict[str, str] = {}
    codes: dict[str, str] = {}
    for f in fragments:
        d = f.domain
        if not _DOMAIN.match(d):
            problems.append(f"fragment {d!r}: domain is lower_snake_case")
        if d in domains:
            problems.append(f"fragment {d}: duplicate domain")
        domains.add(d)
        names = [t.name for t in f.tools]
        if len(names) != len(set(names)):
            problems.append(f"fragment {d}: a tool is declared twice")
        typed = {t.name for t in f.typed}
        for t in f.tools:
            where = f"{d}.{t.name}"
            if not _TOOL.match(t.name):
                problems.append(f"{where}: tool names are lower_snake_case")
            if t.wave != WAVE:
                problems.append(f"{where}: a fragment tool belongs to wave {WAVE}")
            if t.name in typed:
                if t.name not in f.args:
                    problems.append(f"{where}: a typed tool needs its arguments in args")
                if t.risk == "auto" and not t.read_only:
                    problems.append(f"{where}: a typed read is read-only")
                if t.risk == "ask":
                    problems.append(f"{where}: a typed tool is a read (auto) or a write")
                if t.name in f.ops or t.name in f.served:
                    problems.append(f"{where}: typed, so neither an op nor served")
            elif t.remote_op == f"server.{t.name}":
                if t.name not in f.served:
                    problems.append(f"{where}: a served tool needs its handler in served")
            elif t.remote_op.startswith("tool:"):
                spec = f.ops.get(t.name)
                if spec is None:
                    problems.append(f"{where}: an operation needs its Op in ops")
                elif t.remote_op != f"tool:{spec.op}":
                    problems.append(f"{where}: remote_op does not name ops[{t.name!r}].op")
            else:
                problems.append(f"{where}: remote_op {t.remote_op!r} is not tool: or server.")
        kinds = {t.name: t for t in f.tools}
        for name, args in f.args.items():
            if name not in typed:
                problems.append(f"{d}.{name}: args given for a tool that is not typed here")
            problems.extend(_arg_problems(f"{d}.{name}", args, RESERVED_ARGS))
        for name, spec in f.ops.items():
            tool = kinds.get(name)
            if tool is None or tool.name in typed or tool.remote_op.startswith("server."):
                problems.append(f"{d}.{name}: an Op for a tool that is not an operation here")
                continue
            if not _OP.match(spec.op):
                problems.append(f"{d}.{name}: op {spec.op!r} is 'prefix.verb'")
            if spec.op in ops:
                problems.append(f"{d}.{name}: op {spec.op} is also {ops[spec.op]}'s")
            ops[spec.op] = f"{d}.{name}"
            if spec.document not in ("none", "optional", "required"):
                problems.append(f"{d}.{name}: document is none, optional or required")
            if spec.changes not in ("none", "kept", "agreement"):
                problems.append(f"{d}.{name}: changes is none, kept or agreement")
            if spec.changes != "none" and (
                tool.risk != "never_auto" or spec.document != "required"
            ):
                problems.append(f"{d}.{name}: an op that changes is never_auto, document required")
            if tool.risk == "auto" and spec.changes != "none":
                problems.append(f"{d}.{name}: an auto op changes nothing")
            problems.extend(_arg_problems(f"{d}.{name}", spec.args, RESERVED_ARGS))
        for name, srv in f.served.items():
            tool = kinds.get(name)
            if tool is None or tool.remote_op != f"server.{name}":
                problems.append(f"{d}.{name}: a handler for a tool that is not served here")
            if not callable(srv.handler):
                problems.append(f"{d}.{name}: the handler is not callable")
            problems.extend(_arg_problems(f"{d}.{name}", srv.args, frozenset({"pid"})))
        for name in f.deletes:
            tool = kinds.get(name)
            if tool is None or name not in typed or tool.risk != "never_auto":
                problems.append(f"{d}.{name}: deletes lists a typed write of this fragment")
            elif not tool.destructive:
                problems.append(f"{d}.{name}: a write that deletes is write(..., deletes=True)")
        for name in f.read_paths:
            if name not in typed:
                problems.append(f"{d}.{name}: read_paths names a typed tool of this fragment")
        for name, probe in f.selftest_args.items():
            if name not in typed:
                problems.append(f"{d}.{name}: selftest_args names a typed tool of this fragment")
            elif not isinstance(probe, Mapping):
                problems.append(f"{d}.{name}: selftest_args gives a dict of arguments")
        for p in f.prompts:
            if p.spec.wave != WAVE:
                problems.append(f"{d}: prompt {p.spec.name} belongs to wave {WAVE}")
            try:
                p.template.format(**{p.argument: "x"})
            except (KeyError, IndexError, ValueError) as exc:
                problems.append(f"{d}: prompt {p.spec.name} template: {exc!r}")
        own_codes: set[str] = set()
        for rule in f.lint_rules:
            if len(rule) != 4:
                problems.append(f"{d}: a lint rule is (code, severity, pattern, message)")
                continue
            code, severity, pattern, _message = rule
            if not _LINT.match(code) or severity != ("error" if code[0] == "E" else "warning"):
                problems.append(f"{d}: lint {code}: E### error or W### warning")
            if not isinstance(pattern, re.Pattern):
                problems.append(f"{d}: lint {code}: the pattern is re.compile(...)")
            if code in codes:
                problems.append(f"{d}: lint {code} is also {codes[code]}'s")
            codes[code] = d
            own_codes.add(code)
        if not f.guard_rules <= own_codes:
            problems.append(f"{d}: guard_rules names lint codes of this fragment only")
        checks = [c.name for c in f.selftest]
        if len(checks) != len(set(checks)) or not all(_DOMAIN.match(c) for c in checks):
            problems.append(f"{d}: selftest names are unique lower_snake_case")
        for key in (*f.excluded, *f.lifts):
            if ":" not in key:
                problems.append(f"{d}: {key!r} is '<server>:<tool>'")
        for name in f.merged_origins:
            if name in kinds:
                problems.append(f"{d}.{name}: merged_origins is for tools that already exist")
        if any(not str(n).strip() for n in f.to_check_in_revit):
            problems.append(f"{d}: an empty 'to check in Revit' note")
    return problems


def _arg_problems(where: str, args: list[ArgSpec], reserved: frozenset[str]) -> list[str]:
    problems: list[str] = []
    names: list[str] = []
    for a in args:
        if not isinstance(a, tuple) or len(a) != 4:
            problems.append(f"{where}: an argument is (name, type, default or REQUIRED, text)")
            continue
        names.append(a[0])
        if not str(a[3]).strip():
            problems.append(f"{where}.{a[0]}: describe the argument")
        if a[0] in reserved:
            problems.append(f"{where}.{a[0]}: added by the server, do not declare it")
    if len(names) != len(set(names)):
        problems.append(f"{where}: duplicate argument")
    return problems
