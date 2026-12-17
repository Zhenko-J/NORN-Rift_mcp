# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``know`` (ADR-043): describe_api, the W040 lint, import_parameters (CSV and XLSX
read here, one typed write), find_elements_by_key, toolsets switched during a session and
describe_tool. The generic checks (arguments, script, annotations, plan notes) are in
test_fragments.py."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import cli, selftest
from rift_mcp import fragment as fr
from rift_mcp.domains import _know_import as imp
from rift_mcp.domains import _know_lint as kl
from rift_mcp.domains import _know_read_many as rm
from rift_mcp.domains import _know_tables as tables
from rift_mcp.domains import _know_toolsets as ts
from rift_mcp.domains import know
from rift_mcp.errors import RiftError
from rift_mcp.lint import lint
from rift_mcp.registry import FIXED_READ_OPS, TOOLS, get
from rift_mcp.server import ALWAYS_SERVED, ClientPool, build_server
from rift_mcp.tools import operations, typed


def _server(addin: FakeAddin | None = None, **kwargs: Any) -> Any:
    return build_server(ClientPool(lambda _pid: _client(addin or FakeAddin())), **kwargs)


def _tool_answer(name: str, result: Any, run: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"status": "ok", "result": {"tool": name, "result": result, "run": run or {}}}


def _json(result: Any) -> dict[str, Any]:
    first = result[0] if isinstance(result, list) else result[0][0]
    return json.loads(first.text)


# -- describe_api ---------------------------------------------------------------------------------


def test_describe_api_is_a_fixed_read_operation_without_a_document() -> None:
    spec = get("describe_api")
    assert (spec.wave, spec.risk, spec.read_only, spec.toolset) == ("M8", "auto", True, "code")
    assert spec.remote_op == "tool:api.describe" and spec.remote_op in FIXED_READ_OPS
    assert operations.OPS["describe_api"][0] == "api.describe"
    assert "describe_api" not in operations.DOCUMENT_REQUIRED
    assert "describe_api" not in operations.DOCUMENT_OPTIONAL


async def test_describe_api_sends_its_inputs_and_returns_the_answer() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    answer = {"found": True, "match": "member", "members": [{"name": "Create", "static": True}]}
    addin.answer("tool", {"status": "ok", "result": answer})
    out = await operations.call_op(
        _client(addin), "describe_api", {"name": "Wall.Create", "limit": 20, "member_like": None}
    )
    sent = addin.calls[1]["args"]
    assert sent["name"] == "api.describe"
    assert sent["inputs"] == {"name": "Wall.Create", "limit": 20}
    assert out["result"] == answer


async def test_describe_api_schema_as_served() -> None:
    tool = {t.name: t for t in await _server().list_tools()}["describe_api"]
    props = tool.inputSchema["properties"]
    assert tool.inputSchema["required"] == ["name"]
    assert props["limit"]["default"] == 100 and props["inherited"]["default"] is True
    assert "expected_document" not in props
    assert tool.annotations.readOnlyHint is True


def test_the_csharp_handler_serves_api_describe() -> None:
    repo = Path(__file__).resolve().parents[3]
    source = (repo / "addin" / "src" / "Rift.Revit" / "Ops" / "DescribeApiOp.cs").read_text(
        encoding="utf-8"
    )
    assert "[DiscoveredToolHandler]" in source and '"api."' in source
    assert "MayWrite(string name, RequestEnvelope request) => false" in source


# -- lint W040 ------------------------------------------------------------------------------------


def test_the_api_index_is_shipped_with_the_server() -> None:
    idx = kl.index()
    assert "26." in kl.source()
    assert "Linear" in idx["DimensionStyleType"] and "Aligned" not in idx["DimensionStyleType"]
    assert "Millimeters" in idx["UnitTypeId"]
    assert "OST_Walls" in idx["BuiltInCategory"]
    assert "Wall" not in idx  # inherits from Element: not complete alone, never indexed


@pytest.mark.parametrize(
    ("line", "warns"),
    [
        ("d = DimensionStyleType.Aligned", True),
        ("d = DimensionStyleType.Linear", False),
        ("u = UnitTypeId.Millimeter", True),
        ("u = UnitTypeId.Millimeters", False),
        ("p = el.get_Parameter(BuiltInParameter.WALL_HEIGHT)", True),
        ("p = el.get_Parameter(BuiltInParameter.WALL_USER_HEIGHT_PARAM)", False),
        ("c = BuiltInCategory.OST_Walls.ToString()", False),
        ("i = ElementId.InvalidElementId", False),
        ("n = DimensionStyleType.__name__", False),
        ("v = list(DimensionStyleType.GetValues(DimensionStyleType))", False),
        ("x = obj.DimensionStyleType.Whatever", False),
        ("x = MyDimensionStyleType.Whatever", False),
        ("x = Wall.Anything", False),
        ("# DimensionStyleType.Aligned in a comment", False),
    ],
)
def test_w040_warns_on_a_member_the_api_does_not_have(line: str, warns: bool) -> None:
    codes = [f.code for f in lint(line).findings]
    assert ("W040" in codes) is warns, codes
    # A warning: run_modify still runs, and Loki keeps it (an API name is not a guard).
    assert ("W040" in [f.code for f in lint(line, unrestricted=True).findings]) is warns


def test_the_pattern_is_built_from_any_index() -> None:
    pat = kl.pattern({"Colour": frozenset({"Red", "Green"})})
    assert pat.search("c = Colour.Blue") and not pat.search("c = Colour.Red")
    assert pat.search("c = Colour.Redder")  # a longer name is not a known one
    assert kl.pattern({}).search("anything.at.all") is None
    assert know.FRAGMENT.lint_rules[0][0] == "W040"


# -- tables -----------------------------------------------------------------------------------


def _xlsx(path: Path, rows: list[list[Any]], sheet: str = "Data", extra: str = "") -> Path:
    shared: list[str] = []
    xml_rows = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = chr(65 + c) + str(r)
            if value is None:
                continue
            if isinstance(value, bool):
                cells.append(f'<c r="{ref}" t="b"><v>{int(value)}</v></c>')
            elif isinstance(value, int | float):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            elif value.startswith("inline:"):
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{value[7:]}</t></is></c>')
            else:
                shared.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
            f'<sheet name="Other" sheetId="1" r:id="rId1"/>'
            f'<sheet name="{sheet}" sheetId="2" r:id="rId2"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>',
        )
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f'{extra}<worksheet xmlns="{main}"><sheetData><row r="1"><c r="A1" t="inlineStr">'
            "<is><t>other</t></is></c></row></sheetData></worksheet>",
        )
        z.writestr(
            "xl/worksheets/sheet2.xml",
            f'<worksheet xmlns="{main}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>',
        )
        z.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{main}">' + "".join(f"<si><t>{s}</t></si>" for s in shared) + "</sst>",
        )
    return path


def test_csv_is_read_with_its_delimiter_and_encoding(tmp_path: Path) -> None:
    p = tmp_path / "a.csv"
    p.write_text("id;Comments;Mark\n1;éa;M1\n\n2;;M2\n", encoding="utf-8-sig")
    header, rows = tables.read_table(p)
    assert header == ["id", "Comments", "Mark"]
    assert rows == [["1", "éa", "M1"], ["2", "", "M2"]]
    q = tmp_path / "b.csv"
    q.write_text('id,Comments\n1,"a, b"\n', encoding="utf-16")
    assert tables.read_table(q)[1] == [["1", "a, b"]]
    with pytest.raises(tables.TableError):
        tables.read_table(q, sheet="x")


def test_xlsx_is_read_with_the_standard_library(tmp_path: Path) -> None:
    p = _xlsx(
        tmp_path / "a.xlsx",
        [
            ["id", "Comments", "Width", "Flag"],
            [101, "inline:hello", 3000.0, True],
            [102, None, 0.1],
        ],
    )
    header, rows = tables.read_table(p, "data")
    assert header == ["id", "Comments", "Width", "Flag"]
    assert rows == [["101", "hello", "3000", "TRUE"], ["102", "", "0.1", ""]]
    assert tables.read_table(p)[0] == ["other"]  # the first sheet by default
    with pytest.raises(tables.TableError, match="no sheet"):
        tables.read_table(p, "nope")


def test_hostile_or_broken_files_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bomb = _xlsx(tmp_path / "e.xlsx", [["id"]], extra='<!DOCTYPE x [<!ENTITY a "aaa">]>')
    with pytest.raises(tables.TableError, match="DOCTYPE"):
        tables.read_table(bomb)
    notzip = tmp_path / "n.xlsx"
    notzip.write_bytes(b"plain text")
    with pytest.raises(tables.TableError, match="not an .xlsx"):
        tables.read_table(notzip)
    big = tmp_path / "big.csv"
    big.write_text("id\n1\n")
    monkeypatch.setattr(tables, "MAX_FILE_BYTES", 2)
    with pytest.raises(tables.TableError, match="at most"):
        tables.read_table(big)


# -- import_parameters ----------------------------------------------------------------------------


def _param(name: str, storage: str, value: Any, display: Any = None, **kw: Any) -> dict[str, Any]:
    return {"name": name, "storage": storage, "value": value, "display": display, **kw}


STATE = [
    {
        "id": 11,
        "type_id": 900,
        "instance": [
            _param("Comments", "String", "old"),
            _param("Mark", "String", "M1"),
            _param("Unconnected Height", "Double", 3000.0, "3000", unit="mm"),
            _param("Area", "Double", 12.5, "12.50 m²", read_only=True),
            _param("Base Constraint", "ElementId", 31, "Level 1", value_name="Level 1"),
            _param("Room Bounding", "Integer", 1, "Yes"),
        ],
        "type": [_param("Type Mark", "String", "T1")],
    },
    {
        "id": 12,
        "type_id": 900,
        "instance": [
            _param("Comments", "String", "same"),
            _param("Mark", "String", "M2"),
            _param("Unconnected Height", "Double", 2500.0, "2500", unit="mm"),
            _param("Area", "Double", 10.0, "10.00 m²", read_only=True),
            _param("Base Constraint", "ElementId", 31, "Level 1", value_name="Level 1"),
            _param("Room Bounding", "Integer", 0, "No"),
        ],
        "type": [_param("Type Mark", "String", "T1")],
    },
]


def _import_addin(matches: list[dict[str, Any]], write: dict[str, Any] | None = None) -> FakeAddin:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    found = {"matches": matches, "found": 0, "ambiguous": 0, "missing": 0}
    answers = [
        _tool_answer("find_elements_by_key", found),
        _tool_answer("get_element_parameters", STATE),
    ]
    if write is not None:
        answers.append(write)
    addin.answer("tool", *answers)
    return addin


MATCHES = [
    {"key": "11", "ids": [11], "type_id": 900},
    {"key": "12", "ids": [12], "type_id": 900},
    {"key": "13", "ids": []},
]


def _receipt(dry_run: bool) -> dict[str, Any]:
    run = {
        "outcome": "rolled_back" if dry_run else "committed",
        "reason": "dry_run" if dry_run else None,
        "dry_run": dry_run,
        "history_id": "h1",
        "changes": {"modified": {"Walls": 2}},
    }
    return _tool_answer("set_element_parameters", {"set": []}, run)


async def test_import_checks_every_cell_and_sends_one_typed_write(tmp_path: Path) -> None:
    p = tmp_path / "walls.csv"
    p.write_text(
        "id,name,category,type_id,Comments,Unconnected Height,Area,Base Constraint,"
        "Room Bounding,Type: Type Mark\n"
        "11,W,Walls,900,new,3200,99,Level 1,No,T2\n"
        "12,W,Walls,900,same,2500,10.00 m²,abc,maybe,T3\n"
        "13,W,Walls,900,x,1,1,1,1,1\n",
        encoding="utf-8",
    )
    addin = _import_addin(MATCHES, _receipt(True))
    out = await imp.import_parameters(_client(addin), path=str(p), expected_document="PROJECT.rvt")
    find, read_, write = (c["args"] for c in addin.calls[1:])
    assert find["name"] == "find_elements_by_key"
    assert find["inputs"]["keys"] == ["11", "12", "13"] and find["inputs"]["by"] == "id"
    assert read_["inputs"]["element_ids"] == [11, 12] and read_["inputs"]["include_type"] is True
    assert write["name"] == "set_element_parameters" and write["dry_run"] is True
    assert write["inputs"]["items"] == [
        {"id": 11, "parameter": "Comments", "value": "new"},
        {"id": 11, "parameter": "Unconnected Height", "value": "3200"},
        {"id": 11, "parameter": "Room Bounding", "value": False},
        {"id": 900, "parameter": "Type Mark", "value": "T2"},
    ]
    rows = {r["row"]: r for r in out["details"]}
    assert rows[1]["status"] == "to_apply"
    cells = {c["column"]: c["status"] for c in rows[1]["cells"]}
    assert cells["Area"] == "read_only" and cells["Base Constraint"] == "unchanged"
    second = {c["column"]: c for c in rows[2]["cells"]}
    assert second["Base Constraint"]["status"] == "wrong_unit_or_type"
    assert second["Room Bounding"]["status"] == "wrong_unit_or_type"
    assert second["Type: Type Mark"]["status"] == "conflict"
    assert rows[2]["status"] == "wrong_unit_or_type"
    assert rows[3]["status"] == "not_found"
    assert out["summary"] == {"to_apply": 1, "wrong_unit_or_type": 1, "not_found": 1}
    assert out["cells_sent"] == 4 and out["model_changed"] is False
    assert out["outcome"] == "rolled_back" and out["history_id"] == "h1"
    assert "dry_run false" in out["next"]


async def test_keeping_the_import_marks_the_rows_applied(tmp_path: Path) -> None:
    p = tmp_path / "w.csv"
    p.write_text("id,Comments\n11,new\n12,same\n", encoding="utf-8")
    addin = _import_addin(MATCHES[:2], _receipt(False))
    out = await imp.import_parameters(
        _client(addin), path=str(p), expected_document="PROJECT.rvt", dry_run=False
    )
    assert addin.calls[3]["args"]["dry_run"] is False
    assert out["model_changed"] is True
    assert out["summary"] == {"applied": 1, "unchanged": 1}


async def test_nothing_to_change_sends_no_write(tmp_path: Path) -> None:
    p = tmp_path / "w.csv"
    p.write_text("id,Comments,Unconnected Height\n11,old,3000\n12,same,2500\n", encoding="utf-8")
    addin = _import_addin(MATCHES[:2])
    out = await imp.import_parameters(_client(addin), path=str(p), expected_document="P.rvt")
    assert [c["args"]["name"] for c in addin.calls[1:]] == [
        "find_elements_by_key",
        "get_element_parameters",
    ]
    assert out["summary"] == {"unchanged": 2} and out["model_changed"] is False


async def test_match_by_a_parameter_with_an_xlsx_and_an_ambiguous_key(tmp_path: Path) -> None:
    p = _xlsx(tmp_path / "m.xlsx", [["Mark", "Comments"], ["M1", "fresh"], ["DUP", "x"]], "Data")
    matches = [{"key": "M1", "ids": [11], "type_id": 900}, {"key": "DUP", "ids": [11, 12]}]
    addin = _import_addin(matches, _receipt(True))
    out = await imp.import_parameters(
        _client(addin),
        path=str(p),
        expected_document="P.rvt",
        key_column="mark",
        match_by="parameter",
        category="Walls",
        sheet="Data",
    )
    find = addin.calls[1]["args"]["inputs"]
    assert (find["by"], find["parameter"], find["category"]) == ("parameter", "Mark", "Walls")
    assert addin.calls[3]["args"]["inputs"]["items"] == [
        {"id": 11, "parameter": "Comments", "value": "fresh"}
    ]
    assert [r["status"] for r in out["details"]] == ["to_apply", "ambiguous_key"]
    assert out["details"][1]["ids"] == [11, 12]


async def test_lengths_in_mm_send_numbers(tmp_path: Path) -> None:
    p = tmp_path / "w.csv"
    p.write_text("id,Unconnected Height\n11,3200\n12,2500.0\n", encoding="utf-8")
    addin = _import_addin(MATCHES[:2], _receipt(True))
    await imp.import_parameters(
        _client(addin), path=str(p), expected_document="P.rvt", lengths_in_mm=True
    )
    assert addin.calls[3]["args"]["inputs"]["items"] == [
        {"id": 11, "parameter": "Unconnected Height", "value": 3200.0}
    ]


async def test_a_refused_write_returns_the_row_report(tmp_path: Path) -> None:
    p = tmp_path / "w.csv"
    p.write_text("id,Comments\n11,new\n", encoding="utf-8")
    refusal = {"status": "error", "error": {"code": "SCRIPT_ERROR", "message": "refused"}}
    addin = _import_addin(MATCHES[:1], refusal)
    out = await imp.import_parameters(_client(addin), path=str(p), expected_document="P.rvt")
    assert out["ok"] is False and out["error"]["code"] == "SCRIPT_ERROR"
    assert out["details"][0]["status"] == "to_apply" and out["model_changed"] is False


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"path": "relative.csv"}, "absolute"),
        ({"path": "{tmp}/w.json"}, "must be"),
        ({"path": "{tmp}/missing.csv"}, "no such file"),
        ({"path": "{tmp}/w.csv", "key_column": "nope"}, "no column 'nope'"),
        ({"path": "{tmp}/w.csv", "columns": ["Ghost"]}, "no column 'Ghost'"),
        ({"path": "{tmp}/w.csv", "max_rows": 1}, "more than max_rows"),
        ({"path": "{tmp}/w.csv", "max_rows": 0}, "max_rows"),
        ({"path": "{tmp}/w.csv", "match_by": "name"}, "match_by"),
        ({"path": "{tmp}/w.csv", "expected_document": " "}, "expected_document"),
    ],
)
async def test_import_refusals_happen_before_anything_is_sent(
    tmp_path: Path, kwargs: dict[str, Any], message: str
) -> None:
    (tmp_path / "w.csv").write_text("id,Comments\n11,a\n12,b\n", encoding="utf-8")
    (tmp_path / "w.json").write_text("[]", encoding="utf-8")
    args: dict[str, Any] = {"expected_document": "P.rvt"}
    args.update(
        {
            k: v.replace("{tmp}", str(tmp_path)) if isinstance(v, str) else v
            for k, v in kwargs.items()
        }
    )
    addin = FakeAddin()
    with pytest.raises(RiftError, match=message):
        await imp.import_parameters(_client(addin), **args)
    assert addin.calls == []


async def test_rifts_data_folder_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "secret.txt").write_text("id\n1\n", encoding="utf-8")
    monkeypatch.setattr("rift_mcp.discovery.data_root", lambda: str(tmp_path))
    with pytest.raises(RiftError, match="data folder"):
        await imp.import_parameters(
            _client(FakeAddin()), path=str(tmp_path / "secret.txt"), expected_document="P.rvt"
        )


def test_import_parameters_is_a_served_write_with_its_document() -> None:
    spec = get("import_parameters")
    assert (spec.risk, spec.destructive, spec.toolset) == ("never_auto", True, "parameters")
    served = know.FRAGMENT.served["import_parameters"]
    names = [a[0] for a in served.args]
    assert served.revit and "expected_document" in names and "dry_run" in names
    assert dict((a[0], a[2]) for a in served.args)["dry_run"] is True


async def test_import_parameters_through_the_mcp_surface_reports_errors(tmp_path: Path) -> None:
    server = _server()
    out = _json(
        await server.call_tool(
            "import_parameters", {"path": "nope.csv", "expected_document": "P.rvt"}
        )
    )
    assert out["ok"] is False and out["error"]["code"] == "BAD_REQUEST"


def test_check_cell_kinds() -> None:
    s = _param("C", "String", None)
    assert imp.check_cell("", s, False)[0] == "blank"
    assert imp.check_cell("x", s, False)[:2] == ("apply", "x")
    d = _param("H", "Double", 3000.0, "3000", unit="mm")
    assert imp.check_cell("3000", d, False)[0] == "unchanged"
    assert imp.check_cell("3000.0", d, False)[0] == "unchanged"
    assert imp.check_cell("3 m", d, False)[:2] == ("apply", "3 m")
    assert imp.check_cell("tall", d, False)[0] == "wrong_unit_or_type"
    i = _param("B", "Integer", 1, "Yes")
    assert imp.check_cell("oui", i, False)[0] == "unchanged"
    assert imp.check_cell("0", i, False)[:2] == ("apply", 0)
    e = _param("L", "ElementId", 31, "Level 1", value_name="Level 1")
    assert imp.check_cell("32", e, False)[:2] == ("apply", 32)


# -- find_elements_by_key -----------------------------------------------------------------------


async def test_find_elements_by_key_is_a_fixed_read_and_sends_its_inputs() -> None:
    spec = get("find_elements_by_key")
    assert (spec.risk, spec.read_only, spec.remote_op) == (
        "auto",
        True,
        "tool:find_elements_by_key",
    )
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _tool_answer("find_elements_by_key", {"matches": []}))
    await typed.call_typed(
        _client(addin), "find_elements_by_key", False, {"keys": ["a"], "by": "unique_id"}
    )
    assert addin.calls[1]["args"]["inputs"] == {"keys": ["a"], "by": "unique_id"}


# -- toolsets ---------------------------------------------------------------------------------


async def test_on_demand_starts_with_the_core_and_switches_toolsets() -> None:
    server = _server(on_demand=True)
    listed = {t.name for t in await server.list_tools()}
    core = {t.name for t in TOOLS if t.toolset in ALWAYS_SERVED and t.status == "implemented"}
    assert listed == core
    assert {"list_toolsets", "enable_toolsets", "describe_api", "survey"} <= listed
    assert "create_wall" not in listed
    overview = _json(await server.call_tool("list_toolsets", {}))
    rows = {r["toolset"]: r for r in overview["toolsets"]}
    assert overview["mode"] == "on_demand"
    assert rows["model"]["enabled"] is False and rows["safety"]["core"] is True
    assert rows["model"]["tools"] == len([t for t in TOOLS if t.toolset == "model"])
    on = _json(await server.call_tool("enable_toolsets", {"toolsets": ["Model"]}))
    assert "create_wall" in on["tools_added"]
    assert "create_wall" in {t.name for t in await server.list_tools()}
    off = _json(await server.call_tool("disable_toolsets", {"toolsets": ["model"]}))
    assert "create_wall" in off["tools_removed"]
    assert "create_wall" not in {t.name for t in await server.list_tools()}


async def test_list_toolsets_with_a_query_finds_a_tool_and_the_toolset_to_enable() -> None:
    server = _server(on_demand=True)
    found = _json(await server.call_tool("list_toolsets", {"query": "Create WALL"}))
    names = [t["name"] for t in found["tools"]]
    assert names[0] == "create_wall" and "toolsets" not in found
    row = found["tools"][0]
    assert (row["toolset"], row["listed"]) == ("model", False)
    assert "model" in found["to_enable"] and "enable_toolsets" in found["hint"]
    assert len(row["line"]) <= ts.SEARCH_LINE
    # a word of the description only, and a tool of the core: listed, nothing to enable
    core = _json(await server.call_tool("list_toolsets", {"query": "run_query"}))
    assert core["tools"][0] == {**core["tools"][0], "name": "run_query", "listed": True}
    # every word must match; a miss says so and lists nothing
    none = _json(await server.call_tool("list_toolsets", {"query": "wall zzzz"}))
    assert none["matches"] == 0 and none["tools"] == [] and "note" in none
    # what RIFT does not offer answers with the reason and the way round, tools or not
    ramp = _json(await server.call_tool("list_toolsets", {"query": "ramp"}))
    assert [r["name"] for r in ramp["not_offered"]] == ["create_ramp"]
    assert "create_railing" in ramp["not_offered"][0]["why"]
    assert "not_offered" not in found
    # a wide word is cut to the limit and counted
    wide = _json(await server.call_tool("list_toolsets", {"query": "the"}))
    assert wide["truncated"] is True and len(wide["tools"]) == ts.SEARCH_LIMIT
    assert wide["matches"] > ts.SEARCH_LIMIT
    # a blank query is the overview, as before
    blank = _json(await server.call_tool("list_toolsets", {"query": "  "}))
    assert "toolsets" in blank and "tools" not in blank


async def test_core_toolsets_cannot_be_switched_off_and_unknown_ones_are_named() -> None:
    server = _server()
    refused = _json(await server.call_tool("disable_toolsets", {"toolsets": ["safety"]}))
    assert refused["error"]["code"] == "BAD_REQUEST" and "core" in refused["error"]["message"]
    assert "survey" in {t.name for t in await server.list_tools()}
    unknown = _json(await server.call_tool("enable_toolsets", {"toolsets": ["magic"]}))
    assert "unknown toolset" in unknown["error"]["message"]


async def test_start_up_toolsets_still_narrow_and_can_be_widened() -> None:
    server = _server(toolsets=frozenset({"model"}))
    listed = {t.name for t in await server.list_tools()}
    assert "create_wall" in listed and "list_sheets" not in listed
    await server.call_tool("enable_toolsets", {"toolsets": ["sheets"]})
    assert "list_sheets" in {t.name for t in await server.list_tools()}


def test_the_server_announces_tool_list_changes() -> None:
    server = _server()
    options = server._mcp_server.create_initialization_options()
    assert options.capabilities.tools is not None
    assert options.capabilities.tools.listChanged is True


async def test_describe_tool_gives_the_schema_and_an_example_even_when_switched_off() -> None:
    server = _server(on_demand=True)
    out = _json(await server.call_tool("describe_tool", {"name": "set_element_parameters"}))
    assert out["risk"] == "never_auto" and out["listed"] is False
    assert "items" in out["input_schema"]["properties"]
    assert out["example"]["arguments"]["dry_run"] is True
    assert "expected_document" in out["example"]["arguments"]
    assert "enable_toolsets" in out["hint"]
    missing = _json(await server.call_tool("describe_tool", {"name": "make_coffee"}))
    assert missing["error"]["code"] == "BAD_REQUEST"
    # a gesture RIFT deliberately does not offer answers with the reason, not with a bare miss
    ramp = _json(await server.call_tool("describe_tool", {"name": "create_ramp"}))
    assert ramp["error"]["code"] == "BAD_REQUEST" and "not offered" in ramp["error"]["message"]
    assert "draw the ramp in Revit" in ramp["error"]["message"]


def test_toolset_tools_are_session_tools_that_ask() -> None:
    # Integration (M8): the two reads of the server's own registry are fixed reads (`auto`, through
    # reliability's FIXED_READ_OPS rule for read-only served tools); the two switches still ask.
    from rift_mcp.registry import FIXED_READ_OPS

    risks = {"list_toolsets": "auto", "describe_tool": "auto"}
    for name in ("list_toolsets", "enable_toolsets", "disable_toolsets", "describe_tool"):
        spec = get(name)
        risk = risks.get(name, "ask")
        assert (spec.toolset, spec.risk, spec.remote_op) == ("session", risk, f"server.{name}")
        assert (spec.remote_op in FIXED_READ_OPS) == (risk == "auto")
        assert spec.read_only == (risk == "auto")
        assert not know.FRAGMENT.served[name].revit
    assert ts.current() is not None


def test_cli_serve_takes_toolsets_on_demand(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake(toolsets: Any = None, on_demand: bool = False) -> int:
        seen.update(toolsets=toolsets, on_demand=on_demand)
        return 0

    monkeypatch.setattr("rift_mcp.server.main_serve", fake)
    assert cli.main(["serve", "--toolsets-on-demand"]) == 0
    assert seen == {"toolsets": None, "on_demand": True}


# -- serve profiles (named surfaces) --------------------------------------------------------------


async def test_the_read_profile_lists_only_tools_annotated_read_only() -> None:
    server = _server(profile="read")
    listed = await server.list_tools()
    assert listed and all(t.annotations.readOnlyHint is True for t in listed)
    reads = {t.name for t in TOOLS if t.read_only and t.status == "implemented"}
    assert {t.name for t in listed} == reads
    # the write tools of the core are not served either, the switches included
    # (run_query too: free code is never annotated read-only, test_registry.py)
    hidden = {"run_modify", "run_query", "batch", "choose_mode", "enable_toolsets"}
    assert not hidden & {t.name for t in listed}
    assert {"get_context", "survey", "list_toolsets", "describe_tool", "read_many"} <= reads
    # nothing brings a write tool back in this session, and RIFT says why
    overview = _json(await server.call_tool("list_toolsets", {}))
    assert (overview["profile"], overview["mode"]) == ("read", "narrowed")
    assert overview["tools_listed"] == len(reads) and "read-only" in overview["note"]
    assert ts.current().enable({"model"}) == []
    assert "create_wall" not in {t.name for t in await server.list_tools()}
    found = _json(await server.call_tool("list_toolsets", {"query": "create wall"}))
    assert "create_wall" in found["not_served"] and "to_enable" not in found
    assert found["not_served_why"] == ts.NOT_SERVED_READ_ONLY
    described = _json(await server.call_tool("describe_tool", {"name": "create_wall"}))
    assert described["listed"] is False and described["hint"] == ts.NOT_SERVED_READ_ONLY
    with pytest.raises(Exception, match="Unknown tool"):
        await server.call_tool("create_wall", {})


async def test_each_work_profile_lists_the_core_and_its_toolsets() -> None:
    known = {t.toolset for t in TOOLS}
    assert sorted(ts.SERVE_PROFILES) == ["autocad", "document", "mep", "model", "read", "structure"]
    for name, profile in ts.SERVE_PROFILES.items():
        assert profile.line.strip(), name
        if profile.read_only:
            assert name == "read" and profile.toolsets is None
            continue
        # every toolset named exists in the registry and is not already in the core
        assert profile.toolsets and profile.toolsets <= known, (name, profile.toolsets - known)
        assert not profile.toolsets & ALWAYS_SERVED, name
        server = _server(profile=name)
        listed = {t.name for t in await server.list_tools()}
        keep = profile.toolsets | ALWAYS_SERVED
        assert listed == {
            t.name for t in TOOLS if t.toolset in keep and t.status == "implemented"
        }, name
        overview = _json(await server.call_tool("list_toolsets", {}))
        assert (overview["profile"], overview["mode"]) == (name, "narrowed")
        assert len(listed) < overview["tools_total"]
    # the other toolsets stay one enable_toolsets away, as with --toolsets
    server = _server(profile="autocad")
    listed = {t.name for t in await server.list_tools()}
    assert "acad_list_layers" in listed and "create_wall" not in listed
    await server.call_tool("enable_toolsets", {"toolsets": ["model"]})
    assert "create_wall" in {t.name for t in await server.list_tools()}


async def test_a_profile_adds_to_the_start_up_toolsets() -> None:
    server = _server(profile="autocad", toolsets=frozenset({"sheets"}))
    listed = {t.name for t in await server.list_tools()}
    assert {"acad_list_layers", "list_sheets"} <= listed and "create_wall" not in listed


async def test_without_a_profile_every_tool_is_listed_as_before() -> None:
    server = _server()
    listed = {t.name for t in await server.list_tools()}
    assert listed == {t.name for t in TOOLS if t.status == "implemented"}
    overview = _json(await server.call_tool("list_toolsets", {}))
    assert overview["mode"] == "all" and "profile" not in overview


def test_an_unknown_serve_profile_is_refused_with_the_list_of_profiles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ValueError, match="unknown profile 'everything'") as refused:
        _server(profile="everything")
    for name in ts.SERVE_PROFILES:
        assert name in str(refused.value)
    started: list[Any] = []
    monkeypatch.setattr("rift_mcp.server.main_serve", lambda *a, **k: started.append((a, k)) or 0)
    assert cli.main(["serve", "--profile", "everything"]) == 2
    err = capsys.readouterr().err
    assert "unknown profile 'everything'" in err
    assert "profiles: autocad, document, mep, model, read, structure" in err
    # a profile and the core-only start both choose the first list: refused, not guessed
    assert cli.main(["serve", "--profile", "read", "--toolsets-on-demand"]) == 2
    assert "pick one" in capsys.readouterr().err
    assert started == []


def test_cli_serve_passes_the_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake(toolsets: Any = None, on_demand: bool = False, profile: Any = None) -> int:
        seen.update(toolsets=toolsets, on_demand=on_demand, profile=profile)
        return 0

    monkeypatch.setattr("rift_mcp.server.main_serve", fake)
    assert cli.main(["serve", "--profile", "Read"]) == 0
    assert seen == {"toolsets": None, "on_demand": False, "profile": "read"}
    assert cli.main(["serve", "--profile", "mep", "--toolsets", "sheets"]) == 0
    assert seen == {"toolsets": frozenset({"sheets"}), "on_demand": False, "profile": "mep"}
    # without the flag the call is the one made before profiles existed
    assert cli.main(["serve"]) == 0
    assert seen == {"toolsets": None, "on_demand": False, "profile": None}


# -- read_many ------------------------------------------------------------------------------------


def test_read_many_is_a_fixed_read_of_the_core() -> None:
    spec = get("read_many")
    assert (spec.toolset, spec.risk, spec.read_only, spec.remote_op) == (
        "session",
        "auto",
        True,
        "server.read_many",
    )
    assert spec.toolset in ALWAYS_SERVED and spec.remote_op in FIXED_READ_OPS
    assert not know.FRAGMENT.served["read_many"].revit
    assert "mcp__rift__read_many" in cli.permission_rules()["allow"]
    assert rm.MAX_CALLS == 10


async def test_read_many_runs_three_reads_in_order_with_one_result_each() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        _tool_answer("list_levels", {"levels": [{"name": "L1"}], "total": 1}),
        _tool_answer("list_sheets", {"sheets": [], "total": 0}),
        _tool_answer("get_warnings_summary", {"total": 3}),
    )
    server = _server(addin)
    out = _json(
        await server.call_tool(
            "read_many",
            {
                "calls": [
                    {"tool": "list_levels"},
                    {"tool": "list_sheets", "arguments": {"expected_document": "a.rvt"}},
                    {"tool": "get_warnings_summary", "arguments": {}},
                ]
            },
        )
    )
    assert (out["ok"], out["calls"], out["failed"]) == (True, 3, 0)
    assert [(r["tool"], r["ok"]) for r in out["results"]] == [
        ("list_levels", True),
        ("list_sheets", True),
        ("get_warnings_summary", True),
    ]
    assert [r["result"] for r in out["results"]] == [
        {"levels": [{"name": "L1"}], "total": 1},
        {"sheets": [], "total": 0},
        {"total": 3},
    ]
    # each read took the path of a direct call: its own request, named after its tool, with its
    # document; one answer of a direct call is exactly one result
    sent = [c for c in addin.calls if c["op"] == "tool"]
    assert [c["client"]["tool"] for c in sent] == [
        "list_levels",
        "list_sheets",
        "get_warnings_summary",
    ]
    assert sent[1]["expected_document"] == {"path": "a.rvt"}
    addin.answer("tool", _tool_answer("list_levels", {"levels": [{"name": "L1"}], "total": 1}))
    direct = _json(await server.call_tool("list_levels", {}))
    assert {"tool": "list_levels", **direct} == out["results"][0]


async def test_read_many_refuses_a_write_tool_and_still_answers_the_reads() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _tool_answer("list_levels", {"levels": [], "total": 0}))
    server = _server(addin)
    out = _json(
        await server.call_tool(
            "read_many",
            {
                "calls": [
                    {"tool": "delete_elements", "arguments": {"element_ids": [1]}},
                    {"tool": "run_modify", "arguments": {"script": "pass", "title": "x"}},
                    {"tool": "enable_toolsets", "arguments": {"toolsets": ["model"]}},
                    {"tool": "list_levels"},
                ]
            },
        )
    )
    assert (out["calls"], out["failed"]) == (4, 3)
    for refused in out["results"][:3]:
        assert refused["ok"] is False and refused["error"]["code"] == "BAD_REQUEST"
        assert "not a read-only tool" in refused["error"]["message"]
    assert out["results"][3]["ok"] is True
    # nothing of the refused calls reached the add-in
    assert [c["client"]["tool"] for c in addin.calls if c["op"] == "tool"] == ["list_levels"]


async def test_read_many_refuses_every_tool_that_is_not_annotated_read_only() -> None:
    # Whatever the tool: a call that names one without readOnlyHint is refused before it runs.
    addin = FakeAddin()
    server = _server(addin)
    writes = [t.name for t in TOOLS if not t.read_only and t.status == "implemented"]
    assert len(writes) > 200
    for start in range(0, len(writes), rm.MAX_CALLS):
        chunk = writes[start : start + rm.MAX_CALLS]
        out = _json(await server.call_tool("read_many", {"calls": [{"tool": n} for n in chunk]}))
        assert out["failed"] == len(chunk), chunk
        assert all("not a read-only tool" in r["error"]["message"] for r in out["results"])
    assert addin.calls == []


async def test_read_many_caps_the_number_of_calls() -> None:
    addin = FakeAddin()
    server = _server(addin)
    one = {"tool": "list_toolsets", "arguments": {"query": "wall"}}
    over = _json(await server.call_tool("read_many", {"calls": [one] * 11}))
    assert over["ok"] is False and over["error"]["code"] == "BAD_REQUEST"
    assert "at most 10" in over["error"]["message"] and "results" not in over
    empty = _json(await server.call_tool("read_many", {"calls": []}))
    assert empty["error"]["code"] == "BAD_REQUEST"
    at_the_cap = _json(await server.call_tool("read_many", {"calls": [one] * 10}))
    assert (at_the_cap["calls"], at_the_cap["failed"]) == (10, 0)
    assert at_the_cap["results"][9]["tools"][0]["name"] == "attach_walls"
    assert addin.calls == []


async def test_read_many_is_no_way_round_the_tool_list_or_the_permission_list() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _tool_answer("list_sheets", {"sheets": [], "total": 0}))
    server = _server(addin, on_demand=True)
    calls: list[Any] = [
        {"tool": "list_sheets"},  # a read of a toolset that is switched off
        {"tool": "capture_view"},  # reads, but the client asks first (risk ask)
        {"tool": "get_file_info", "arguments": {"path": "a.rvt"}},
        {"tool": "read_many", "arguments": {"calls": [{"tool": "get_context"}]}},
        {"tool": "make_coffee"},
        {"name": "list_levels"},
        {"tool": "list_levels", "args": {}},
        {"tool": "list_levels", "arguments": ["a"]},
    ]
    out = _json(await server.call_tool("read_many", {"calls": calls}))
    messages = [r["error"]["message"] for r in out["results"]]
    assert out["failed"] == len(calls) and addin.calls == []
    assert all(r["error"]["code"] == "BAD_REQUEST" for r in out["results"])
    assert "switched off" in messages[0] and "enable_toolsets(['sheets'])" in messages[0]
    assert "client may ask" in messages[1] and "client may ask" in messages[2]
    assert "does not run itself" in messages[3]
    assert "no tool 'make_coffee'" in messages[4]
    assert "{tool, arguments}" in messages[5]
    assert "unknown key 'args'" in messages[6]
    assert "arguments is an object" in messages[7]
    # once its toolset is listed, the same call runs
    await server.call_tool("enable_toolsets", {"toolsets": ["sheets"]})
    again = _json(await server.call_tool("read_many", {"calls": [{"tool": "list_sheets"}]}))
    assert again["failed"] == 0 and again["results"][0]["result"] == {"sheets": [], "total": 0}


async def test_a_read_that_fails_is_reported_and_does_not_stop_the_others() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK, LEASE_OK)  # a changed target gives the lease back
    addin.answer(
        "tool",
        {"status": "error", "error": {"code": "TARGET_CHANGED", "message": "another document"}},
        _tool_answer("list_levels", {"levels": [], "total": 0}),
    )
    server = _server(addin)
    out = _json(
        await server.call_tool(
            "read_many",
            {
                "calls": [
                    {"tool": "list_sheets", "arguments": {"expected_document": "b.rvt"}},
                    {"tool": "list_levels", "arguments": {"timeout_s": 0}},
                    {"tool": "list_levels"},
                ]
            },
        )
    )
    assert (out["ok"], out["calls"], out["failed"]) == (True, 3, 2)
    # the add-in's refusal of the first read is the one a direct call returns
    assert out["results"][0]["ok"] is False
    assert out["results"][0]["error"]["code"] == "TARGET_CHANGED"
    # arguments that do not fit the tool's schema are named, and nothing is sent for that call
    bad = out["results"][1]
    assert bad["error"]["code"] == "BAD_REQUEST" and "timeout_s" in bad["error"]["message"]
    assert out["results"][2]["ok"] is True
    assert len([c for c in addin.calls if c["op"] == "tool"]) == 2


async def test_read_many_in_the_read_profile_and_on_demand() -> None:
    assert "read_many" in {t.name for t in await _server(on_demand=True).list_tools()}
    server = _server(profile="read")
    assert "read_many" in {t.name for t in await server.list_tools()}
    out = _json(
        await server.call_tool(
            "read_many",
            {"calls": [{"tool": "list_toolsets"}, {"tool": "create_wall"}]},
        )
    )
    assert [r["ok"] for r in out["results"]] == [True, False]
    assert out["results"][0]["profile"] == "read"


# -- selftest ---------------------------------------------------------------------------------


async def test_the_know_selftest_checks_read_the_api_and_a_key() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    wall = {"members": [{"name": "Create", "static": True}], "api_version": "26.3.0.0"}
    dim = {"members": [{"name": "Linear"}, {"name": "Angular"}], "api_version": "26.3.0.0"}
    keys = {"matches": [{"key": "-12345", "ids": []}], "missing": 1}
    addin.answer(
        "tool",
        {"status": "ok", "result": wall},
        {"status": "ok", "result": dim},
        _tool_answer("find_elements_by_key", keys),
    )
    report = selftest.Report()
    ctx = fr.SelftestContext(_client(addin), "PLAN", "1200", sandbox=False, write=False, keep=False)
    await selftest.run_fragment_checks(report, ctx, know.FRAGMENT)
    assert [(c.name, c.status) for c in report.checks] == [
        ("know.describe_api_wall_and_enum", "ok"),
        ("know.find_elements_by_key_unknown_id", "ok"),
    ]
    assert "26.3" in report.checks[0].detail
