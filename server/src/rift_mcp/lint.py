# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Server-side lint of agent scripts before they reach Revit (ADR-017, M2).

Ground truth for syntax stays the add-in's ``compile`` (IronPython 3.4 itself); this lint
catches, before anything is sent, what IronPython 3.4 rejects with a confusing message and the
Revit API pitfalls that turn a write into a mess. Errors stop ``run_modify`` (``LINT_ERROR``);
warnings travel back with the result. f-strings are accepted (P-D4).

Two kinds of rules: ``RULES`` read one line at a time, whatever runs the script; the rules of
``lint_context`` read the parsed script and need to know what runs it (``lint(..., context=)``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import parso

from . import lint_context as _context
from .fragment import load_fragments

GRAMMAR = parso.load_grammar(version="3.6")


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str  # "error" | "warning"
    line: int
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "line": self.line,
            "message": self.message,
        }


@dataclass
class LintReport:
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "errors": [f.to_dict() for f in self.errors],
            "warnings": [f.to_dict() for f in self.warnings],
        }


#: (code, severity, pattern, message). Patterns run on each line with comments stripped.
RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (
        # parso's 3.6 grammar reports := as a bare syntax error: say what it is.
        "E002",
        "error",
        re.compile(r"[\w)\]]\s*:=|\(\s*\w+\s*:="),
        "the walrus operator := is not IronPython 3.4",
    ),
    (
        "E010",
        "error",
        re.compile(r"\bOpenAndActivateDocument\s*\("),
        "OpenAndActivateDocument is forbidden inside a run (ADR-007): use open_document",
    ),
    (
        "E011",
        "error",
        re.compile(r"\.(Save|SynchronizeWithCentral|SaveCloudModel)\s*\("),
        "saving or synchronising is blocked during a run (ADR-006): the run would fail",
    ),
    (
        "E012",
        "error",
        re.compile(r"^\s*(import|from)\s+(clr|ctypes|subprocess|socket|multiprocessing)\b"),
        "this module is refused by the add-in's import guard (ADR-016)",
    ),
    (
        "E013",
        "error",
        re.compile(r"\b(TaskDialog|MessageBox)\.Show\s*\("),
        "a modal dialog would block Revit under the agent's run: print instead",
    ),
    (
        "E014",
        "error",
        re.compile(r"\bIFailuresPreprocessor\b"),
        "a custom failures preprocessor hides failures from the guard (ADR-010)",
    ),
    (
        "W001",
        "warning",
        re.compile(r"\.IntegerValue\b"),
        "ElementId.IntegerValue is obsolete since Revit 2024 and removed in Revit 2026: use .Value",
    ),
    (
        "W002",
        "warning",
        re.compile(r"\bElementId\(\s*\d+\s*\)"),
        "ElementId(<int literal>): ids differ between documents; look the element up instead",
    ),
    (
        "W003",
        "warning",
        re.compile(r"\bActiveView\b"),
        "ActiveView in a write depends on what the user looks at; name the view instead",
    ),
    (
        "W004",
        "warning",
        re.compile(r"\bTransaction\s*\(\s*\)"),
        "Transaction() needs the document and a name: Transaction(doc, 'what')",
    ),
    (
        "W005",
        "warning",
        re.compile(r"\bLoadFrom\b|\bAddReference"),
        "loading assemblies from a script is outside the guard's view",
    ),
    (
        "W006",
        "warning",
        re.compile(r"\.(SaveAs|Close)\s*\("),
        "SaveAs and Close work only on a document the run created or opened (ADR-041); save "
        "through rift_family.save_as, which stages the file and puts it at its path in writes "
        "only when the run is kept (ADR-050): a direct SaveAs there is cancelled outside a dry run",
    ),
    # ADR-042 §7: what Revit's undo does not restore, and files read or written during a run.
    (
        "E015",
        "error",
        re.compile(r"\.PublishCoordinates\s*\("),
        "PublishCoordinates writes the linked file on disk, outside any undo: acquire the "
        "coordinates from the host instead (acquire_shared_coordinates)",
    ),
    (
        "E016",
        "error",
        re.compile(r"\.(Reload|Unload|LoadFrom)\s*\("),
        "reloading or unloading a link runs outside the transaction and Revit cannot undo it: "
        "use reload_link or unload_link",
    ),
    (
        "E017",
        "error",
        re.compile(
            r"\b(CheckoutElements|CheckoutWorksets|RelinquishOwnership|TransactWithCentral"
            r"|EraseSchemaAndAllEntities)\b"
        ),
        "this exchange with the central model or stored data is not undone with the run",
    ),
    (
        "E018",
        "error",
        re.compile(r"\bdoc\.(Import|Link)\s*\("),
        "imports and links from a script are not guarded: use import_cad or link_model",
    ),
    (
        "W011",
        "warning",
        re.compile(r"\bdoc\.Export\s*\("),
        "an export from a script writes its file where the script says, without the path "
        "checks of the export_* tools, and not at all in a dry run of run_modify (ADR-045)",
    ),
    (
        "W007",
        "warning",
        re.compile(r"\bNewRooms2\s*\("),
        "NewRooms2 creates a room in every free circuit at once: prefer create_room with "
        "all_enclosed and max_created",
    ),
    (
        "W008",
        "warning",
        re.compile(r"\bReferenceIntersector\s*\((?![^)]*View3D)"),
        "ReferenceIntersector needs a 3D view: pass a View3D the document has (cast_ray)",
    ),
    (
        "W009",
        "warning",
        re.compile(r"\bParseFromStableRepresentation\b"),
        "a reference rebuilt from text may point anywhere: build it from element ids and faces",
    ),
    (
        "W010",
        "warning",
        re.compile(
            r"\b(AppearanceAssetEditScope|StructuralAssetEditScope|ThermalAssetEditScope)\b"
        ),
        "an asset edit scope left open is an open transaction: close it in a finally "
        "(Commit or Cancel)",
    ),
)


def _strip_comment(line: str) -> str:
    # Good enough for a lint: a '#' inside a string only hides the rest of that line from the rules.
    out, quote = [], ""
    for ch in line:
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif ch == "#":
            break
        out.append(ch)
    return "".join(out)


def _syntax(module: Any) -> list[Finding]:
    found: list[Finding] = []
    for err in GRAMMAR.iter_errors(module):
        found.append(Finding("E001", "error", err.start_pos[0], f"syntax: {err.message}"))
    for node in _walk(module):
        kind = node.type
        line = node.start_pos[0]
        if kind == "namedexpr_test":
            found.append(
                Finding("E002", "error", line, "the walrus operator := is not IronPython 3.4")
            )
        elif kind == "async_stmt" or (kind == "keyword" and node.value in ("async", "await")):
            found.append(
                Finding("E003", "error", line, "async/await is not available in IronPython 3.4")
            )
        elif kind == "expr_stmt" and any(c.type == "annassign" for c in node.children):
            found.append(
                Finding("E004", "error", line, "variable annotations are not IronPython 3.4")
            )
    return found


def _walk(node: Any) -> Any:
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


#: Rules about the import guard and the script policy: in the Loki mode the add-in refuses no
#: import and no member (ADR-037 §4, ADR-042 §7).
GUARD_RULES = frozenset({"E012", "W005", "E015", "E016", "E017"})

#: The rules of ``lint_context``: found by reading the parsed script, for a given context.
CONTEXT_CODES = frozenset({"W012", "W013", "W014", "E019"})

# ADR-043: each M8 fragment may add rules (codes unique across RIFT) and lift some of them in Loki.
_LINE_CODES = frozenset(code for code, *_ in RULES)
if CONTEXT_CODES & _LINE_CODES:
    raise ValueError("a lint code of lint_context is already a line rule")
_BASE_CODES = _LINE_CODES | {"E001", "E002", "E003", "E004"} | CONTEXT_CODES
for _f in load_fragments():
    for _rule in _f.lint_rules:
        if _rule[0] in _BASE_CODES:
            raise ValueError(f"fragment {_f.domain}: lint code {_rule[0]} is already RIFT's")
RULES = RULES + tuple(r for f in load_fragments() for r in f.lint_rules)
GUARD_RULES = GUARD_RULES | frozenset(c for f in load_fragments() for c in f.guard_rules)


def lint(script: str, *, unrestricted: bool = False, context: str | None = None) -> LintReport:
    """The findings of a script. ``context`` says what will run it (``lint_context.CONTEXTS``:
    ``query``, ``modify``, ``family_body``) and adds the rules that depend on it (W012, W013,
    W014, and E019 for a query); without one only the line rules and the syntax are checked."""
    if context is not None and context not in _context.CONTEXTS:
        raise ValueError(f"unknown lint context: {context!r}")
    report = LintReport()
    module = GRAMMAR.parse(script)
    report.findings.extend(_syntax(module))
    if context is not None and not any(f.code == "E001" for f in report.findings):
        # A script that does not parse has no structure to read: its syntax error is enough.
        report.findings.extend(Finding(*found) for found in _context.check(module, context))
    for number, raw in enumerate(script.splitlines(), start=1):
        line = _strip_comment(raw)
        for code, severity, pattern, message in RULES:
            if unrestricted and code in GUARD_RULES:
                continue
            if pattern.search(line):
                report.findings.append(Finding(code, severity, number, message))
    # One finding per code and line is enough.
    seen: set[tuple[str, int]] = set()
    unique = []
    for f in report.findings:
        if (f.code, f.line) not in seen:
            seen.add((f.code, f.line))
            unique.append(f)
    report.findings = sorted(unique, key=lambda f: (f.line, f.code))
    return report
