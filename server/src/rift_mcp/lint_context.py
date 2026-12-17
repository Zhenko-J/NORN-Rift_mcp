# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Lint rules that need the structure of a script and what will run it.

The rules of ``lint.RULES`` read one line at a time. These read the parsed script (parso) and
know where it goes, because the same line is right in one place and wrong in another:

* ``query``: a script of ``run_query``. It runs under a transaction group that is always rolled
  back; a committed transaction is a write (``WRITE_IN_QUERY``).
* ``modify``: a script of ``run_modify``. The run opens a transaction *group*; the script opens
  and commits its own transactions.
* ``family_body``: the ``body`` of ``create_family`` and ``edit_family``. The tool runs it with
  ``exec`` inside one open transaction of the family document (``F.family_tx``), with its own
  short list of names.

Rules:

* ``W012``: a family document loaded into another document while a transaction is open.
* ``W013``: a document closed while a transaction is open.
* ``W014``: a name used and never defined or imported.
* ``E019`` (``query`` only): a transaction committed in a script that only reads.

A warning never stops a script. ``E019`` is what ``run_query`` refuses before calling Revit.
"""

from __future__ import annotations

import builtins
import re
from typing import Any

QUERY = "query"
MODIFY = "modify"
FAMILY_BODY = "family_body"
CONTEXTS = (QUERY, MODIFY, FAMILY_BODY)

#: ``(code, severity, line, message)``.
Found = tuple[str, str, int, str]

#: What the add-in puts in the scope of a ``run_query`` or ``run_modify`` script: the engine's
#: variables (``IronPythonEngine.PrepareScope``), the extras of the Revit host (``RevitRunHost``)
#: and those of the AutoCAD host (``AcadRunHost``). A script goes to either host, so both count.
RUN_NAMES = frozenset(
    {
        "uiapp",
        "app",
        "uidoc",
        "doc",
        "inputs",
        "report_progress",
        "DB",
        "UI",
        "System",
        "eid",
        "db",
        "ed",
        "DbS",
        "Geo",
        "Acad",
        "h",
        "rift_tx",
        "rift_dry_run",
    }
)
#: The namespace ``create_family`` and ``edit_family`` give to ``exec(body, ns)``: nothing else is
#: there (no ``DB``, ``UI``, ``System``, ``uidoc`` or ``uiapp``).
BODY_NAMES = frozenset(
    {
        "fdoc",
        "doc",
        "project",
        "app",
        "F",
        "rift_family",
        "MM",
        "print",
        "report_progress",
        "inputs",
    }
)
_BUILTINS = frozenset(dir(builtins)) | {"__file__", "__builtins__"}

#: A script that builds names at run time: the lint cannot know what is defined.
_DYNAMIC = frozenset({"exec", "eval", "globals", "locals", "vars", "__import__", "execfile"})

_STDLIB = (
    "math",
    "re",
    "json",
    "itertools",
    "collections",
    "functools",
    "datetime",
    "time",
    "random",
    "traceback",
    "os",
    "sys",
)
_GENERIC = ("List", "Dictionary", "HashSet", "IList", "ICollection", "IEnumerable", "KeyValuePair")
_SYSTEM = ("Array", "Int64", "Int32", "Double", "Guid", "Math", "DateTime")
_REVIT_DB = (
    "FilteredElementCollector",
    "ElementId",
    "XYZ",
    "UV",
    "Line",
    "Arc",
    "Curve",
    "CurveLoop",
    "Plane",
    "SketchPlane",
    "Transform",
    "BoundingBoxXYZ",
    "Outline",
    "Options",
    "Solid",
    "Transaction",
    "TransactionGroup",
    "SubTransaction",
    "BuiltInCategory",
    "BuiltInParameter",
    "Element",
    "ElementType",
    "Wall",
    "Floor",
    "Level",
    "Grid",
    "View",
    "ViewSheet",
    "ViewPlan",
    "ViewSection",
    "View3D",
    "ViewFamilyType",
    "ViewFamily",
    "ViewType",
    "Family",
    "FamilySymbol",
    "FamilyInstance",
    "UnitUtils",
    "UnitTypeId",
    "SpecTypeId",
    "GroupTypeId",
    "StorageType",
    "Category",
    "Material",
    "Parameter",
    "ElementTransformUtils",
    "CopyPasteOptions",
    "Color",
    "OverrideGraphicSettings",
    "ParameterFilterElement",
    "ElementCategoryFilter",
    "ElementClassFilter",
    "LogicalAndFilter",
    "LogicalOrFilter",
    "TextNote",
    "Dimension",
    "Reference",
    "ReferenceArray",
    "RevitLinkInstance",
    "Document",
    "SaveAsOptions",
    "IFamilyLoadOptions",
    "FamilySource",
)
#: Names often used without their import, with the module they come from. ``""``: a Python
#: module (``import math``).
HOMES: dict[str, str] = {
    **dict.fromkeys(_STDLIB, ""),
    **dict.fromkeys(_GENERIC, "System.Collections.Generic"),
    **dict.fromkeys(_SYSTEM, "System"),
    **dict.fromkeys(_REVIT_DB, "Autodesk.Revit.DB"),
}
#: At most this many lines are reported by ``W014`` in one script.
MAX_UNDEFINED_LINES = 8

_DOCUMENT = re.compile(r"doc|project", re.IGNORECASE)
_NOT_A_DOCUMENT = re.compile(r"path|file|rfa|name|dir|folder|stream|writer|reader", re.IGNORECASE)
#: What opens a transaction for the length of a ``with`` block: Revit's own class and the
#: helpers of the shipped preludes (``tx`` in ``_common.py``, ``family_tx`` in ``_family.py``).
_OPENER = re.compile(r"(?:^|[^\w])(?:Transaction|tx|family_tx)\s*\(")
_FROM = re.compile(r"from\s+([\w.]+)\s+import\b")

Position = tuple[int, int]


def check(module: Any, context: str) -> list[Found]:
    """The findings of the rules above on a script parsed without a syntax error."""
    leaves = _leaves(module)
    found = _transactions(module, leaves, context) + _undefined(leaves, context)
    if context == QUERY:
        found += _commit_in_query(leaves)
    return found


def _leaves(module: Any) -> list[Any]:
    out = []
    leaf = module.get_first_leaf()
    while leaf is not None:
        out.append(leaf)
        leaf = leaf.get_next_leaf()
    return out


def _walk(node: Any) -> Any:
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


def _is(leaf: Any, value: str) -> bool:
    return leaf is not None and leaf.type in ("operator", "keyword") and leaf.value == value


def _at(leaves: list[Any], index: int) -> Any:
    return leaves[index] if 0 <= index < len(leaves) else None


def _member_calls(leaves: list[Any]) -> list[tuple[int, str, str]]:
    """``(index of the dot, receiver, member)`` of every ``receiver.member(``; the receiver is
    the last name before the dot, empty when it is not a plain name."""
    out = []
    for i, leaf in enumerate(leaves):
        name = _at(leaves, i + 1)
        if not _is(leaf, ".") or name is None or name.type != "name":
            continue
        if not _is(_at(leaves, i + 2), "("):
            continue
        before = _at(leaves, i - 1)
        receiver = before.value if before is not None and before.type == "name" else ""
        out.append((i, receiver, name.value))
    return out


# -- W012, W013: a transaction is open ----------------------------------------------------------


def _open_spans(module: Any, leaves: list[Any]) -> list[tuple[Position, Position]]:
    """Where a transaction the script opened is open: a ``with`` block of ``Transaction(...)``
    (or of a prelude helper), and from ``t.Start()`` to the next ``t.Commit()`` or
    ``t.RollBack()`` of a variable assigned from ``Transaction(...)`` (to the end of the script
    when it is never ended)."""
    spans: list[tuple[Position, Position]] = []
    for node in _walk(module):
        if node.type != "with_stmt":
            continue
        head = "".join(c.get_code() for c in node.children[1:-2])
        if _OPENER.search(head):
            spans.append((node.children[-1].start_pos, node.end_pos))
    variables: set[str] = set()
    for i, leaf in enumerate(leaves):
        if leaf.type != "name" or leaf.value != "Transaction" or not _is(_at(leaves, i + 1), "("):
            continue
        j = i - 1
        if _is(_at(leaves, j), ".") and _at(leaves, j - 1) is not None:
            j -= 2  # DB.Transaction(
        target = _at(leaves, j - 1)
        if _is(_at(leaves, j), "=") and target is not None and target.type == "name":
            variables.add(target.value)
    calls = _member_calls(leaves)
    ends = [
        (leaves[i].start_pos, receiver)
        for i, receiver, member in calls
        if receiver in variables and member in ("Commit", "RollBack")
    ]
    for i, receiver, member in calls:
        if receiver not in variables or member != "Start":
            continue
        start = leaves[i].start_pos
        after = [pos for pos, name in ends if name == receiver and pos > start]
        spans.append((start, min(after) if after else module.end_pos))
    return spans


def _transactions(module: Any, leaves: list[Any], context: str) -> list[Found]:
    body = context == FAMILY_BODY
    spans = [] if body else _open_spans(module, leaves)
    found: list[Found] = []
    for i, receiver, member in _member_calls(leaves):
        pos = leaves[i].start_pos
        if not body and not any(start < pos < end for start, end in spans):
            continue
        first = _at(leaves, i + 3)
        after_first = _at(leaves, i + 4)
        loads = (
            member == "LoadFamily"
            and first is not None
            and first.type == "name"
            and (_is(after_first, ",") or _is(after_first, ")"))
            and bool(_DOCUMENT.search(first.value))
            and not _NOT_A_DOCUMENT.search(first.value)
        ) or (member == "load" and receiver in ("F", "rift_family"))
        closes = member == "Close" and (
            (bool(_DOCUMENT.search(receiver)) and not _NOT_A_DOCUMENT.search(receiver))
            or (
                first is not None
                and first.type == "keyword"
                and first.value in ("True", "False")
                and _is(after_first, ")")
            )
        )
        if loads:
            found.append(("W012", "warning", pos[0], _LOAD_IN_BODY if body else _LOAD_IN_SCRIPT))
        elif closes:
            found.append(("W013", "warning", pos[0], _CLOSE_IN_BODY if body else _CLOSE_IN_SCRIPT))
    return found


_LOAD_IN_BODY = (
    "the body loads the family into a document: create_family and edit_family run the body "
    "inside one open transaction of the family document, and Revit refuses LoadFamily while a "
    "transaction is open. Remove this line: the tool loads the family after the body (its "
    "arguments load or reload, overwrite, place)"
)
_LOAD_IN_SCRIPT = (
    "LoadFamily of a family document while a transaction of this script is open: Revit "
    "refuses it. Commit the transaction first, then load; or use edit_family or load_family, "
    "which open and close their transactions in the right order"
)
_CLOSE_IN_BODY = (
    "the body closes a document: the run holds a transaction open and Revit refuses to close a "
    "document with an open transaction. Remove this line: the run owns the family document "
    "and closes it itself"
)
_CLOSE_IN_SCRIPT = (
    "Close while a transaction of this script is open: Revit refuses to close a document with "
    "an open transaction. Commit or roll back first; a document the run created or opened is "
    "closed by the run itself (ADR-041)"
)


# -- W014: a name used and never defined --------------------------------------------------------


def _star_modules(leaves: list[Any]) -> list[str]:
    """The modules of every ``from <module> import *``."""
    out = []
    for leaf in leaves:
        node = leaf.parent
        if leaf.type == "operator" and leaf.value == "*" and node.type == "import_from":
            match = _FROM.match(node.get_code(include_prefix=False))
            out.append(match.group(1) if match else "?")
    return out


def _in_import(leaf: Any) -> bool:
    node = leaf.parent
    while node is not None:
        if node.type in ("import_name", "import_from"):
            return True
        node = node.parent
    return False


def _loads(leaves: list[Any]) -> tuple[set[str], list[Any]]:
    """The names a script binds anywhere (assignments, imports, definitions, parameters, loop
    and ``with`` targets, ``global``) and the leaves that read a name."""
    bound: set[str] = set()
    read: list[Any] = []
    for i, leaf in enumerate(leaves):
        if leaf.type != "name":
            continue
        parent = leaf.parent
        if leaf.is_definition() or parent.type in ("global_stmt", "nonlocal_stmt"):
            bound.add(leaf.value)
        elif _in_import(leaf) or _is(_at(leaves, i - 1), "."):
            continue  # a module path, or an attribute: not a name of the scope
        elif parent.type == "argument" and parent.children[0] is leaf and len(parent.children) > 1:
            if _is(parent.children[1], "="):
                continue  # a keyword argument: f(name=value)
            read.append(leaf)
        else:
            read.append(leaf)
    return bound, read


def _hint(name: str, context: str) -> str:
    home = HOMES.get(name)
    if home == "":
        return f"add `import {name}`"
    if home:
        return f"add `from {home} import {name}`"
    hint = "define it before use, or import it"
    if name[:1].isupper():
        hint += f" (a Revit API type: `from Autodesk.Revit.DB import {name}`"
        hint += ")" if context == FAMILY_BODY else f", or write DB.{name})"
    return hint


def _undefined(leaves: list[Any], context: str) -> list[Found]:
    bound, read = _loads(leaves)
    used = {leaf.value for leaf in read}
    if used & _DYNAMIC:
        return []
    known = bound | _BUILTINS | (BODY_NAMES if context == FAMILY_BODY else RUN_NAMES)
    stars = _star_modules(leaves)
    if not all(m == "System" or m.startswith(("System.", "Autodesk.Revit.")) for m in stars):
        return []  # a star import from a module the lint cannot read (AutoCAD's have a Line too)
    revit_star = any(m.startswith("Autodesk.") for m in stars)
    by_line: dict[int, list[str]] = {}
    seen: set[str] = set()
    for leaf in read:
        name = leaf.value
        if name in known or name in seen:
            continue
        if stars:
            # Under a star import only names whose module is known are judged, and under one of
            # the Revit API only those no Revit namespace can hold: Python modules and the
            # generic collections.
            home = HOMES.get(name)
            if home is None or home in stars:
                continue
            if revit_star and home not in ("", "System.Collections.Generic"):
                continue
        seen.add(name)
        by_line.setdefault(leaf.start_pos[0], []).append(name)
    found: list[Found] = []
    for line in sorted(by_line)[:MAX_UNDEFINED_LINES]:
        names = by_line[line]
        quoted = ", ".join(f"'{n}'" for n in names)
        fixes = "; ".join(dict.fromkeys(_hint(n, context) for n in names))
        scope = (
            "A body sees only fdoc, doc (the family), project, app, F, MM, inputs, print and "
            "report_progress"
            if context == FAMILY_BODY
            else "A script sees only doc, uidoc, uiapp, app, inputs, DB, UI, System and what "
            "it imports"
        )
        found.append(
            (
                "W014",
                "warning",
                line,
                f"{quoted} used and never defined or imported: the script would stop with "
                f"NameError (name {quoted.split(', ')[0]} is not defined). {scope}: {fixes}",
            )
        )
    return found


# -- E019: a committed transaction in a query ---------------------------------------------------


def _commit_in_query(leaves: list[Any]) -> list[Found]:
    """A script that builds a ``Transaction`` and commits it: a write, with high confidence. A
    transaction that is rolled back (a temporary change, to measure) is not one."""
    builds = any(
        leaf.type == "name" and leaf.value == "Transaction" and _is(_at(leaves, i + 1), "(")
        for i, leaf in enumerate(leaves)
    )
    if not builds:
        return []
    others: set[str] = set()  # variables assigned from TransactionGroup( or SubTransaction(
    for i, leaf in enumerate(leaves):
        if leaf.type == "name" and leaf.value in ("TransactionGroup", "SubTransaction"):
            j = i - 1
            if _is(_at(leaves, j), "."):
                j -= 2
            target = _at(leaves, j - 1)
            if _is(_at(leaves, j), "=") and target is not None and target.type == "name":
                others.add(target.value)
    return [
        ("E019", "error", leaves[i].start_pos[0], COMMIT_IN_QUERY)
        for i, receiver, member in _member_calls(leaves)
        if member == "Commit" and receiver not in others
    ]


COMMIT_IN_QUERY = (
    "this script commits a transaction, and run_query only reads: Revit would run it, undo "
    "everything and answer WRITE_IN_QUERY. To change the model send the same script with "
    "run_modify (dry_run true first); to only measure, roll the transaction back instead of "
    "committing it"
)
