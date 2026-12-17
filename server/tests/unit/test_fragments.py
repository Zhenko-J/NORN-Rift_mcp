# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 socle tests (ADR-043, docs/dev/plans/m8-everything/02-architecture.md): every fragment is
found, well formed and complete (arguments and a script, an operation served by a C# handler, or a
handler on the server), its tools pass the registry's rules and are served with the right
annotations, its plan files exist; and the mechanism itself (loader, served tools, prompts,
operations, selftest checks, lint rules) works on a synthetic fragment.

Domain tests live in ``test_domain_<domain>.py``; this file walks every fragment and is never edited
to add a tool."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import fragment as fr
from rift_mcp import lint, mode, registry, selftest
from rift_mcp.errors import RiftError
from rift_mcp.registry import FRAGMENTS, TOOLS
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import operations, served, typed

REPO = Path(__file__).resolve().parents[3]
from scripts_dir import SCRIPTS  # noqa: E402

ADDIN = REPO / "addin" / "src"
PLAN = REPO / "docs" / "dev" / "plans" / "m8-everything"
M8 = [t for f in FRAGMENTS for t in f.tools]
TYPED = [t for f in FRAGMENTS for t in f.typed]
OPS = [(f, n, o) for f in FRAGMENTS for n, o in f.ops.items()]


def _server(addin: FakeAddin) -> Any:
    return build_server(ClientPool(lambda _pid: _client(addin)))


def _script(name: str) -> Path:
    return (
        SCRIPTS / "AutoCad" / f"{name}.py" if name.startswith("acad_") else SCRIPTS / f"{name}.py"
    )


# -- every fragment


def test_fragments_are_found_in_name_order_and_well_formed() -> None:
    assert [f.domain for f in FRAGMENTS] == sorted(f.domain for f in FRAGMENTS)
    assert "core" in [f.domain for f in FRAGMENTS]
    assert fr.fragment_problems(FRAGMENTS) == []
    registry.validate()
    registry.validate_surfaces()
    assert registry.CURRENT_WAVE == "M8"
    assert all(t.wave == "M8" and t in TOOLS for t in M8)


def test_a_fragment_module_imports_only_the_fragment_module() -> None:
    """ADR-043 import rule: the registry loads the fragments while it is imported, so a fragment
    that imported it (or typed, mode, lint...) at its top would see it half built."""
    domains = [f.domain for f in FRAGMENTS]
    code = textwrap.dedent(
        f"""
        import importlib, sys
        for d in {domains!r}:
            importlib.import_module("rift_mcp.domains." + d)
        heavy = ("rift_mcp.registry", "rift_mcp.tools.typed", "rift_mcp.mode",
                 "rift_mcp.lint", "rift_mcp.server", "rift_mcp.client")
        heavy = [m for m in heavy if m in sys.modules]
        print(heavy)
        """
    )
    out = subprocess.run(  # noqa: S603 - the test's own interpreter
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]", out.stdout + out.stderr


@pytest.mark.parametrize("spec", TYPED, ids=lambda t: t.name)
def test_every_typed_tool_has_its_arguments_and_its_script(spec: Any) -> None:
    owner = next(f for f in FRAGMENTS if spec in f.tools)
    assert spec.name in typed.ARGS and spec.name in typed.PAGED
    script = _script(spec.name)
    assert script.is_file(), f"create {script.relative_to(REPO).as_posix()}"
    head = script.read_text(encoding="utf-8").split("\n", 1)[0].strip()
    if spec.read_only:
        assert head == "# rift-tool: read"
    elif spec.name in owner.deletes:
        assert head == "# rift-tool: write deletes"
    else:
        assert head in ("# rift-tool: write", "# rift-tool: write agent")


@pytest.mark.parametrize(("frag", "name", "op"), OPS, ids=lambda x: getattr(x, "op", "") or "")
def test_every_operation_is_routed_to_a_csharp_handler(frag: Any, name: str, op: Any) -> None:
    assert operations.OPS[name][0] == op.op
    prefix = op.op.split(".", 1)[0] + "."
    handlers = [p for p in ADDIN.rglob("*.cs") if f'"{prefix}"' in p.read_text(encoding="utf-8")]
    assert handlers, f'no IToolHandler with Prefix "{prefix}" under addin/src'
    if op.changes != "none":
        assert op.op in mode.DOCUMENT_CHANGES
    if op.changes == "agreement":
        assert op.op in mode.DOCUMENT_AGREEMENT


async def test_every_fragment_tool_is_served_with_its_annotations() -> None:
    tools = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    for spec in M8:
        if spec.status != "implemented":
            continue
        t = tools[spec.name]
        assert t.annotations.readOnlyHint is spec.read_only, spec.name
        assert t.annotations.destructiveHint is spec.destructive, spec.name
        if spec in TYPED and spec.risk == "never_auto":
            assert "expected_document" in t.inputSchema["required"], spec.name
            assert t.inputSchema["properties"]["dry_run"]["default"] is True, spec.name
    prompts = {p.name for p in await _server(FakeAddin()).list_prompts()}
    assert {p.spec.name for f in FRAGMENTS for p in f.prompts} <= prompts


def test_side_lists_take_in_every_fragment() -> None:
    for f in FRAGMENTS:
        assert f.deletes <= typed.DELETES and f.deletes <= mode.DELETES
        assert f.overwriting <= registry.OVERWRITING_WRITES
        assert f.change_ops <= mode.DOCUMENT_CHANGES
        assert set(f.excluded) <= set(registry.EXCLUDED)
        assert not f.lifts & set(registry.EXCLUDED)
        assert {r[0] for r in f.lint_rules} <= {r[0] for r in lint.RULES}
        assert f.guard_rules <= lint.GUARD_RULES
        for t in f.typed:
            if t.risk == "auto":
                assert t.remote_op in registry.FIXED_READ_OPS


def test_every_fragment_has_its_test_file_and_its_plan_notes() -> None:
    for f in FRAGMENTS:
        test_file = REPO / "server" / "tests" / "unit" / f"test_domain_{f.domain}.py"
        assert test_file.is_file(), f.domain
        assert (PLAN / "acceptance" / f"{f.domain}.md").is_file(), f.domain
        assert (PLAN / "changelog" / f"{f.domain}.md").is_file(), f.domain


def test_the_pamphlet_lists_every_fragment_tool() -> None:
    doc = json.loads((REPO / "docs" / "pamphlet" / "tools.json").read_text(encoding="utf-8"))
    listed = {t["name"]: t for t in doc["tools"]}
    for spec in M8:
        assert listed[spec.name]["wave"] == "M8", "run: rift-mcp tools --format json --write"


async def test_a_page_of_a_fragment_tool_is_bounded_before_anything_is_sent() -> None:
    paged = [t.name for t in TYPED if any(a[0] == "limit" for a in typed.ARGS[t.name])]
    for name in paged:
        addin = FakeAddin()
        with pytest.raises(RiftError) as exc:
            await typed.call_typed(_client(addin), name, False, {"limit": 5001})
        assert exc.value.code == "BAD_REQUEST" and addin.calls == []


# -- the mechanism, on a synthetic fragment


def _write_package(root: Path, name: str, modules: dict[str, str]) -> str:
    pkg = root / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for module, text in modules.items():
        (pkg / f"{module}.py").write_text(textwrap.dedent(text), encoding="utf-8")
    return name


_GOOD = """
from rift_mcp.fragment import Fragment, read
FRAGMENT = Fragment(domain="{d}", title="t", tools=(read("{d}_tool", "x", "d."),),
                    args={{"{d}_tool": []}})
"""


def test_the_loader_sorts_skips_helpers_and_refuses_a_module_without_fragment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(tmp_path))
    good = _write_package(
        tmp_path,
        "m8_fake_good",
        {
            "zeta": _GOOD.format(d="zeta"),
            "alpha": _GOOD.format(d="alpha"),
            "_shared": "VALUE = 1\n",
        },
    )
    assert [f.domain for f in fr.load_fragments(good)] == ["alpha", "zeta"]
    missing = _write_package(tmp_path, "m8_fake_missing", {"beta": "X = 1\n"})
    with pytest.raises(fr.FragmentError, match="define FRAGMENT"):
        fr.load_fragments(missing)
    renamed = _write_package(tmp_path, "m8_fake_renamed", {"gamma": _GOOD.format(d="delta")})
    with pytest.raises(fr.FragmentError, match="not the module name"):
        fr.load_fragments(renamed)


@pytest.mark.parametrize(
    ("fragment", "message"),
    [
        (fr.Fragment("x", "t", tools=(fr.read("x_read", "s", "d."),)), "needs its arguments"),
        (
            fr.Fragment("x", "t", tools=(fr.operation("x_op", "s", "d.", "x.op"),)),
            "needs its Op",
        ),
        (fr.Fragment("x", "t", tools=(fr.served("x_srv", "s", "d."),)), "needs its handler"),
        (
            fr.Fragment(
                "x",
                "t",
                tools=(fr.write("x_write", "s", "d."),),
                args={"x_write": [("dry_run", bool, True, "no")]},
            ),
            "added by the server",
        ),
        (
            fr.Fragment(
                "x",
                "t",
                tools=(fr.write("x_write", "s", "d."),),
                args={"x_write": []},
                deletes=frozenset({"x_write"}),
            ),
            "deletes=True",
        ),
        (
            fr.Fragment(
                "x",
                "t",
                tools=(fr.operation("x_op", "s", "d.", "x.op"),),
                ops={"x_op": fr.Op("x.op", changes="kept")},
            ),
            "never_auto, document required",
        ),
        (
            fr.Fragment("x", "t", lint_rules=(("E900", "warning", re.compile("a"), "m"),)),
            "E### error",
        ),
        (fr.Fragment("x", "t", prompts=(fr.prompt("x_p", "d.", "{other}"),)), "template"),
        (fr.Fragment("X-y", "t"), "lower_snake_case"),
    ],
)
def test_fragment_rules(fragment: fr.Fragment, message: str) -> None:
    problems = fr.fragment_problems((fragment,))
    assert any(message in p for p in problems), problems


def test_two_fragments_cannot_share_an_operation_or_a_lint_code() -> None:
    rule = ("E901", "error", re.compile("a"), "m")
    a = fr.Fragment("a", "t", lint_rules=(rule,))
    b = fr.Fragment("b", "t", lint_rules=(rule,))
    assert any("also a's" in p for p in fr.fragment_problems((a, b)))


def _synthetic() -> fr.Fragment:
    async def size(client: Any, *, path: str) -> dict[str, Any]:
        out = await typed.call_typed(client, "list_scope_boxes", False, {"limit": 1})
        return {"ok": True, "path": path, "boxes": out["result"]["total"]}

    def offline(*, words: list[str]) -> dict[str, Any]:
        if not words:
            raise ValueError("no words")
        return {"ok": True, "count": len(words)}

    return fr.Fragment(
        "synthetic",
        "a fragment that exists only in this test",
        tools=(
            fr.served("syn_size", "documents", "d."),
            fr.served("syn_offline", "documents", "d."),
        ),
        served={
            "syn_size": fr.Served(size, [("path", str, fr.REQUIRED, "a path")]),
            "syn_offline": fr.Served(offline, [("words", list[str], fr.REQUIRED, "w")], False),
        },
        prompts=(fr.prompt("syn_prompt", "d.", "Do it for {scope}; keep {{braces}}."),),
    )


async def test_served_tools_and_prompts_of_a_fragment_reach_the_mcp_surface(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    syn = _synthetic()
    assert fr.fragment_problems((syn,)) == []
    monkeypatch.setattr("rift_mcp.server.FRAGMENTS", (*FRAGMENTS, syn))
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    page = {"scope_boxes": [], "total": 3, "next_offset": None}
    addin.answer(
        "tool",
        {"status": "ok", "result": {"tool": "list_scope_boxes", "result": page, "run": {}}},
    )
    server = _server(addin)
    tools = {t.name: t for t in await server.list_tools()}
    assert tools["syn_size"].inputSchema["required"] == ["path"]
    assert "pid" in tools["syn_size"].inputSchema["properties"]
    assert "pid" not in tools["syn_offline"].inputSchema["properties"]
    result = await server.call_tool("syn_size", {"path": "a"})
    content = json.loads(result[0].text if isinstance(result, list) else result[0][0].text)
    assert content == {"ok": True, "path": "a", "boxes": 3}
    refused = await server.call_tool("syn_offline", {"words": []})
    text = refused[0].text if isinstance(refused, list) else refused[0][0].text
    assert json.loads(text)["error"]["code"] == "BAD_REQUEST"
    message = (await server.get_prompt("syn_prompt", {"scope": "walls"})).messages[0]
    assert message.content.text == "Do it for walls; keep {braces}."


async def test_a_served_tool_maps_errors_to_answers() -> None:
    def broken() -> dict[str, Any]:
        raise OSError("disk full")

    async def guarded(pid: Any, call: Any, hosts: Any) -> dict[str, Any]:
        raise AssertionError("not called for a tool that does not talk to Revit")

    tool = served.make_tool("x", fr.Served(broken, [], revit=False), guarded)
    assert (await tool())["error"]["code"] == "WRITE_FAILED"


async def test_a_served_tool_may_answer_an_image(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp.server.fastmcp import Image

    def picture(*, view: str) -> Any:
        return Image(data=b"PNG fake", format="png")

    syn = fr.Fragment(
        "pictures",
        "t",
        tools=(fr.served("syn_picture", "views", "d.", read_only=False),),
        served={
            "syn_picture": fr.Served(
                picture, [("view", str, fr.REQUIRED, "view")], revit=False, content=True
            )
        },
    )
    assert fr.fragment_problems((syn,)) == []
    monkeypatch.setattr("rift_mcp.server.FRAGMENTS", (*FRAGMENTS, syn))
    result = await _server(FakeAddin()).call_tool("syn_picture", {"view": "A"})
    items = result if isinstance(result, list) else result[0]
    assert items[0].type == "image" and items[0].mimeType == "image/png"


async def test_an_operation_of_a_fragment_names_its_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(
        operations.OPS, "syn_snapshot", ("snapshot.take", [("label", str, None, "l")], 60)
    )
    monkeypatch.setattr(
        operations, "DOCUMENT_REQUIRED", operations.DOCUMENT_REQUIRED | {"syn_snapshot"}
    )
    params = operations.signature("syn_snapshot").parameters
    assert params["expected_document"].default is params["expected_document"].empty
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await operations.call_op(_client(addin), "syn_snapshot", {"label": "a"})
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED" and addin.calls == []
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", {"status": "ok", "result": {"id": "s1"}})
    out = await operations.call_op(
        _client(addin), "syn_snapshot", {"label": "a", "expected_document": "P"}
    )
    assert out["result"] == {"id": "s1"}
    assert addin.calls[1]["args"] == {
        "name": "snapshot.take",
        "timeout_s": 60,
        "inputs": {"label": "a"},
    }


async def test_fragment_selftest_checks_run_skip_and_fail() -> None:
    async def ok(ctx: fr.SelftestContext) -> str:
        return f"read {ctx.title}"

    async def broken(ctx: fr.SelftestContext) -> str:
        raise AssertionError("wrong page")

    async def skipped(ctx: fr.SelftestContext) -> str:
        raise fr.SkipCheck("needs a link")

    syn = fr.Fragment(
        "syn",
        "t",
        selftest=(
            fr.SelftestCheck("reads", ok),
            fr.SelftestCheck("dry_run", ok, writes=True),
            fr.SelftestCheck("broken", broken),
            fr.SelftestCheck("skipped", skipped),
        ),
    )
    report = selftest.Report()
    ctx = fr.SelftestContext(None, "PLAN", "1200", sandbox=True, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, syn)
    status = {c.name: (c.status, c.detail) for c in report.checks}
    assert status["syn.reads"] == ("ok", "read PLAN")
    assert status["syn.dry_run"][0] == "skipped"
    assert status["syn.broken"] == ("failed", "AssertionError: wrong page")
    assert status["syn.skipped"] == ("skipped", "needs a link")
    written = selftest.Report()
    ctx.write = True
    await selftest.run_fragment_checks(written, ctx, syn)
    assert {c.name: c.status for c in written.checks}["syn.dry_run"] == "ok"
