# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Plan test 17: the registry enforces ADR-012 and drives every generated listing."""

from __future__ import annotations

import dataclasses

import pytest

from rift_mcp import catalog, registry
from rift_mcp.registry import TOOLS, RegistryError, get, implemented, validate


def test_registry_is_valid_and_names_are_unique() -> None:
    validate()
    assert len({t.name for t in TOOLS}) == len(TOOLS)


def test_m1_to_m3_are_shipped_and_m4_in_part() -> None:
    shipped = [t.name for t in implemented()]
    assert shipped[:8] == [
        "get_context",
        "run_query",
        "audit_template",
        "audit_template_write",
        "run_modify",
        "record_change",
        "get_change_records",
        "cancel_job",
    ]
    assert {t.wave for t in implemented()} == {"M1", "M2", "M3", "M4", "M6", "M7", "M8"}
    designed = {t.name for t in TOOLS if t.status == "designed"}
    # ADR-042: the M7 operations outside the script guards ship with tranche 6 of m7-coverage.
    assert designed <= {
        "export_views",
        "link_model",
        "reload_link",
        "unload_link",
        "export_elements_csv",
        "export_shared_parameters",
        "list_recent_documents",
    }
    assert len(implemented()) == len(TOOLS) - len(designed)
    run_modify = get("run_modify")
    assert (run_modify.risk, run_modify.destructive, run_modify.remote_op) == (
        "never_auto",
        True,
        "run",
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"remote_op": "run"}, "not a fixed read op"),
        ({"read_only": False}, "must be read-only"),
        ({"risk": "ask", "destructive": True}, "never_auto"),
        ({"client_allow": True}, "client_allow is for an ask tool"),
    ],
)
def test_adr012_rules_are_mechanical(change: dict[str, object], message: str) -> None:
    broken = dataclasses.replace(get("list_sheets"), **change)  # type: ignore[arg-type]
    with pytest.raises(RegistryError, match=message):
        validate((broken,))


def test_client_allow_never_reaches_a_write() -> None:
    # A tool the client permission list allows without being a fixed read is an `ask` tool:
    # never a write (never_auto), hence never a destructive one.
    for name in ("delete_elements", "run_modify", "close_document"):
        broken = dataclasses.replace(get(name), client_allow=True)
        with pytest.raises(RegistryError, match="client_allow is for an ask tool"):
            validate((broken,))
    marked = [t.name for t in TOOLS if t.client_allow]
    assert marked == ["close_background_document"]


def test_free_code_is_never_read_only() -> None:
    broken = dataclasses.replace(get("run_query"), read_only=True)
    with pytest.raises(RegistryError, match="free code"):
        validate((broken,))


def test_document_life_cycle_from_pyrevit_is_never_auto() -> None:
    for name in ("save_document", "close_document", "sync_with_central"):
        assert get(name).risk == "never_auto"
    for name in ("open_document", "launch_revit", "run_query"):
        assert get(name).risk == "ask"


def test_markdown_has_one_row_per_tool_prompt_and_resource() -> None:
    from rift_mcp.registry import PROMPTS, RESOURCES

    md = catalog.render_markdown(catalog.to_document())
    rows = [line for line in md.splitlines() if line.startswith("| `")]
    surfaces = [r for r in rows if "| prompt |" in r or "| resource |" in r]
    assert len(rows) - len(surfaces) == len(TOOLS)
    assert len(surfaces) == len(PROMPTS) + len(RESOURCES)


def test_readme_markers_are_required() -> None:
    with pytest.raises(ValueError, match="markers"):
        catalog.readme_with_table("# no markers\n", "table")


def test_prompts_and_resources_of_rvt_mcp_have_a_fate() -> None:
    """Coverage decision of 2026-10-13: every rvt-mcp prompt and resource is either planned
    or excluded on purpose (docs/dev/plans/tool-catalogue/01-coverage-2026-10-13.md)."""
    from rift_mcp.registry import EXCLUDED, PROMPTS, RESOURCES, validate_surfaces

    validate_surfaces()
    planned = {o for item in (*PROMPTS, *RESOURCES) for o in item.origin}
    decided = planned | set(EXCLUDED)
    rvt_mcp_surfaces = {
        "rvt-mcp:revit_getting_started",
        "rvt-mcp:revit_pre_issue_check",
        "rvt-mcp:revit_model_audit",
        "rvt-mcp:revit_stairs",
        "rvt-mcp:revit_change",
        "rvt-mcp:Session Context",
    }
    # revit_drawing_layout waits for the RIFT / NORN FORGE split: the only one left undecided.
    assert rvt_mcp_surfaces <= decided
    # ADR-042: element creation entered the catalogue; place_family_instance takes pyRevit's over.
    assert "pyrevit:place_family" not in EXCLUDED
    assert "pyrevit:place_family" in get("place_family_instance").origin
    assert all(r.uri.startswith("rift://") for r in RESOURCES)


def test_a_prompt_cannot_take_over_an_excluded_counterpart(monkeypatch: pytest.MonkeyPatch) -> None:
    from rift_mcp import registry
    from rift_mcp.registry import PROMPTS, PromptSpec, validate_surfaces

    # ADR-043: M8 modelling lifted rvt-mcp:revit_stairs (its own prompt `stairs` takes it over);
    # the rule is shown on a counterpart that stays excluded.
    message = PromptSpec("show_message", "M4", "x", ("rvt-mcp:revit_show_message",))
    with pytest.raises(RegistryError, match="excluded"):
        validate_surfaces((*PROMPTS, message))
    # getting_started (M4) shipped while M3 was the current wave.
    monkeypatch.setattr(registry, "CURRENT_WAVE", "M3")
    shipped_early = dataclasses.replace(PROMPTS[3], status="implemented")
    with pytest.raises(RegistryError, match="not started"):
        validate_surfaces((shipped_early,))


def test_the_catalogue_lists_prompts_resources_and_exclusions() -> None:
    doc = catalog.to_document()
    # ADR-043: the M8 fragments add their prompts after these (tested in test_domain_<domain>.py).
    assert [p["name"] for p in doc["prompts"] if p["wave"] != "M8"] == [
        "change",
        "model_audit",
        "pre_issue_check",
        "getting_started",
        # ADR-042: rvt-mcp's fixed workflows, as prompts.
        "clash_review",
        "data_roundtrip",
        "naming_normalization",
        "room_documentation",
        "sheet_set",
        "takeoff_report",
        "view_cleanup",
    ]
    assert doc["resources"][0]["uri"] == "rift://session/context"
    md = catalog.render_markdown(doc)
    assert "**MCP prompts and resources**" in md
    assert "`rvt-mcp:revit_publish_coordinates_to_link`" in md


def test_the_writes_that_delete_are_marked_on_both_sides() -> None:
    """ADR-037: the registry marks them destructive writes, the server's Heimdall guard knows them
    (mode.DELETES) and the add-in script declares '# rift-tool: write deletes'."""
    from rift_mcp import mode
    from rift_mcp.tools import typed

    by_name = {t.name: t for t in registry.TOOLS}
    # ADR-043: M8 fragments add theirs (Fragment.deletes); the two of P2 stay.
    fragments = {n for f in registry.FRAGMENTS for n in f.deletes}
    assert typed.DELETES - fragments == {"remove_parameter_binding", "unload_family"}
    assert typed.DELETES <= mode.DELETES
    for name in mode.DELETES:
        spec = by_name[name]
        assert spec.destructive and spec.risk == "never_auto", name
    for name in typed.DELETES:
        assert name not in registry.OVERWRITING_WRITES, name
    from scripts_dir import SCRIPTS

    heads = {
        p.stem: p.read_text(encoding="utf-8").split("\n", 1)[0].strip()
        for p in SCRIPTS.all()  # every toolset folder, AutoCad/ included (M8: AutoCAD writes too)
        if not p.stem.startswith("_")
    }
    assert {n for n, h in heads.items() if h == "# rift-tool: write deletes"} == typed.DELETES


def test_writes_that_overwrite_are_annotated_destructive() -> None:
    """F-A1: the typed writes that overwrite existing state carry destructiveHint (11, then 6 of
    the P2 coverage lot, then 21 of M7, ADR-042)."""
    by_name = {t.name: t for t in registry.TOOLS}
    fragments = {n for f in registry.FRAGMENTS for n in f.overwriting}
    assert len(registry.OVERWRITING_WRITES - fragments) == 38
    for name in registry.OVERWRITING_WRITES:
        spec = by_name[name]
        assert spec.destructive, name
        assert spec.risk == "never_auto", name


def test_autocad_tools() -> None:
    """M6 test 13 (ADR-038): AutoCAD's tools are named acad_*, served by AutoCAD only, and the
    reads are auto, read-only fixed reads."""
    acad = [t for t in TOOLS if t.name.startswith("acad_")]
    assert {t.name for t in acad} >= {
        "acad_describe_drawing",
        "acad_list_layers",
        "acad_list_blocks",
        "acad_list_xrefs",
        "acad_list_layouts",
        "acad_find_entities",
    }
    for t in acad:
        assert t.hosts == ("autocad",), t.name
        assert t.wave in ("M6", "M8"), t.name  # M8: the autocad fragment (ADR-043)
    for t in TOOLS:
        if not t.name.startswith("acad_"):
            assert "revit" in t.hosts, t.name
    for name in ("acad_describe_drawing", "acad_list_layers", "acad_find_entities"):
        spec = get(name)
        assert (spec.risk, spec.read_only, spec.status) == ("auto", True, "implemented")
    assert get("run_query").hosts == ("revit", "autocad")
    # M8 (ADR-044): the modify path, its history and the job table are AutoCAD's too.
    for name in ("run_modify", "record_change", "get_change_records", "cancel_job", "list_jobs"):
        assert get(name).hosts == ("revit", "autocad"), name
    assert get("batch").hosts == ("revit",)
    assert get("delete_elements").hosts == ("revit",)


def test_each_typed_script_sits_in_the_folder_of_its_toolset() -> None:
    # addin/src/Rift.Scripting/Tools/<Toolset>/<name>.py: the folder follows the registry, so a
    # script is found where its tool is listed. Preludes (_common, _family) stay at the root; the
    # AutoCAD tools keep their own folder, embedded under their own prefix (ADR-038).
    from scripts_dir import ROOT, SCRIPTS, folder_of

    by_name = {t.name: t for t in registry.TOOLS}
    names: list[str] = []
    for path in SCRIPTS.all():
        parent = path.parent.relative_to(ROOT).as_posix()
        if path.stem.startswith("_"):
            assert parent in (".", "AutoCad"), path
            continue
        names.append(path.stem)
        spec = by_name[path.stem]
        expected = "AutoCad" if spec.toolset == "autocad" else folder_of(spec.toolset)
        assert parent == expected, f"{path.name}: in {parent}, its toolset is {spec.toolset}"
    assert len(names) == len(set(names)), "a script name must be unique across the folders"
