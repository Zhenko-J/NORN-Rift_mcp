# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""ADR-037: the working mode chosen in the chat (Heimdall or Loki) and the guards of Heimdall."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp import mode as m
from rift_mcp.errors import RiftError
from rift_mcp.server import ClientPool, build_server

DOC = {"title": "PLAN"}


def _dry(name: str, deleted: int = 3) -> dict[str, Any]:
    run = {"outcome": "rolled_back", "reason": "dry_run", "changes": {"deleted": deleted}}
    return {"status": "ok", "result": {"tool": name, "result": {}, "run": run}}


def _kept(name: str, deleted: int = 3) -> dict[str, Any]:
    run = {"outcome": "committed", "reason": None, "changes": {"deleted": deleted}}
    return {"status": "ok", "result": {"tool": name, "result": {}, "run": run}}


def _tool(name: str, dry_run: bool, **inputs: Any) -> dict[str, Any]:
    return {"name": name, "inputs": inputs, "dry_run": dry_run, "policy": "auto", "timeout_s": 60}


def _client_in(addin: FakeAddin, mode: str | None, ask: Any = None) -> Any:
    client = _client(addin)
    client.modes = m.ModeState(mode=mode, chosen_by="test", ask=ask)
    return client


def _payload(out: Any) -> dict[str, Any]:
    if isinstance(out, tuple):
        return out[1] if isinstance(out[1], dict) else json.loads(out[0][0].text)
    return json.loads(out[0].text)


# -- the mode travels with every request ------------------------------------------------------


async def test_the_mode_is_sent_with_every_request_once_chosen() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("context", {"status": "ok", "result": {}}, {"status": "ok", "result": {}})
    client = _client_in(addin, None)
    await client.call("context", {})
    assert "mode" not in addin.calls[-1]["client"]
    client.modes.choose(m.LOKI, "chat")
    await client.call("context", {})
    assert addin.calls[-1]["client"]["mode"] == "loki"


async def test_choose_mode_takes_the_users_answer_from_the_chat_without_a_form() -> None:
    pool = ClientPool(lambda _pid: _client(FakeAddin()))
    server = build_server(pool)
    refused = _payload(await server.call_tool("choose_mode", {}))
    assert refused["ok"] is False and "ask the user" in refused["error"]["message"]
    assert pool.modes.mode is None
    chosen = _payload(await server.call_tool("choose_mode", {"mode": "heimdall"}))
    assert chosen["ok"] is True and chosen["mode"] == "heimdall"
    assert pool.modes.chosen_by == "chat"


@pytest.mark.parametrize(
    ("form_answer", "expected", "by"), [("heimdall", "heimdall", "form"), (False, "loki", "chat")]
)
async def test_with_a_form_the_users_answer_wins_and_a_declined_form_leaves_the_chat_answer(
    form_answer: Any, expected: str, by: str
) -> None:
    """2026-10-30: Claude Code answers "decline" without showing the form; the user's answer in
    the chat (the argument) then stands, it is not read as a refusal."""

    async def form(_message: str, schema: type) -> Any:
        return schema(mode=form_answer) if form_answer else False

    pool = ClientPool(lambda _pid: _client(FakeAddin()))
    server = build_server(pool)
    pool.modes.ask = form  # the client's form (elicitation), as the server would show it
    out = _payload(await server.call_tool("choose_mode", {"mode": "loki"}))
    assert out["ok"] is True
    assert (pool.modes.mode, pool.modes.chosen_by) == (expected, by)


# -- Heimdall: dry run first ----------------------------------------------------------------------


async def test_heimdall_keeps_a_change_only_after_the_same_dry_run() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _dry("rename_family_type", 0), _kept("rename_family_type", 0))
    client = _client_in(addin, m.HEIMDALL)

    with pytest.raises(RiftError) as first:
        await client.call(
            "tool", _tool("rename_family_type", False, type=5, new_name="B"), expected_document=DOC
        )
    assert first.value.code == "DRY_RUN_FIRST"
    assert [c["op"] for c in addin.calls] == []

    await client.call(
        "tool", _tool("rename_family_type", True, type=5, new_name="B"), expected_document=DOC
    )
    with pytest.raises(RiftError) as other:
        await client.call(
            "tool", _tool("rename_family_type", False, type=5, new_name="C"), expected_document=DOC
        )
    assert other.value.code == "DRY_RUN_FIRST"
    out = await client.call(
        "tool", _tool("rename_family_type", False, type=5, new_name="B"), expected_document=DOC
    )
    assert out["result"]["run"]["outcome"] == "committed"


async def test_a_dry_run_allows_the_keep_for_thirty_minutes_only() -> None:
    now = [1000.0]
    state = m.ModeState(mode=m.HEIMDALL, clock=lambda: now[0])
    args = _tool("rename_family_type", True, type=5)
    state.after("tool", args, DOC, _dry("rename_family_type", 0))
    keep = {**args, "dry_run": False}
    await state.before("tool", keep, DOC)
    now[0] += m.DRY_RUN_TTL_S + 1
    with pytest.raises(RiftError) as late:
        await state.before("tool", keep, DOC)
    assert late.value.code == "DRY_RUN_FIRST"


async def test_reads_exports_and_opening_are_never_held_back() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    await state.before("context", {}, None)
    await state.before("run", {"mode": "query", "script": "result = 1"}, DOC)
    await state.before("tool", {"name": "list_views", "inputs": {}}, DOC)
    await state.before("tool", {"name": "export.pdf", "inputs": {"folder": "C:/x"}}, None)
    await state.before("tool", {"name": "document.open", "inputs": {"path": "C:/a.rvt"}}, None)
    await state.before("tool", {"name": "document.save", "inputs": {}}, None)


# -- Heimdall: the user's agreement before deleting ---------------------------------------------


async def test_a_deletion_without_a_form_asks_in_the_chat_with_a_token() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _dry("unload_family"), _kept("unload_family"))
    client = _client_in(addin, m.HEIMDALL)
    dry = _tool("unload_family", True, family="Chair")
    await client.call("tool", dry, expected_document=DOC)

    keep = {**dry, "dry_run": False}
    with pytest.raises(RiftError) as ask:
        await client.call("tool", keep, expected_document=DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    token = ask.value.details["token"]
    assert ask.value.details["dry_run_changes"] == {"deleted": 3}
    assert "3 deleted" in ask.value.message

    with pytest.raises(RiftError):
        client.modes.confirm("not-a-token")
    assert client.modes.confirm(token)["confirmed"] is True
    out = await client.call("tool", keep, expected_document=DOC)
    assert out["result"]["run"]["outcome"] == "committed"
    # the agreement and the dry run are used up: keeping again needs both again
    with pytest.raises(RiftError) as again:
        await client.call("tool", keep, expected_document=DOC)
    assert again.value.code == "DRY_RUN_FIRST"


@pytest.mark.parametrize(("answer", "code"), [(True, None), (False, "USER_DECLINED")])
async def test_a_deletion_with_a_form_asks_the_user_there(answer: bool, code: str | None) -> None:
    async def form(message: str, schema: type) -> Any:
        assert "unload_family" in message and "PLAN" in message
        return schema(go_ahead=answer)

    state = m.ModeState(mode=m.HEIMDALL, ask=form)
    dry = _tool("unload_family", True, family="Chair")
    state.after("tool", dry, DOC, _dry("unload_family"))
    keep = {**dry, "dry_run": False}
    if code is None:
        await state.before("tool", keep, DOC)
    else:
        with pytest.raises(RiftError) as no:
            await state.before("tool", keep, DOC)
        assert no.value.code == code


async def test_a_form_the_client_cannot_show_falls_back_to_the_chat() -> None:
    async def broken(_message: str, _schema: type) -> Any:
        raise RuntimeError("Method not found")

    state = m.ModeState(mode=m.HEIMDALL, ask=broken)
    dry = _tool("delete_elements", True, element_ids=[1])
    state.after("tool", dry, DOC, _dry("delete_elements"))
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {**dry, "dry_run": False}, DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"


@pytest.mark.parametrize("name", ["document.close", "document.sync"])
async def test_closing_and_synchronising_need_the_users_agreement(name: str) -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {"name": name, "inputs": {"document": "B"}}, None)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    state.confirm(ask.value.details["token"])
    await state.before("tool", {"name": name, "inputs": {"document": "B"}}, None)


async def test_a_batch_holding_a_deletion_needs_the_agreement() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    items = [
        {"tool": "rename_family_type", "inputs": {"type": 5, "new_name": "B"}},
        {"tool": "remove_parameter_binding", "inputs": {"parameter": "Code"}},
    ]
    dry = {"name": "batch", "inputs": {"items": items}, "dry_run": True}
    state.after("tool", dry, DOC, _dry("batch"))
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {**dry, "dry_run": False}, DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert m.needs_agreement("tool", {"name": "batch", "inputs": {"items": items[:1]}}) is False


# Field-delivery audit R8 (ADR-051): a dry run of code written by the assistant (run_modify,
# run_baked_tool, a batch holding one) that announces deletions asks before the keep; a typed
# tool asks by its name (DELETES) or by an argument that removes (edit_curtain_grid
# remove_segments), never by its receipt alone (Revit cascades: old sketch lines, fittings).


def _modify(dry_run: bool) -> dict[str, Any]:
    script = "for w in walls:\n    doc.Delete(w.Id)\n"
    return {"script": script, "mode": "modify", "dry_run": dry_run, "timeout_s": 60}


def _run_dry(deleted: Any) -> dict[str, Any]:
    changes = {"added": 0, "modified": 1, "deleted": deleted}
    return {
        "status": "ok",
        "result": {"outcome": "rolled_back", "reason": "dry_run", "changes": changes},
    }


@pytest.mark.parametrize("deleted", [2, {"Walls": 2}])
async def test_a_run_modify_whose_dry_run_deletes_asks_before_the_keep(deleted: Any) -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    state.after("run", _modify(True), DOC, _run_dry(deleted))
    with pytest.raises(RiftError) as ask:
        await state.before("run", _modify(False), DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert "deletes" in ask.value.message
    assert ask.value.details["dry_run_changes"]["deleted"] == deleted
    state.confirm(ask.value.details["token"])
    await state.before("run", _modify(False), DOC)


@pytest.mark.parametrize(("answer", "code"), [(True, None), (False, "USER_DECLINED")])
async def test_a_run_modify_that_deletes_asks_through_the_form(
    answer: bool, code: str | None
) -> None:
    async def form(message: str, schema: type) -> Any:
        assert "2 deleted" in message
        return schema(go_ahead=answer)

    state = m.ModeState(mode=m.HEIMDALL, ask=form)
    state.after("run", _modify(True), DOC, _run_dry(2))
    if code is None:
        await state.before("run", _modify(False), DOC)
    else:
        with pytest.raises(RiftError) as no:
            await state.before("run", _modify(False), DOC)
        assert no.value.code == code


async def test_a_run_modify_that_deletes_nothing_is_kept_without_asking() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    state.after("run", _modify(True), DOC, _run_dry(0))
    await state.before("run", _modify(False), DOC)


async def test_a_typed_tool_whose_receipt_counts_deletions_does_not_ask() -> None:
    # edit_wall_profile always deletes the old sketch lines: a Revit cascade, not a deletion.
    state = m.ModeState(mode=m.HEIMDALL)
    dry = _tool("edit_wall_profile", True, wall=5, profile_mm=[[0, 0], [1000, 0], [0, 1000]])
    state.after("tool", dry, DOC, _dry("edit_wall_profile"))
    await state.before("tool", {**dry, "dry_run": False}, DOC)


async def test_a_batch_of_typed_tools_whose_receipt_counts_deletions_does_not_ask() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    items = [{"tool": "change_element_type", "inputs": {"elements": [1], "type": 7}}]
    dry = {"name": "batch", "inputs": {"items": items}, "dry_run": True}
    state.after("tool", dry, DOC, _dry("batch"))
    await state.before("tool", {**dry, "dry_run": False}, DOC)


async def test_a_batch_holding_a_run_modify_that_deletes_asks() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    items = [
        {"tool": "rename_family_type", "inputs": {"type": 5, "new_name": "B"}},
        {"tool": "run_modify", "inputs": {"script": "doc.Delete(ids)"}},
    ]
    dry = {"name": "batch", "inputs": {"items": items}, "dry_run": True}
    state.after("tool", dry, DOC, _dry("batch"))
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {**dry, "dry_run": False}, DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"


async def test_a_baked_tool_run_that_deletes_asks() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    dry = {"name": "baked.run", "inputs": {"name": "clean"}, "dry_run": True, "timeout_s": 120}
    state.after("tool", dry, DOC, _run_dry(4))
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {**dry, "dry_run": False}, DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert "4 deleted" in ask.value.message


async def test_removing_curtain_grid_segments_asks_adding_lines_does_not() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    remove = _tool("edit_curtain_grid", True, wall=9, operation="remove_segments", segments=[1])
    state.after("tool", remove, DOC, _dry("edit_curtain_grid", 0))
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {**remove, "dry_run": False}, DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    add = _tool("edit_curtain_grid", True, wall=9, operation="add_grid_lines", positions_mm=[500])
    state.after("tool", add, DOC, _dry("edit_curtain_grid", 0))
    await state.before("tool", {**add, "dry_run": False}, DOC)
    item = {"tool": "edit_curtain_grid", "inputs": {"wall": 9, "operation": "remove_segments"}}
    assert m.needs_agreement("tool", {"name": "batch", "inputs": {"items": [item]}}) is True


@pytest.mark.parametrize(("operation", "asks"), [("add", False), ("set", False), ("remove", True)])
async def test_set_mep_insulation_asks_only_when_it_removes(operation: str, asks: bool) -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    dry = _tool("set_mep_insulation", True, element_ids=[5], operation=operation)
    state.after("tool", dry, DOC, _dry("set_mep_insulation"))
    keep = {**dry, "dry_run": False}
    if asks:
        with pytest.raises(RiftError) as ask:
            await state.before("tool", keep, DOC)
        assert ask.value.code == "CONFIRM_IN_CHAT"
    else:
        await state.before("tool", keep, DOC)
    item = {"tool": "set_mep_insulation", "inputs": {"element_ids": [5], "operation": operation}}
    assert m.needs_agreement("tool", {"name": "batch", "inputs": {"items": [item]}}) is asks


async def test_the_question_names_up_to_ten_deleted_ids() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    samples = [{"id": 100 + i, "category": "(deleted)", "kind": "deleted"} for i in range(12)]
    samples.insert(0, {"id": 7, "category": "Walls", "kind": "modified"})
    response = _run_dry(12)
    response["result"]["changes"]["samples"] = samples
    state.after("run", _modify(True), DOC, response)
    with pytest.raises(RiftError) as ask:
        await state.before("run", _modify(False), DOC)
    assert "deleted ids: 100, 101, 102, 103, 104, 105, 106, 107, 108, 109" in ask.value.message
    assert "110" not in ask.value.message and " 7," not in ask.value.message


async def test_a_preapproved_keep_that_deletes_asks_nothing_more() -> None:
    # for_each_document: after the user's one yes, each file's keep is approved by fingerprint.
    state = m.ModeState(mode=m.HEIMDALL)
    state.after("run", _modify(True), DOC, _run_dry(2))
    tokens = state.preapprove([m.fingerprint("run", _modify(False), DOC)])
    await state.before("run", _modify(False), DOC)
    assert state.pending_approvals() == []
    state.withdraw(tokens)


async def test_loki_keeps_a_run_modify_that_deletes_without_asking() -> None:
    state = m.ModeState(mode=m.LOKI)
    state.after("run", _modify(True), DOC, _run_dry(2))
    await state.before("run", _modify(False), DOC)


# -- Loki: no guard -------------------------------------------------------------------------------


async def test_loki_keeps_at_once_and_asks_nothing() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("tool", _kept("unload_family"), {"status": "ok", "result": {"done": "closed"}})
    client = _client_in(addin, m.LOKI)
    out = await client.call(
        "tool", _tool("unload_family", False, family="Chair"), expected_document=DOC
    )
    assert out["result"]["run"]["outcome"] == "committed"
    await client.call("tool", {"name": "document.close", "inputs": {"document": "B"}})
    assert addin.calls[-1]["client"]["mode"] == "loki"


async def test_without_a_mode_the_server_sends_the_change_and_the_add_in_refuses_it() -> None:
    state = m.ModeState()
    await state.before("tool", _tool("unload_family", False, family="Chair"), DOC)
    assert state.describe()["mode"] is None


# -- found by the acceptance in Revit, 2026-10-27 ------------------------------------------------


def test_both_forms_are_schemas_the_mcp_library_sends() -> None:
    """The mode form never left: elicitation refused its Literal field, so the chat always won."""
    from mcp.server.elicitation import _validate_elicitation_schema

    _validate_elicitation_schema(m.ModeChoice)
    _validate_elicitation_schema(m.Agreement)
    assert m.ModeChoice.model_json_schema()["properties"]["mode"]["enum"] == ["heimdall", "loki"]


async def test_a_cancelled_agreement_form_falls_back_to_the_chat() -> None:
    """A cancelled form (closed, or a client that answers without the user) is not the user's no."""

    async def cancelled(_message: str, _schema: type) -> Any:
        return None

    state = m.ModeState(mode=m.HEIMDALL, ask=cancelled)
    dry = _tool("unload_family", True, family="Chair")
    state.after("tool", dry, DOC, _dry("unload_family"))
    with pytest.raises(RiftError) as ask:
        await state.before("tool", {**dry, "dry_run": False}, DOC)
    assert ask.value.code == "CONFIRM_IN_CHAT"


async def test_a_cancelled_mode_form_lets_the_chat_answer() -> None:
    async def cancelled(_message: str, _schema: type) -> Any:
        return None

    pool = ClientPool(lambda _pid: _client(FakeAddin()))
    server = build_server(pool)
    pool.modes.ask = cancelled
    out = _payload(await server.call_tool("choose_mode", {"mode": "heimdall"}))
    assert out["ok"] is True and pool.modes.chosen_by == "chat"


# -- baked commands reviewed in the chat (ADR-034 revised by ADR-037, 2026-10-30) ------------------


async def test_heimdall_asks_before_freezing_a_baked_command_but_not_before_rejecting_it() -> None:
    state = m.ModeState(mode=m.HEIMDALL)
    accept = {"name": "baked.accept", "inputs": {"id": "p1", "sha256": "ab"}}
    with pytest.raises(RiftError) as ask:
        await state.before("tool", accept, None)
    assert ask.value.code == "CONFIRM_IN_CHAT"
    assert "baked command" in ask.value.message
    state.confirm(ask.value.details["token"])
    await state.before("tool", accept, None)
    await state.before("tool", {"name": "baked.reject", "inputs": {"id": "p1"}}, None)


async def test_loki_freezes_a_baked_command_at_once() -> None:
    state = m.ModeState(mode=m.LOKI)
    await state.before(
        "tool", {"name": "baked.accept", "inputs": {"id": "p1", "sha256": "ab"}}, None
    )


# -- the mode switch in the Revit ribbon (ADR-037 revision 2026-10-30) ---------------------------


async def test_the_server_follows_a_switch_made_in_revit() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "context",
        {"status": "ok", "result": {}, "target": {"pid": 1, "generation": 1, "mode": "heimdall"}},
    )
    client = _client_in(addin, m.LOKI)
    await client.call("context", {})
    assert (client.modes.mode, client.modes.chosen_by) == ("heimdall", "revit")


async def test_a_refusal_after_a_switch_still_tells_the_server_the_new_mode() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "refused",
            "error": {"code": "MODE_CHANGED", "message": "the working mode is Heimdall"},
            "result": {"mode": "heimdall"},
            "target": {"pid": 1, "generation": 1, "mode": "heimdall"},
        },
    )
    client = _client_in(addin, m.LOKI)
    with pytest.raises(RiftError) as changed:
        await client.call("tool", _tool("rename_family_type", False, type=5), expected_document=DOC)
    assert changed.value.code == "MODE_CHANGED"
    assert client.modes.mode == "heimdall"


async def test_no_mode_held_by_the_add_in_leaves_the_servers_choice() -> None:
    state = m.ModeState(mode=m.LOKI, chosen_by="chat")
    state.sync(None)
    assert (state.mode, state.chosen_by) == ("loki", "chat")


async def test_choose_mode_sets_the_mode_on_the_revit_add_in() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("mode", {"status": "ok", "result": {"mode": "loki"}})
    pool = ClientPool(lambda _pid: _client(addin))
    server = build_server(pool)
    out = _payload(await server.call_tool("choose_mode", {"mode": "loki"}))
    assert out["ok"] is True and out["revit"] == "set"
    assert addin.calls[-1]["op"] == "mode" and addin.calls[-1]["args"] == {"mode": "loki"}


# -- ADR-054: the mode a session starts in ------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        (None, "loki"),
        ('{"activity_card": true}', "loki"),
        ('{"default_mode": "loki"}', "loki"),
        ('{"default_mode": " Heimdall "}', "heimdall"),
        ('{"default_mode": "ask"}', None),
        ('{"default_mode": "odin"}', "loki"),
        ('{"default_mode": true}', "loki"),
        ("not json", "loki"),
        ("[1, 2]", "loki"),
    ],
)
def test_a_session_starts_in_loki_unless_the_user_wrote_heimdall_or_ask(
    tmp_path: Path, written: str | None, expected: str | None
) -> None:
    if written is not None:
        (tmp_path / "config.json").write_text(written, encoding="utf-8")
    assert m.default_mode(tmp_path) == expected
    state = m.ModeState.starting(tmp_path)
    assert state.mode == expected
    assert state.chosen_by == ("default" if expected else None)


def test_the_default_mode_is_written_beside_the_other_keys_of_the_config(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text('{"activity_card": false, "sandbox_markers": ["BAC"]}', encoding="utf-8")
    assert m.set_default_mode("Heimdall", tmp_path) == config
    written = json.loads(config.read_text(encoding="utf-8"))
    assert written == {
        "activity_card": False,
        "sandbox_markers": ["BAC"],
        "default_mode": "heimdall",
    }
    m.set_default_mode("ask", tmp_path)
    assert m.default_mode(tmp_path) is None
    with pytest.raises(RiftError) as bad:
        m.set_default_mode("odin", tmp_path)
    assert bad.value.code == "BAD_REQUEST"
    assert m.default_mode(tmp_path) is None


def test_a_config_that_is_not_json_is_never_overwritten_by_the_default_mode(
    tmp_path: Path,
) -> None:
    config = tmp_path / "config.json"
    config.write_text("{ broken", encoding="utf-8")
    with pytest.raises(RiftError):
        m.set_default_mode("heimdall", tmp_path)
    assert config.read_text(encoding="utf-8") == "{ broken"


def test_the_default_mode_command_shows_and_writes_the_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from rift_mcp.cli import main

    monkeypatch.setenv("RIFT_HOME", str(tmp_path))
    assert main(["default-mode"]) == 0
    assert capsys.readouterr().out.strip() == "default_mode: loki"
    assert main(["default-mode", "heimdall"]) == 0
    assert "default_mode: heimdall" in capsys.readouterr().out
    assert m.default_mode(tmp_path) == "heimdall"
    assert main(["default-mode", "ask"]) == 0
    capsys.readouterr()
    assert main(["default-mode"]) == 0
    assert capsys.readouterr().out.strip() == "default_mode: ask"


def test_the_rules_of_heimdall_travel_with_heimdall_only() -> None:
    loki = m.ModeState(mode=m.LOKI, chosen_by="default").describe()
    assert "rules" not in loki and "choose_mode heimdall" in loki["switch"]
    heimdall = m.ModeState(mode=m.HEIMDALL, chosen_by="chat").describe()
    assert heimdall["rules"] == m.HEIMDALL_RULES and "switch" not in heimdall
    # The safety sentences that left the server instructions are in the rules.
    for sentence in (
        "confirm_change with the token only on their yes",
        "a worksharing operation, printing, answering a dialog or a change over several files",
        "DRY_RUN_FIRST",
        "PolicyError",
        "Never switch back to Loki unless the user asks",
    ):
        assert sentence in m.HEIMDALL_RULES, sentence


async def test_choose_mode_heimdall_answers_with_the_rules() -> None:
    pool = ClientPool(lambda _pid: _client(FakeAddin()), modes=m.ModeState(m.LOKI, "default"))
    server = build_server(pool)
    out = _payload(await server.call_tool("choose_mode", {"mode": "heimdall"}))
    assert out["ok"] is True and out["mode"] == "heimdall"
    assert out["rules"] == m.HEIMDALL_RULES
    assert pool.modes.chosen_by == "chat"


async def test_a_switch_to_heimdall_in_revit_brings_the_rules_with_mode_changed() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "refused",
            "error": {"code": "MODE_CHANGED", "message": "the working mode is Heimdall"},
            "result": {"mode": "heimdall"},
            "target": {"pid": 1, "generation": 1, "mode": "heimdall"},
        },
    )
    client = _client_in(addin, m.LOKI)
    with pytest.raises(RiftError) as changed:
        await client.call("tool", _tool("rename_family_type", False, type=5), expected_document=DOC)
    assert changed.value.details == {"mode": "heimdall", "rules": m.HEIMDALL_RULES}


async def test_a_switch_to_loki_in_revit_brings_no_rules() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer(
        "tool",
        {
            "status": "refused",
            "error": {"code": "MODE_CHANGED", "message": "the working mode is Loki"},
            "result": {"mode": "loki"},
            "target": {"pid": 1, "generation": 1, "mode": "loki"},
        },
    )
    client = _client_in(addin, m.HEIMDALL)
    with pytest.raises(RiftError) as changed:
        await client.call("tool", _tool("rename_family_type", True, type=5), expected_document=DOC)
    assert changed.value.code == "MODE_CHANGED"
    assert changed.value.details == {"mode": "loki"}


async def test_a_default_loki_session_sends_the_mode_from_its_first_request(tmp_path: Path) -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    addin.answer("context", {"status": "ok", "result": {}})
    client = _client(addin)
    client.modes = m.ModeState.starting(tmp_path)
    await client.call("context", {})
    assert addin.calls[-1]["client"]["mode"] == "loki"
