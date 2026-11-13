# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M7 plan tests (ADR-042, docs/plans/m7-coverage/03-conception.md § 5): every rvt-mcp tool has a
fate, every typed M7 tool has its arguments and its script, pagination and budgets are bounded,
files read by Revit are checked, Heimdall asks above a size and before reloading or unloading a
link, the server writes and reads its files, the seven prompts are served."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_mode import DOC, _client_in
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import mode as m
from rift_mcp.errors import RiftError
from rift_mcp.registry import EXCLUDED, PROMPTS, TOOLS
from rift_mcp.server import ClientPool, build_server
from rift_mcp.tools import files, typed
from rift_mcp.tools.operations import call_op

REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / "addin" / "src" / "Rift.Scripting" / "Tools"
M7 = [t for t in TOOLS if t.wave == "M7"]
M7_TYPED = [t for t in M7 if t.remote_op == f"tool:{t.name}"]


def _server(addin: FakeAddin) -> Any:
    return build_server(ClientPool(lambda _pid: _client(addin)))


# -- coverage


def test_every_rvtmcp_tool_has_a_fate() -> None:
    names = [
        line.strip()
        for line in (REPO / "server" / "tests" / "data" / "rvtmcp_tool_names.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert len(names) == 233
    cited = {o for t in TOOLS for o in t.origin} | {o for p in PROMPTS for o in p.origin}
    cited |= set(EXCLUDED)
    missing = [n for n in names if "rvt-mcp:" + n not in cited]
    assert missing == []


def test_the_m7_catalogue() -> None:
    assert len(M7) == 90
    assert sum(t.read_only for t in M7_TYPED) == 36
    assert sum(t.risk == "never_auto" for t in M7_TYPED) == 47
    # M8 (ADR-043) adds its fragments' tools after the 196 of M7.
    assert len([t for t in TOOLS if t.wave != "M8"]) == 196
    assert "pyrevit:place_family" not in EXCLUDED
    assert all(t.status == "implemented" for t in M7)


@pytest.mark.parametrize("spec", M7_TYPED, ids=lambda t: t.name)
def test_every_typed_m7_tool_has_args_and_a_script(spec: Any) -> None:
    assert spec.name in typed.ARGS
    script = SCRIPTS / f"{spec.name}.py"
    assert script.is_file()
    head = script.read_text(encoding="utf-8").split("\n", 1)[0].strip()
    assert head == ("# rift-tool: read" if spec.read_only else "# rift-tool: write")
    names = [a[0] for a in typed.ARGS[spec.name]]
    assert len(names) == len(set(names)), "duplicate argument"


async def test_writes_require_expected_document_and_reads_are_read_only() -> None:
    tools = {t.name: t for t in await _server(FakeAddin()).list_tools()}
    for spec in M7:
        t = tools[spec.name]
        assert t.annotations.readOnlyHint is spec.read_only, spec.name
        if spec.risk == "never_auto":
            assert "expected_document" in t.inputSchema["required"], spec.name
        if spec in M7_TYPED and spec.risk == "never_auto":
            assert t.inputSchema["properties"]["dry_run"]["default"] is True, spec.name
    assert tools["unload_link"].annotations.destructiveHint is True
    assert tools["transform_elements"].annotations.destructiveHint is True
    assert tools["create_wall"].annotations.destructiveHint is False


# -- bounds and paths


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({"offset": -1}, "offset"),
        ({"limit": 0}, "limit"),
        ({"limit": 5001}, "limit"),
        ({"budget_s": 116}, "budget_s"),
        ({"budget_s": 0}, "budget_s"),
    ],
)
async def test_pagination_and_budgets_are_refused_before_anything_is_sent(
    inputs: dict[str, Any], message: str
) -> None:
    addin = FakeAddin()
    with pytest.raises(RiftError) as exc:
        await typed.call_typed(_client(addin), "find_clashes", False, {**inputs, "timeout_s": 120})
    assert exc.value.code == "BAD_REQUEST"
    assert message in exc.value.message
    assert addin.calls == []


def test_older_tools_keep_their_own_limit() -> None:
    # export_schedule_csv reads get_schedule_data with a limit above a page.
    typed.check_bounds("get_schedule_data", {"limit": 100_000}, 120)


def test_files_read_by_revit_are_checked(tmp_path: Path) -> None:
    dwg = tmp_path / "plan.dwg"
    dwg.write_text("x")
    ok = typed.check_read_path(str(dwg), (".dwg", ".dxf"))
    assert ok == str(dwg)
    for bad in (
        "plan.dwg",
        "\\\\?\\C:\\plan.dwg",
        "file://server/plan.dwg",
        str(tmp_path / ".." / "plan.dwg"),
        str(tmp_path / "plan.rvt"),
        str(tmp_path / "missing.dwg"),
    ):
        with pytest.raises(RiftError):
            typed.check_read_path(bad, (".dwg", ".dxf"))


async def test_import_cad_sends_the_checked_path(tmp_path: Path) -> None:
    dwg = tmp_path / "plan.dxf"
    dwg.write_text("x")
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    run = {"outcome": "rolled_back", "reason": "dry_run", "changes": {"added": 1}}
    addin.answer(
        "tool", {"status": "ok", "result": {"tool": "import_cad", "result": {}, "run": run}}
    )
    await typed.call_typed(
        _client(addin), "import_cad", True, {"path": f' "{dwg}" ', "expected_document": "P"}
    )
    assert addin.calls[1]["args"]["inputs"]["path"] == str(dwg)


# -- Heimdall


def _dry_size(added: int) -> dict[str, Any]:
    run = {"outcome": "rolled_back", "reason": "dry_run", "changes": {"added": added}}
    return {"status": "ok", "result": {"tool": "create_room", "result": {}, "run": run}}


def _kept_size(added: int) -> dict[str, Any]:
    run = {"outcome": "committed", "reason": None, "changes": {"added": added}}
    return {"status": "ok", "result": {"tool": "create_room", "result": {}, "run": run}}


def _rooms(dry_run: bool) -> dict[str, Any]:
    inputs = {"level": "L0", "all_enclosed": True}
    return {"name": "create_room", "inputs": inputs, "dry_run": dry_run, "timeout_s": 60}


async def test_keeping_a_large_change_asks_in_heimdall() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _dry_size(1200), _kept_size(1200))
    client = _client_in(addin, m.HEIMDALL)
    await client.call("tool", _rooms(True), expected_document=DOC)
    with pytest.raises(RiftError) as ask:
        await client.call("tool", _rooms(False), expected_document=DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert "1200" in ask.value.message
    assert client.modes.confirm(ask.value.details["token"])["confirmed"] is True
    out = await client.call("tool", _rooms(False), expected_document=DOC)
    assert out["result"]["run"]["outcome"] == "committed"


@pytest.mark.parametrize(("mode", "added"), [(m.HEIMDALL, 10), (m.LOKI, 5000)])
async def test_a_small_change_or_loki_keeps_without_asking(mode: str, added: int) -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    if mode == m.HEIMDALL:
        addin.answer("tool", _dry_size(added), _kept_size(added))
    else:
        addin.answer("tool", _kept_size(added))
    client = _client_in(addin, mode)
    if mode == m.HEIMDALL:
        await client.call("tool", _rooms(True), expected_document=DOC)
    out = await client.call("tool", _rooms(False), expected_document=DOC)
    assert out["result"]["run"]["outcome"] == "committed"


def test_large_change_counts_totals_and_maps() -> None:
    assert m.large_change({"added": 600, "modified": 500}) == 1100
    assert m.large_change({"added": {"Rooms": 900, "Tags": 300}}) == 1200
    assert m.large_change({"added": 1000}) is None
    assert m.large_change(None) is None


@pytest.mark.parametrize("op", ["link.reload", "link.unload"])
async def test_reloading_or_unloading_a_link_asks_in_heimdall_not_in_loki(op: str) -> None:
    args = {"name": op, "inputs": {"link": "Structure"}, "timeout_s": 60}
    for mode, code in ((m.HEIMDALL, "CONFIRM_IN_CHAT"), (m.LOKI, None)):
        addin = FakeAddin()
        addin.answer("lease", LEASE_OK)
        addin.answer("tool", {"status": "ok", "result": {"outcome": "unloaded"}})
        client = _client_in(addin, mode)
        if code:
            with pytest.raises(RiftError) as exc:
                await client.call("tool", args, expected_document=DOC)
            assert exc.value.code == code
        else:
            out = await client.call("tool", args, expected_document=DOC)
            assert out["result"]["outcome"] == "unloaded"


async def test_link_operations_name_their_document_and_check_the_path(tmp_path: Path) -> None:
    with pytest.raises(RiftError) as exc:
        await call_op(_client(FakeAddin()), "unload_link", {"link": "S"})
    assert exc.value.code == "EXPECTED_DOCUMENT_REQUIRED"
    with pytest.raises(RiftError) as bad:
        await call_op(
            _client(FakeAddin()),
            "link_model",
            {"path": str(tmp_path / "x.dwg"), "expected_document": "P"},
        )
    assert bad.value.code == "BAD_REQUEST"


# -- files written and read by the server


def _typed_answer(name: str, result: Any) -> dict[str, Any]:
    return {"status": "ok", "result": {"tool": name, "result": result, "run": {"outcome": "ok"}}}


async def test_export_elements_csv_writes_the_rows_read(tmp_path: Path) -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    page = {
        "total": 2,
        "truncated": False,
        "next_offset": None,
        "elements": [{"id": 2, "name": "B", "category": "Walls"}, {"id": 1, "name": "A"}],
    }
    params = [
        {"id": 1, "instance": [{"name": "Mark", "value": "M1"}]},
        {
            "id": 2,
            "instance": [{"name": "Mark", "value": "M2"}],
            "type": [{"name": "W", "display": "200 mm"}],
        },
    ]
    addin.answer(
        "tool",
        _typed_answer("find_elements", page),
        _typed_answer("get_element_parameters", params),
    )
    out = await files.export_elements_csv(
        _client(addin), category="Walls", folder=str(tmp_path), expected_document="P"
    )
    text = Path(out["path"]).read_text(encoding="utf-8-sig")
    assert text.splitlines()[0] == "id,name,category,type_id,Mark,Type: W"
    assert "2,B,Walls,,M2,200 mm" in text
    assert out["elements"] == 2 and out["model_changed"] is False
    with pytest.raises(RiftError) as exists:
        await files.export_elements_csv(_client(addin), category="Walls", folder=str(tmp_path))
    assert exists.value.code == "FILE_EXISTS"
    with pytest.raises(RiftError):
        await files.export_elements_csv(_client(addin), category="Walls", folder="relative")


async def test_export_shared_parameters_writes_revits_format(tmp_path: Path) -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    page = {
        "parameters": [
            {"name": "Fire rating", "guid": "11111111-2222-3333-4444-555555555555"},
            {"name": "No guid"},
        ],
        "truncated": False,
    }
    addin.answer("tool", _typed_answer("list_shared_parameters", page))
    out = await files.export_shared_parameters(_client(addin), folder=str(tmp_path))
    text = Path(out["path"]).read_text(encoding="utf-16")
    assert text.startswith("# This is a Revit shared parameter file.")
    assert "GROUP\t1\tExported" in text
    assert "PARAM\t11111111-2222-3333-4444-555555555555\tFire rating\t" in text
    assert out["parameters"] == 1


def test_list_recent_documents_reads_revit_ini(tmp_path: Path) -> None:
    ini = tmp_path / "Autodesk Revit 2026" / "Revit.ini"
    ini.parent.mkdir()
    model = tmp_path / "a.rvt"
    model.write_text("x")
    ini.write_text(
        f"[Recent File List]\nFile2={tmp_path / 'gone.rvt'}\nFile1={model}\n", encoding="utf-16"
    )
    out = files.list_recent_documents(10, [ini])
    assert [d["path"] for d in out["documents"]] == [str(model), str(tmp_path / "gone.rvt")]
    assert out["documents"][0]["exists"] is True and out["documents"][1]["exists"] is False
    assert out["documents"][0]["revit"] == "2026"


# -- prompts


async def test_the_seven_m7_prompts_are_served_and_name_their_tools() -> None:
    server = _server(FakeAddin())
    served = {p.name for p in await server.list_prompts()}
    m7 = {p.name for p in PROMPTS if p.wave == "M7"}
    assert len(m7) == 7 and m7 <= served
    text = (await server.get_prompt("clash_review", {"scope": "Walls"})).messages[0].content.text
    assert "find_clashes" in text and "Walls" in text
    cleanup = (await server.get_prompt("view_cleanup", {})).messages[0].content.text
    assert "delete_elements only on the ids the user named" in cleanup


# -- lint


@pytest.mark.parametrize(
    ("script", "code", "loki"),
    [
        ("doc.PublishCoordinates(x)\n", "E015", False),
        ("link_type.Reload()\n", "E016", False),
        ("WorksharingUtils.CheckoutElements(doc, ids)\n", "E017", False),
        ("doc.Import(path, options, view)\n", "E018", True),
        ("doc.Export(folder, name, ids, options)\n", "W011", True),
        ("doc.Create.NewRooms2(level)\n", "W007", True),
        ("ri = ReferenceIntersector(f)\n", "W008", True),
        ("Reference.ParseFromStableRepresentation(doc, s)\n", "W009", True),
        ("scope = AppearanceAssetEditScope(doc)\n", "W010", True),
    ],
)
def test_the_m7_lint_rules(script: str, code: str, loki: bool) -> None:
    from rift_mcp.lint import lint

    assert code in [f.code for f in lint(script).findings]
    # Rules that only double the add-in's script policy fall in Loki, like E012.
    assert (code in [f.code for f in lint(script, unrestricted=True).findings]) is loki


# -- toolsets


async def test_toolsets_narrow_the_typed_tools_and_keep_the_session_ones() -> None:
    all_tools = {t.name for t in await _server(FakeAddin()).list_tools()}
    server = build_server(ClientPool(lambda _pid: _client(FakeAddin())), frozenset({"model"}))
    narrow = {t.name for t in await server.list_tools()}
    assert len(all_tools) == len([t for t in TOOLS if t.status == "implemented"])
    assert len([t for t in TOOLS if t.status == "implemented" and t.wave != "M8"]) == 196
    assert {
        "create_wall",
        "transform_elements",
        "get_context",
        "run_modify",
        "choose_mode",
    } <= narrow
    assert "create_mep_segment" not in narrow and "list_sheets" not in narrow
