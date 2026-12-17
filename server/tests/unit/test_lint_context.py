# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The lint rules that read the structure of a script and know what runs it (W012, W013, W014,
E019). One test per rule, built from the failure it is there to prevent; then the scripts shipped
with the add-in and with the server, on which none of them may fire."""

from __future__ import annotations

from pathlib import Path

import pytest
from scripts_dir import ROOT, SCRIPTS
from test_tools import COMPILE_OK, LEASE_OK, FakeAddin, _client

from rift_mcp import lint_context, selftest_tools
from rift_mcp.errors import RiftError
from rift_mcp.lint import CONTEXT_CODES, RULES, lint
from rift_mcp.tools import run_modify as rm
from rift_mcp.tools import run_query as rq
from rift_mcp.tools import typed


def found(script: str, context: str | None) -> list[tuple[str, int]]:
    """``(code, line)`` of the context rules that fire."""
    report = lint(script, context=context)
    return [(f.code, f.line) for f in report.findings if f.code in CONTEXT_CODES]


def message(script: str, context: str, code: str) -> str:
    return next(f.message for f in lint(script, context=context).findings if f.code == code)


# -- W012: LoadFamily while a transaction is open -----------------------------------------------

#: Measured: "LoadFamily inside an open transaction", from create_family and edit_family bodies
#: and from run_modify scripts.
BODY_THAT_LOADS = (
    "F.box(doc, 'Left', 'Right', 'Front', 'Back', 'Bottom', 'Top')\ndoc.LoadFamily(project)\n"
)
SCRIPT_THAT_LOADS = (
    "from Autodesk.Revit.DB import Transaction\n"
    "fam = doc.EditFamily(doc.GetElement(eid(inputs['family'])))\n"
    "t = Transaction(doc, 'reload')\n"
    "t.Start()\n"
    "fam.LoadFamily(doc, inputs['options'])\n"
    "t.Commit()\n"
)


def test_w012_a_body_that_loads_the_family_itself() -> None:
    assert found(BODY_THAT_LOADS, "family_body") == [("W012", 2)]
    text = message(BODY_THAT_LOADS, "family_body", "W012")
    assert "open transaction" in text and "Remove this line" in text
    assert found("F.load(fdoc, project)\n", "family_body") == [("W012", 1)]
    # Nesting a family file inside the family is the other LoadFamily, and needs the transaction.
    assert found("loaded = doc.LoadFamily(inputs['nested_path'])\n", "family_body") == []
    assert (
        found("nested_path = inputs['p']\ndoc.LoadFamily(nested_path, None)\n", "family_body") == []
    )


def test_w012_a_script_that_loads_between_start_and_commit() -> None:
    assert found(SCRIPT_THAT_LOADS, "modify") == [("W012", 5)]
    assert "Commit the transaction first" in message(SCRIPT_THAT_LOADS, "modify", "W012")
    after = SCRIPT_THAT_LOADS.replace(
        "fam.LoadFamily(doc, inputs['options'])\nt.Commit()\n",
        "t.Commit()\nfam.LoadFamily(doc, inputs['options'])\n",
    )
    assert found(after, "modify") == []
    in_with = (
        "from Autodesk.Revit.DB import Transaction\n"
        "fam = doc.EditFamily(doc.GetElement(eid(1)))\n"
        "with Transaction(doc, 'x') as t:\n"
        "    t.Start()\n"
        "    fam.LoadFamily(doc)\n"
        "    t.Commit()\n"
        "fam.LoadFamily(doc)\n"
    )
    assert found(in_with, "modify") == [("W012", 5)]
    # Loading a family file into the model needs the transaction: not this rule.
    from_file = SCRIPT_THAT_LOADS.replace("fam.LoadFamily(doc, ", "doc.LoadFamily(inputs['path'], ")
    assert found(from_file, "modify") == []


# -- W013: closing a document while a transaction is open ----------------------------------------

#: Measured: "closing a document with a transaction open".
BODY_THAT_CLOSES = "F.param(doc, 'Width', value=600)\nfdoc.Close(False)\n"
SCRIPT_THAT_CLOSES = (
    "from Autodesk.Revit.DB import Transaction\n"
    "other = app.NewFamilyDocument(inputs['template'])\n"
    "t = Transaction(other, 'build')\n"
    "t.Start()\n"
    "other.Close(False)\n"
    "t.Commit()\n"
)


def test_w013_a_body_that_closes_the_family_document() -> None:
    assert found(BODY_THAT_CLOSES, "family_body") == [("W013", 2)]
    text = message(BODY_THAT_CLOSES, "family_body", "W013")
    assert "open transaction" in text and "closes it itself" in text
    # A file or a stream is not a document.
    assert found("log_file = open(inputs['p'])\nlog_file.Close()\n", "family_body") == []
    assert found("writer = inputs['w']\nwriter.Close()\n", "family_body") == []


def test_w013_a_script_that_closes_between_start_and_commit() -> None:
    assert found(SCRIPT_THAT_CLOSES, "modify") == [("W013", 5)]
    assert "Commit or roll back first" in message(SCRIPT_THAT_CLOSES, "modify", "W013")
    after = SCRIPT_THAT_CLOSES.replace(
        "other.Close(False)\nt.Commit()\n", "t.Commit()\nother.Close(False)\n"
    )
    assert found(after, "modify") == []
    rolled_back = SCRIPT_THAT_CLOSES.replace(
        "other.Close(False)\nt.Commit()\n", "t.RollBack()\nother.Close(False)\n"
    )
    assert found(rolled_back, "modify") == []


# -- W014: a name used and never defined ---------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "name", "fix"),
    [
        # Measured: NameError, name 'math' / 'List' / 'FilteredElementCollector' is not defined.
        ("r = math.sqrt(2)\n", "math", "add `import math`"),
        ("ids = List[int]()\n", "List", "add `from System.Collections.Generic import List`"),
        (
            "n = FilteredElementCollector(doc).GetElementCount()\n",
            "FilteredElementCollector",
            "add `from Autodesk.Revit.DB import FilteredElementCollector`",
        ),
    ],
)
@pytest.mark.parametrize("context", ["query", "modify", "family_body"])
def test_w014_a_name_never_defined(line: str, name: str, fix: str, context: str) -> None:
    assert found(line, context) == [("W014", 1)]
    text = message(line, context, "W014")
    assert f"name '{name}' is not defined" in text
    assert fix in text


def test_w014_knows_what_each_runner_gives() -> None:
    run = "result = [doc.Title, uidoc, uiapp, app, inputs, DB.XYZ, UI, System.Math.PI, eid(1)]\n"
    assert found(run + "report_progress(50, 'half')\nprint(run_names)\n", "query") == [("W014", 3)]
    # AutoCAD's scope: doc, db, ed, the namespaces and the handle resolver.
    assert found("result = [db, ed, DbS, Geo, Acad, h('1F')]\n", "modify") == []
    body = "F.box(fdoc, 1, 2, 3, 4, 5, 6)\nrift_family.param(doc, 'W', value=MM * inputs['w'])\n"
    assert found(body + "print(project.Title, app)\nreport_progress(1, 'x')\n", "family_body") == []
    # A body has no DB, UI, System, uidoc or uiapp.
    assert found("p = DB.XYZ(0, 0, 0)\n", "family_body") == [("W014", 1)]
    assert found("p = DB.XYZ(0, 0, 0)\n", "modify") == []
    text = message("x = Wall\n", "modify", "W014")
    assert "from Autodesk.Revit.DB import Wall" in text and "A script sees only" in text


def test_w014_names_a_script_defines_are_not_reported() -> None:
    script = (
        "import math, re as regex\n"
        "import os.path\n"
        "from System.Collections.Generic import List, Dictionary as D\n"
        "from Autodesk.Revit.DB import (FilteredElementCollector as FEC,\n"
        "                               Wall, ElementId)\n"
        "TOTAL = 0\n"
        "class Box(object):\n"
        "    kind = 'box'\n"
        "    def __init__(self, w, h=2, *rest, **more):\n"
        "        self.w, self.h, self.rest, self.more = w, h, rest, more\n"
        "    @property\n"
        "    def area(self):\n"
        "        return self.w * self.h\n"
        "def walk(items, key=lambda it, k=1: it.Id.Value * k, *, reverse=False):\n"
        "    global TOTAL\n"
        "    out = []\n"
        "    for index, (a, b) in enumerate(items):\n"
        "        TOTAL += 1\n"
        "        out.append((index, a, b))\n"
        "    squares = {n: n * n for n in range(3) if n}\n"
        "    pairs = [(x, y) for x in range(2) for y in range(x)]\n"
        "    first, *others = out or [None]\n"
        "    try:\n"
        "        value = int(inputs.get('v', 0))\n"
        "    except (ValueError, TypeError) as exc:\n"
        "        value = len(str(exc))\n"
        "    finally:\n"
        "        del first\n"
        "    with open('x') as fh:\n"
        "        data = fh.read()\n"
        "    def inner(p):\n"
        "        nonlocal value\n"
        "        value += p\n"
        "        return value\n"
        "    return sorted(out, key=key, reverse=reverse), squares, pairs, others, data, inner(1)\n"
        "walls = FEC(doc).OfClass(Wall).ToElements()\n"
        "ids = List[ElementId]()\n"
        "names = D[str, int]()\n"
        "r = math.sqrt(2) if regex.match('a', 'a') else os.path.sep\n"
        "print(f'{r:.2f} {len(walls)!r} {names}', sep='', end='')\n"
        "result = {'area': Box(1).area, 'walk': walk([], reverse=True), 'ids': ids}\n"
    )
    for context in ("query", "modify"):
        assert found(script, context) == []
    assert lint(script).errors == []


def test_w014_under_a_star_import_only_names_from_elsewhere_are_judged() -> None:
    star = "from Autodesk.Revit.DB import *\n"
    assert found(star + "w = FilteredElementCollector(doc).OfClass(Wall)\n", "query") == []
    assert found(star + "ids = List[ElementId]()\nr = math.pi\n", "query") == [
        ("W014", 2),
        ("W014", 3),
    ]
    generic = star + "from System.Collections.Generic import *\n"
    assert found(generic + "ids = List[ElementId]()\n", "query") == []
    # A star import the lint cannot read (another module, AutoCAD's namespaces): nothing is said.
    assert found("from helpers import *\nr = math.pi\n", "query") == []
    acad = "from Autodesk.AutoCAD.DatabaseServices import *\n"
    assert found(acad + "x = Line(a0, a1)\n", "modify") == []
    # Names built at run time: the lint cannot know them.
    assert found("exec('import math')\nr = math.pi\n", "query") == []


def test_w014_one_finding_per_line_and_a_bounded_number() -> None:
    assert found("x = alpha + beta\ny = alpha\n", "query") == [("W014", 1)]
    assert "'alpha', 'beta'" in message("x = alpha + beta\n", "query", "W014")
    many = "".join(f"v{i} = undefined_{i}\n" for i in range(30))
    assert len(found(many, "query")) == lint_context.MAX_UNDEFINED_LINES


# -- ElementId.IntegerValue: already covered ------------------------------------------------------


def test_element_id_integer_value_is_w001_with_its_fix() -> None:
    """Measured: AttributeError, 'ElementId' object has no attribute 'IntegerValue'. The line rule
    W001 has flagged it since M2 and says what to write; no second rule is added for it."""
    for context in (None, "query", "modify", "family_body"):
        report = lint("i = doc.ProjectInformation.Id.IntegerValue\n", context=context)
        assert [(f.code, f.severity, f.line) for f in report.findings] == [("W001", "warning", 1)]
        assert "use .Value" in report.findings[0].message
    assert [code for code, *_ in RULES].count("W001") == 1


# -- E019 and run_query: a committed transaction is not a read ------------------------------------

COMMITS = (
    "from Autodesk.Revit.DB import Transaction\n"
    "t = Transaction(doc, 'rename')\n"
    "t.Start()\n"
    "doc.ProjectInformation.Name = 'X'\n"
    "t.Commit()\n"
    "result = 1\n"
)
ROLLS_BACK = COMMITS.replace("t.Commit()", "t.RollBack()")


def test_e019_only_in_a_query_and_only_for_a_commit() -> None:
    assert found(COMMITS, "query") == [("E019", 5)]
    assert "run_modify" in message(COMMITS, "query", "E019")
    assert found(COMMITS, "modify") == []
    assert found(ROLLS_BACK, "query") == []  # a temporary change, to measure
    assert found("t.Commit()\n", "query") == [("W014", 1)]  # no transaction is built here
    group = (
        "from Autodesk.Revit.DB import Transaction, TransactionGroup\n"
        "g = TransactionGroup(doc, 'g')\ng.Start()\n"
        "t = Transaction(doc, 't')\nt.Start()\nt.RollBack()\ng.Commit()\n"
    )
    assert found(group, "query") == []


async def test_run_query_refuses_a_committed_transaction_without_calling_revit() -> None:
    addin = FakeAddin()
    out = await rq.run_query(_client(addin), rq.RunQueryInput(script=COMMITS))
    assert addin.calls == []
    assert out["ok"] is False
    error = out["error"]
    assert error["code"] == "READ_ONLY_MODE"
    assert "run_modify" in error["message"] and "line 5" in error["message"]
    assert error["details"]["use"] == "run_modify"
    assert error["details"]["lint"]["errors"][0]["code"] == "E019"


async def test_run_query_still_sends_what_the_lint_is_not_sure_of() -> None:
    """A rollback, a bare Commit and a save are left to the add-in's read guard, as before."""
    for script in (ROLLS_BACK, "t.Commit()\n", "doc.Save()\nresult = 1\n"):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        addin.answer("compile", COMPILE_OK)
        addin.answer("run", {"status": "ok", "result": {"outcome": "ok"}, "target": {}})
        out = await rq.run_query(_client(addin), rq.RunQueryInput(script=script))
        assert out["ok"] is True, script
        assert [c["op"] for c in addin.calls] == ["lease", "compile", "run"]


async def test_the_selftest_of_the_read_guard_still_reaches_the_add_in() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer(
        "run",
        {
            "status": "error",
            "error": {"code": "WRITE_IN_QUERY", "message": "rolled back"},
            "result": {"outcome": "rolled_back", "reason": "WRITE_IN_QUERY"},
        },
    )
    with pytest.raises(RiftError) as info:
        await rq.run_query(_client(addin), rq.RunQueryInput(script=COMMITS, refuse_writes=False))
    assert info.value.code == "WRITE_IN_QUERY"


async def test_run_modify_returns_the_context_warnings_and_still_runs() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("compile", COMPILE_OK)
    addin.answer("run", {"status": "ok", "result": {"outcome": "rolled_back", "reason": "dry_run"}})
    out = await rm.run_modify(
        _client(addin), rm.RunModifyInput(script=SCRIPT_THAT_LOADS, expected_document="P")
    )
    assert out["ok"] is True
    assert [w["code"] for w in out["lint"]["warnings"]] == ["W012"]
    assert addin.calls[-1]["op"] == "run"


# -- the bodies of create_family and edit_family --------------------------------------------------


def _family_answer() -> dict:
    return {"status": "ok", "result": {"tool": "create_family", "result": {}, "run": {}}}


async def test_a_family_body_is_linted_and_sent_with_its_warnings() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _family_answer())
    out = await typed.call_typed(
        _client(addin),
        "create_family",
        True,
        {
            "template": "Metric Generic Model",
            "name": "Box",
            "body": BODY_THAT_LOADS + "r = math.pi\n",
            "expected_document": "P",
        },
    )
    assert out["ok"] is True
    assert [(w["code"], w["line"]) for w in out["lint"]["warnings"]] == [("W012", 2), ("W014", 3)]
    assert addin.calls[1]["args"]["inputs"]["body"].startswith("F.box(")


async def test_a_failed_family_body_says_what_the_lint_had_seen() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "error",
            "error": {"code": "SCRIPT_ERROR", "message": "NameError at line 60"},
            "result": {"error": {"type": "NameError", "message": "name 'math' is not defined"}},
        },
    )
    with pytest.raises(RiftError) as info:
        await typed.call_typed(
            _client(addin),
            "edit_family",
            True,
            {"family": "Box", "body": "r = math.pi\n", "expected_document": "P"},
        )
    assert info.value.code == "SCRIPT_ERROR"
    assert "name 'math' is not defined" in info.value.message
    assert "lint: W014 line 1" in info.value.message and "import math" in info.value.message


async def test_a_clean_body_and_a_tool_without_a_body_have_no_lint_key() -> None:
    for inputs in (
        {"template": "T", "name": "Box", "body": "F.param(doc, 'Width', value=600)\n"},
        {"template": "T", "name": "Box"},
    ):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        addin.answer("tool", _family_answer())
        out = await typed.call_typed(
            _client(addin), "create_family", True, {**inputs, "expected_document": "P"}
        )
        assert "lint" not in out


# -- no false positive on what is shipped ---------------------------------------------------------


def _as_the_add_in_runs_it(path: Path) -> str:
    """A tool script behind the prelude of its host (``TypedToolCatalog`` prepends it); a prelude
    alone."""
    text = path.read_text(encoding="utf-8")
    if path.name.startswith("_"):
        return text
    prelude = (
        ROOT / "AutoCad" / "_common.py" if path.parent.name == "AutoCad" else ROOT / "_common.py"
    )
    return prelude.read_text(encoding="utf-8") + "\n" + text


def test_no_context_rule_fires_on_the_shipped_tool_scripts() -> None:
    """Every script under ``addin/src/Rift.Scripting/Tools``, as the add-in runs it, in the
    strictest context a script has (its own transactions, the names of a run). None is excepted."""
    scripts = SCRIPTS.all()
    assert len(scripts) > 250
    fired = []
    for path in scripts:
        for finding in lint(_as_the_add_in_runs_it(path), context="modify").findings:
            if finding.code in CONTEXT_CODES:
                fired.append((path.name, finding.code, finding.line, finding.message[:80]))
    assert fired == []


def test_the_family_tools_load_and_close_outside_the_body_transaction() -> None:
    """Why the rules exist: the tools themselves load after the body's transaction, and nest a
    family file inside it. Both forms are in the shipped scripts and neither is reported."""
    create = (SCRIPTS / "create_family.py").read_text(encoding="utf-8")
    assert create.index("with F.family_tx(") < create.index("exec(str(body), ns)")
    assert create.index("exec(str(body), ns)") < create.index("F.load(fdoc, doc")
    family = (SCRIPTS / "_family.py").read_text(encoding="utf-8")
    assert "fdoc.LoadFamily(path, " in family and "fdoc.LoadFamily(project, " in family
    load = (SCRIPTS / "load_family.py").read_text(encoding="utf-8")
    assert 'with tx("load_family"):' in load and "doc.LoadFamily(path, " in load


def test_no_context_rule_fires_on_the_scripts_of_the_selftest() -> None:
    probes = [selftest_tools.PROBE, "result = doc.Title", "import ctypes\n"]
    for script in probes:
        for context in ("query", "modify"):
            assert found(script, context) == [], script[:60]


def test_the_names_of_a_body_are_those_the_family_tools_give() -> None:
    """``BODY_NAMES`` mirrors the namespace the two scripts pass to ``exec``."""
    for name in ("create_family.py", "edit_family.py"):
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        start = text.index("ns = {")
        ns = text[start : text.index("}", start)]
        keys = {part.split('"')[1] for part in ns.split(",") if '"' in part}
        assert keys == set(lint_context.BODY_NAMES), name


def test_an_unknown_context_is_refused() -> None:
    with pytest.raises(ValueError):
        lint("x = 1\n", context="elsewhere")
    assert found("r = math.pi\n", None) == []  # without a context: the line rules only
