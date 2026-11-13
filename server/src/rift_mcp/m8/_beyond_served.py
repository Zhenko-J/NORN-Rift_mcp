# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Served tools of the ``beyond`` fragment (ADR-043): ``snapshot_model``, ``compare_snapshots``
and ``revert_to_snapshot``. The model is read through typed tools; files are read and written
here, in folders the user chose (never RIFT's own); a revert goes through ``batch`` (dry run,
receipt, one undo entry, Heimdall's agreement before a deletion)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..errors import RiftError
from . import _beyond_snapshot as snap


def _write(folder: str, stem: str, text: str, overwrite: bool) -> Path:
    from ..tools.files import output_path

    path = output_path(folder, stem, ".json", overwrite)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


async def snapshot_model(
    client: Any,
    *,
    folder: str,
    name: str | None = None,
    categories: list[str] | None = None,
    view: int | str | None = None,
    level: int | str | None = None,
    element_ids: list[int] | None = None,
    selection: bool = False,
    parameters: list[str] | None = None,
    sections: list[str] | None = None,
    geometry: bool = True,
    max_elements: int = snap.DEFAULT_MAX_ELEMENTS,
    budget_s: int = snap.DEFAULT_BUDGET_S,
    overwrite: bool = False,
    expected_document: str | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    from ..tools.files import output_path

    if name:
        # Refused before reading anything when the file exists and overwrite is false.
        output_path(folder, name, ".json", overwrite)
    else:
        output_path(folder, "probe", ".json", True)  # the folder rules only
    scope = snap.normalise_scope(categories, view, level, element_ids, selection)
    state = await snap.take(
        client,
        scope=scope,
        parameters=parameters,
        sections=sections,
        geometry=geometry,
        max_elements=max_elements,
        budget_s=budget_s,
        expected_document=expected_document,
        timeout_s=timeout_s,
    )
    text = snap.dumps(state)
    path = _write(folder, name or snap.default_stem(state), text, overwrite)
    return {
        "ok": True,
        "path": str(path),
        "bytes": len(text.encode("utf-8")),
        "document": state.get("document"),
        "taken_utc": state["taken_utc"],
        "scope": state["scope"],
        "sections": state["sections"],
        "counts": {
            s: len(state[s]) if isinstance(state.get(s), dict | list) else None
            for s in state["sections"]
            if s != "warnings"
        },
        "coverage": state["coverage"],
        "model_changed": False,
        "next": "compare_snapshots with before set to this path (after: another snapshot, or "
        "nothing for the live model)",
    }


async def _live_like(
    client: Any,
    before: dict[str, Any],
    *,
    expected_document: str | None,
    max_elements: int | None,
    budget_s: int,
    timeout_s: int,
) -> dict[str, Any]:
    """The live model read with the scope, parameters and sections of ``before``."""
    scope = dict(before.get("scope") or {})
    scope.pop("from_selection", None)
    limits = before.get("limits") or {}
    return await snap.take(
        client,
        scope=scope,
        parameters=before.get("parameters"),
        sections=list(before.get("sections") or snap.SECTIONS),
        geometry=bool(before.get("geometry", True)),
        max_elements=int(max_elements or limits.get("max_elements") or snap.DEFAULT_MAX_ELEMENTS),
        budget_s=budget_s,
        expected_document=expected_document,
        timeout_s=timeout_s,
    )


async def compare_snapshots(
    client: Any,
    *,
    before: str,
    after: str | None = None,
    categories: list[str] | None = None,
    kinds: list[str] | None = None,
    tolerance_mm: float = 0.5,
    ignore_parameters: list[str] | None = None,
    limit: int = 100,
    offset: int = 0,
    save_to: str | None = None,
    overwrite: bool = False,
    max_elements: int | None = None,
    budget_s: int = snap.DEFAULT_BUDGET_S,
    expected_document: str | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    if save_to is not None:
        from ..tools.files import output_path

        output_path(save_to, "probe", ".json", True)
    old = snap.load(before)
    if after:
        new = snap.load(after)
        live = False
    else:
        new = await _live_like(
            client,
            old,
            expected_document=expected_document,
            max_elements=max_elements,
            budget_s=budget_s,
            timeout_s=timeout_s,
        )
        new["path"] = None
        live = True
    diff = snap.compare(
        old,
        new,
        tolerance_mm=tolerance_mm,
        ignore_parameters=ignore_parameters,
        categories=categories,
        kinds=kinds,
    )
    out: dict[str, Any] = {
        "ok": True,
        "before": snap.describe_state(old),
        "after": {**snap.describe_state(new), "live": live},
        "summary": diff["summary"],
        "document": diff["document"],
        "warnings": diff["warnings"],
        **snap.page_of(diff["changes"], limit, offset),
        "model_changed": False,
    }
    if live:
        out["note"] = (
            "each page reads the live model again; for a large comparison take snapshot_model "
            "of the current state and compare the two files, or pass save_to"
        )
    if save_to is not None:
        stem = "comparison " + str(new.get("taken_utc") or "").replace(":", "").replace("-", "")
        full = {
            "format": "rift-snapshot-comparison",
            "before": out["before"],
            "after": out["after"],
            **diff,
        }
        path = _write(
            save_to,
            stem,
            json.dumps(full, ensure_ascii=False, sort_keys=True, indent=0),
            overwrite,
        )
        out["saved_to"] = str(path)
    return out


# -- revert -----------------------------------------------------------------------------------

#: Parameter values a revert sets at most in one call.
MAX_REVERT_VALUES = 5000
#: Elements a revert deletes at most in one call.
MAX_REVERT_DELETES = 2000


def restorable(old: Any, live_entry: dict[str, Any]) -> tuple[bool, Any, str | None]:
    """Whether a parameter can be set back to ``old`` (from a snapshot), the value to send to
    ``set_element_parameters``, and why not when it cannot."""
    if live_entry.get("ro"):
        return False, None, "read-only"
    storage = live_entry.get("s")
    raw, display = snap.pair(old)
    if storage == "String":
        return True, "" if raw is None else str(raw), None
    if storage == "Integer":
        if isinstance(raw, bool) or not isinstance(raw, int):
            return False, None, "no integer value recorded"
        return True, raw, None
    if storage == "ElementId":
        if raw is not None and not isinstance(raw, int):
            return False, None, "no element id recorded"
        return True, raw, None
    if storage == "Double":
        # Lengths are recorded in mm and sent back as mm; other numbers go back as the text
        # Revit displayed, which its value parser reads in the project's units.
        live_raw, live_display = snap.pair(live_entry)
        if _is_length(live_entry) and isinstance(raw, int | float):
            return True, float(raw), None
        if isinstance(display, str) and display.strip():
            return True, display, None
        if live_raw is not None and live_display is None and isinstance(raw, int | float):
            return True, float(raw), None
        return False, None, "no displayed value recorded for a number with units"
    return False, None, f"storage {storage} is not restored"


def _is_length(entry: dict[str, Any]) -> bool:
    return entry.get("u") == "mm"


async def revert_to_snapshot(
    client: Any,
    *,
    snapshot: str,
    expected_document: str,
    dry_run: bool = True,
    restore_parameters: bool = True,
    delete_added: bool = False,
    categories: list[str] | None = None,
    budget_s: int = snap.DEFAULT_BUDGET_S,
    timeout_s: int = 300,
) -> dict[str, Any]:
    """Puts back what a snapshot recorded, as far as Revit's API allows: parameter values of
    elements and types present in both states, and (only with ``delete_added``) deletes the
    elements added since. One ``batch``: dry run by default, one undo entry when kept."""
    from ..tools.typed import call_typed

    if not (expected_document or "").strip():
        raise RiftError(
            "EXPECTED_DOCUMENT_REQUIRED", "pass expected_document: the document to put back"
        )
    old = snap.load(snapshot)
    live = await _live_like(
        client,
        old,
        expected_document=expected_document,
        max_elements=None,
        budget_s=budget_s,
        timeout_s=min(timeout_s, 300),
    )
    cats = set(categories) if categories else None
    values: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    deletes: list[int] = []
    not_revertable = {"removed": 0, "moved": 0, "fields": 0}
    removed_sample: list[dict[str, Any]] = []
    for section in ("elements", "types"):
        rows_old, rows_new = old.get(section), live.get(section)
        if not isinstance(rows_old, dict) or not isinstance(rows_new, dict):
            continue
        for uid in sorted(set(rows_old) | set(rows_new)):
            a, b = rows_old.get(uid), rows_new.get(uid)
            row = b if b is not None else a
            if cats and str((row or {}).get("category")) not in cats:
                continue
            if a is None and b is not None:
                if section == "elements":
                    deletes.append(int(b["id"]))
                continue
            if b is None and a is not None:
                not_revertable["removed"] += 1
                if len(removed_sample) < 20:
                    removed_sample.append({"unique_id": uid, **snap._identity(uid, a)})
                continue
            detail = snap.element_changes(a or {}, b or {}, tolerance_mm=0.5, ignore=frozenset())
            if detail is None:
                continue
            if detail["moved_mm"] is not None:
                not_revertable["moved"] += 1
            not_revertable["fields"] += sum(
                1 for f in detail["fields"] if f["field"] not in ("rotation_deg", "size_mm")
            )
            if not restore_parameters:
                continue
            pa, pb = (a or {}).get("parameters") or {}, (b or {}).get("parameters") or {}
            for p in detail["parameters"]:
                key = p["name"]
                if key not in pa or key not in pb:
                    skipped.append({"id": b["id"], "parameter": key, "why": "missing on one side"})
                    continue
                ok, value, why = restorable(pa[key], pb[key])
                if not ok:
                    skipped.append({"id": b["id"], "parameter": key, "why": why})
                    continue
                # The reference (BIP name or GUID:...) names the very parameter read; a name
                # alone could find another one of the same name.
                ref = pb[key].get("ref") if isinstance(pb[key], dict) else None
                name = ref or key.split(" [", 1)[0]
                values.append({"id": int(b["id"]), "parameter": name, "value": value})
    if not delete_added:
        kept_added = len(deletes)
        deletes = []
    else:
        kept_added = 0
    if len(values) > MAX_REVERT_VALUES or len(deletes) > MAX_REVERT_DELETES:
        raise RiftError(
            "BAD_REQUEST",
            f"the revert would set {len(values)} values and delete {len(deletes)} elements "
            f"(at most {MAX_REVERT_VALUES} and {MAX_REVERT_DELETES}): narrow it with categories",
        )
    plan = {
        "set_values": len(values),
        "delete_added": len(deletes),
        "added_left_in_place": kept_added,
        "skipped_values": len(skipped),
        "not_revertable": {**not_revertable, "removed_sample": removed_sample},
    }
    base = {
        "ok": True,
        "snapshot": snap.describe_state(old),
        "plan": plan,
        "skipped": skipped[:200],
        "cannot_revert": "elements removed since the snapshot cannot be recreated; moved elements "
        "and changed type, level or name are reported, not put back (only parameter values are "
        "restored; a type change goes back through its Type parameter when Revit allows it)",
    }
    if not values and not deletes:
        return {**base, "outcome": "nothing_to_revert", "model_changed": False}
    items: list[dict[str, Any]] = []
    if deletes:
        items.append({"tool": "delete_elements", "inputs": {"element_ids": sorted(deletes)}})
    if values:
        items.append(
            {
                "tool": "set_element_parameters",
                "inputs": {"items": sorted(values, key=lambda v: (v["id"], v["parameter"]))},
            }
        )
    out = await call_typed(
        client,
        "batch",
        True,
        {
            "items": items,
            "expected_document": expected_document,
            "dry_run": dry_run,
            "timeout_s": timeout_s,
        },
    )
    return {
        **base,
        "batch": {k: out.get(k) for k in ("outcome", "reason", "dry_run", "history_id", "changes")},
        "result": out.get("result"),
        "model_changed": not dry_run,
        "next": "call again with dry_run false and the same arguments to keep it"
        if dry_run
        else "record_change the reason",
    }
