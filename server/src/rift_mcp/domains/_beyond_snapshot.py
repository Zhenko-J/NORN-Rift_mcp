# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Snapshots of a model state and their comparison (M8 fragment ``beyond``, ADR-043).

A snapshot is a bounded, deterministic description of a document, or of a scope of it, read
through typed tools (``snapshot_elements`` page by page, ``list_views``, ``list_sheets``,
``list_schedules``, ``get_schedule_definition``, ``list_project_parameters``,
``get_warnings_summary``) and written by the server as one JSON file in a folder the user chose.
Elements and types are keyed by their UniqueId, so that two snapshots of the same model (the same
file later, or a copy of it) can be compared; two unrelated files share no UniqueId and compare
as everything removed and everything added.

The comparison is pure Python over two snapshots (or a snapshot and the live model read again with
the same scope): added, removed and changed elements, with the changed fields and parameters and
the distance an element moved, grouped by category, one page at a time.

Nothing here changes the model. Limits: :data:`DEFAULT_MAX_ELEMENTS` elements (at most
:data:`MAX_ELEMENTS`) and a wall-clock budget per snapshot; a page of elements is small enough to
stay inline (under the add-in's 700 KiB result threshold), and a page that was journaled anyway is
read back with ``result_ref``.

Import rule (ADR-043): this helper is imported lazily by the fragment; it may import RIFT modules.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..errors import RiftError
from ..tools.typed import call_typed, check_read_path, read_result_ref

FORMAT = "rift-snapshot"
VERSION = 1
#: Elements per page when every parameter is read (keeps a page under the inline threshold).
PAGE_ALL_PARAMETERS = 200
#: Elements per page when only some parameters (or none) are read.
PAGE_FEW_PARAMETERS = 1000
DEFAULT_MAX_ELEMENTS = 20_000
MAX_ELEMENTS = 100_000
DEFAULT_BUDGET_S = 600
MAX_BUDGET_S = 3600
#: Schedules whose full definition is read (the others keep list_schedules' summary).
MAX_SCHEDULE_DEFINITIONS = 200
#: A snapshot file read back is at most this big.
MAX_FILE_BYTES = 512 * 1024 * 1024
#: Records listed per document-level section of a comparison (views, sheets...).
MAX_RECORDS = 500
#: Parameters listed per changed element.
MAX_PARAMETERS_LISTED = 50
SECTIONS = (
    "elements",
    "types",
    "views",
    "sheets",
    "schedules",
    "project_parameters",
    "warnings",
)
KINDS = ("added", "removed", "changed")

Clock = Callable[[], float]


# -- reading the model ------------------------------------------------------------------------


async def typed_read(
    client: Any,
    name: str,
    inputs: dict[str, Any],
    expected_document: str | None,
    timeout_s: int,
) -> tuple[Any, Any]:
    """One typed read; a result the add-in journaled (``result_ref``) is read back here."""
    out = await call_typed(
        client,
        name,
        False,
        {**inputs, "expected_document": expected_document, "timeout_s": timeout_s},
    )
    result = out.get("result")
    if result is None and out.get("result_ref"):
        result = read_result_ref(str(out["result_ref"]))["result"]
    return result, out.get("target")


def normalise_scope(
    categories: list[str] | None = None,
    view: int | str | None = None,
    level: int | str | None = None,
    element_ids: list[int] | None = None,
    selection: bool = False,
) -> dict[str, Any]:
    """The scope recorded in a snapshot (and replayed to read the live model the same way)."""
    scope: dict[str, Any] = {}
    if categories:
        scope["categories"] = sorted({str(c) for c in categories})
    if view not in (None, ""):
        scope["view"] = view
    if level not in (None, ""):
        scope["level"] = level
    if element_ids:
        scope["element_ids"] = sorted({int(i) for i in element_ids})
    if selection:
        scope["selection"] = True
    return scope


async def read_elements(
    client: Any,
    *,
    kind: str,
    scope: dict[str, Any],
    parameters: list[str] | None,
    geometry: bool,
    max_elements: int,
    deadline: float,
    expected_document: str | None,
    timeout_s: int,
    clock: Clock = time.monotonic,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any] | None]:
    """Every element (or type) of the scope, page by page, within ``max_elements`` and the
    budget. Returns the rows, the coverage and the document the add-in read."""
    size = PAGE_ALL_PARAMETERS if parameters is None else PAGE_FEW_PARAMETERS
    rows: list[dict[str, Any]] = []
    offset, total, stopped, document = 0, 0, None, None
    while True:
        if clock() > deadline:
            stopped = "budget"
            break
        limit = min(size, max_elements - len(rows))
        if limit <= 0:
            stopped = "max_elements"
            break
        inputs: dict[str, Any] = {
            "kind": kind,
            "parameters": parameters,
            "geometry": geometry,
            "limit": limit,
            "offset": offset,
        }
        if kind == "instances":
            for key in ("view", "level", "element_ids"):
                if key in scope:
                    inputs[key] = scope[key]
        if scope.get("categories"):
            inputs["categories"] = scope["categories"]
        page, _target = await typed_read(
            client, "snapshot_elements", inputs, expected_document, timeout_s
        )
        if not isinstance(page, dict):
            raise RiftError("INTERNAL", "snapshot_elements answered no page")
        document = page.get("document") or document
        total = int(page.get("total") or 0)
        rows.extend(page.get("elements") or [])
        if page.get("next_offset") is None:
            break
        offset = int(page["next_offset"])
    coverage = {
        "total": total,
        "read": len(rows),
        "complete": stopped is None and len(rows) >= total,
        "stopped_by": stopped,
    }
    return rows, coverage, document


async def selection_ids(
    client: Any, expected_document: str | None, timeout_s: int, cap: int
) -> list[int]:
    """The ids selected in Revit (the document shown), at most ``cap``."""
    ids: list[int] = []
    offset = 0
    while len(ids) < cap:
        page, _ = await typed_read(
            client,
            "get_selection",
            {"limit": min(5000, cap - len(ids)), "offset": offset},
            expected_document,
            timeout_s,
        )
        ids.extend(int(e["id"]) for e in (page or {}).get("elements") or [])
        if not page or page.get("next_offset") is None:
            break
        offset = int(page["next_offset"])
    return ids


def _keyed(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        uid = str(row.get("unique_id") or row.get("id"))
        out[uid] = {k: v for k, v in row.items() if k != "unique_id"}
    return dict(sorted(out.items()))


async def take(
    client: Any,
    *,
    scope: dict[str, Any],
    parameters: list[str] | None = None,
    sections: list[str] | None = None,
    geometry: bool = True,
    max_elements: int = DEFAULT_MAX_ELEMENTS,
    budget_s: int = DEFAULT_BUDGET_S,
    expected_document: str | None = None,
    timeout_s: int = 120,
    clock: Clock = time.monotonic,
    now: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """A snapshot in its full form (parameters with storage, read-only flag and reference)."""
    wanted = list(SECTIONS) if not sections else [s for s in SECTIONS if s in sections]
    unknown = sorted(set(sections or ()) - set(SECTIONS))
    if unknown:
        raise RiftError("BAD_REQUEST", f"unknown sections {unknown}: choose among {SECTIONS}")
    if not 1 <= max_elements <= MAX_ELEMENTS:
        raise RiftError("BAD_REQUEST", f"max_elements is between 1 and {MAX_ELEMENTS}")
    if not 1 <= budget_s <= MAX_BUDGET_S:
        raise RiftError("BAD_REQUEST", f"budget_s is between 1 and {MAX_BUDGET_S}")
    deadline = clock() + budget_s
    scope = dict(scope)
    if scope.pop("selection", False):
        ids = await selection_ids(client, expected_document, timeout_s, max_elements)
        if not ids:
            raise RiftError("BAD_REQUEST", "nothing is selected in Revit")
        scope["element_ids"] = sorted(set(ids) | set(scope.get("element_ids") or []))
        scope["from_selection"] = True
    snap: dict[str, Any] = {
        "format": FORMAT,
        "version": VERSION,
        "taken_utc": (now() if now else datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "document": None,
        "scope": scope,
        "parameters": sorted(set(parameters)) if parameters is not None else None,
        "sections": wanted,
        "geometry": geometry,
        "limits": {"max_elements": max_elements, "budget_s": budget_s},
        "coverage": {},
    }
    for kind, section in (("instances", "elements"), ("types", "types")):
        if section not in wanted:
            continue
        rows, coverage, document = await read_elements(
            client,
            kind=kind,
            scope=scope if kind == "instances" else {"categories": scope.get("categories")},
            parameters=snap["parameters"],
            geometry=geometry,
            max_elements=max_elements,
            deadline=deadline,
            expected_document=expected_document,
            timeout_s=timeout_s,
            clock=clock,
        )
        snap[section] = _keyed(rows)
        snap["coverage"][section] = coverage
        snap["document"] = snap["document"] or document
    for section, tool, inputs in (
        ("views", "list_views", {}),
        ("sheets", "list_sheets", {}),
        ("schedules", "list_schedules", {}),
        ("project_parameters", "list_project_parameters", {}),
        ("warnings", "get_warnings_summary", {"sample": 5}),
    ):
        if section not in wanted:
            continue
        if clock() > deadline:
            snap["coverage"][section] = {"complete": False, "stopped_by": "budget"}
            continue
        value, _ = await typed_read(client, tool, inputs, expected_document, timeout_s)
        snap[section] = value
    if "schedules" in wanted and isinstance(snap.get("schedules"), list):
        read = 0
        for item in snap["schedules"]:
            if read >= MAX_SCHEDULE_DEFINITIONS or clock() > deadline:
                break
            try:
                value, _ = await typed_read(
                    client,
                    "get_schedule_definition",
                    {"schedule": item.get("id")},
                    expected_document,
                    timeout_s,
                )
            except RiftError as exc:
                item["definition_error"] = exc.message
                continue
            item["definition"] = value
            read += 1
        total = len(snap["schedules"])
        snap["coverage"]["schedules"] = {
            "total": total,
            "definitions": read,
            "complete": read >= total,
            "stopped_by": None if read >= total else "limit_or_budget",
        }
    return snap


# -- the file ---------------------------------------------------------------------------------


def compact_parameters(params: dict[str, Any]) -> dict[str, Any]:
    """{name: raw value, or [raw, display] when the display says more}: what a file keeps."""
    out: dict[str, Any] = {}
    for key, entry in params.items():
        if isinstance(entry, dict):
            out[key] = [entry.get("v"), entry["d"]] if "d" in entry else entry.get("v")
        else:
            out[key] = entry
    return out


def compact(snapshot: dict[str, Any]) -> dict[str, Any]:
    """The snapshot as written: storage, read-only flags and references dropped (they serve a
    live revert only, and are read again then)."""
    out = dict(snapshot)
    for section in ("elements", "types"):
        rows = snapshot.get(section)
        if isinstance(rows, dict):
            out[section] = {
                uid: {
                    **row,
                    "parameters": compact_parameters(row.get("parameters") or {}),
                }
                for uid, row in rows.items()
            }
    return out


def dumps(snapshot: dict[str, Any]) -> str:
    """Deterministic text: keys sorted, one value per line, UTF-8 kept readable."""
    return json.dumps(compact(snapshot), ensure_ascii=False, sort_keys=True, indent=0)


def default_stem(snapshot: dict[str, Any]) -> str:
    title = str(((snapshot.get("document") or {}).get("title")) or "model")
    stamp = str(snapshot.get("taken_utc") or "").replace(":", "").replace("-", "")
    return f"{title} snapshot {stamp}".strip()


def load(path: str) -> dict[str, Any]:
    """A snapshot file the user named: absolute ``.json``, present, small enough, of this
    format."""
    checked = Path(check_read_path(path, (".json",)))
    size = checked.stat().st_size
    if size > MAX_FILE_BYTES:
        raise RiftError("BAD_REQUEST", f"{checked} is larger than {MAX_FILE_BYTES} bytes")
    try:
        data = json.loads(checked.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RiftError("BAD_REQUEST", f"{checked} is not a JSON snapshot: {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise RiftError("BAD_REQUEST", f"{checked} is not a RIFT snapshot (format {FORMAT})")
    if int(data.get("version") or 0) > VERSION:
        raise RiftError("BAD_REQUEST", f"{checked} is a newer snapshot format than this RIFT")
    data["path"] = str(checked)
    return data


# -- comparing --------------------------------------------------------------------------------


def pair(entry: Any) -> tuple[Any, Any]:
    """(raw, display) of a parameter in either form (full dict, [raw, display], or raw)."""
    if isinstance(entry, dict):
        return entry.get("v"), entry.get("d")
    if isinstance(entry, list) and len(entry) == 2:
        return entry[0], entry[1]
    return entry, None


def _number(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


def same_value(a: Any, b: Any) -> bool:
    """Whether two parameter values are the same: numbers within a rounding tolerance; element
    ids or enumerations whose displayed text is the same (ids differ between copies of a file)."""
    (va, da), (vb, db) = pair(a), pair(b)
    if _number(va) and _number(vb):
        if abs(float(va) - float(vb)) <= max(1e-3, 1e-9 * max(abs(va), abs(vb))):
            return True
        both_ints = isinstance(va, int) and isinstance(vb, int)
        return both_ints and da is not None and da == db
    return va == vb


def shown(entry: Any) -> Any:
    raw, display = pair(entry)
    return display if display is not None else raw


def _position(row: dict[str, Any]) -> list[list[float]] | None:
    if row.get("point_mm"):
        return [row["point_mm"]]
    if row.get("curve_mm"):
        return list(row["curve_mm"])
    box = row.get("bbox_mm")
    if box and len(box) == 2:
        return [[(box[0][i] + box[1][i]) / 2 for i in range(3)]]
    return None


def moved_mm(before: dict[str, Any], after: dict[str, Any]) -> float | None:
    """How far an element moved: its location point, the farther end of its location curve, or
    the centre of its bounding box. None when either side has no position."""
    a, b = _position(before), _position(after)
    if not a or not b or len(a) != len(b):
        return None
    return round(max(math.dist(p, q) for p, q in zip(a, b, strict=True)), 1)


def _size(row: dict[str, Any]) -> list[float] | None:
    box = row.get("bbox_mm")
    if not box or len(box) != 2:
        return None
    return [round(box[1][i] - box[0][i], 1) for i in range(3)]


FIELDS = ("name", "category", "class", "type", "family", "level")


def element_changes(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    tolerance_mm: float,
    ignore: frozenset[str],
) -> dict[str, Any] | None:
    """What changed on one element present in both states, or None."""
    fields = [
        {"field": f, "before": before.get(f), "after": after.get(f)}
        for f in FIELDS
        if before.get(f) != after.get(f)
    ]
    ra, rb = before.get("rotation_deg"), after.get("rotation_deg")
    if _number(ra) and _number(rb) and abs(float(ra) - float(rb)) > 0.01:
        fields.append({"field": "rotation_deg", "before": ra, "after": rb})
    sa, sb = _size(before), _size(after)
    if sa and sb and max(abs(x - y) for x, y in zip(sa, sb, strict=True)) > tolerance_mm:
        fields.append({"field": "size_mm", "before": sa, "after": sb})
    moved = moved_mm(before, after)
    moved = moved if moved is not None and moved > tolerance_mm else None
    pa, pb = before.get("parameters") or {}, after.get("parameters") or {}
    params = []
    for key in sorted(set(pa) | set(pb)):
        if key in ignore:
            continue
        if key in pa and key in pb and same_value(pa[key], pb[key]):
            continue
        params.append(
            {
                "name": key,
                "before": shown(pa[key]) if key in pa else None,
                "after": shown(pb[key]) if key in pb else None,
            }
        )
    if not fields and not params and moved is None:
        return None
    return {"fields": fields, "parameters": params, "moved_mm": moved}


def _identity(uid: str, row: dict[str, Any]) -> dict[str, Any]:
    out = {"unique_id": uid, "id": row.get("id"), "category": row.get("category")}
    for key in ("name", "type"):
        if row.get(key) is not None:
            out[key] = row.get(key)
    return out


_ORDER = {"removed": 0, "added": 1, "changed": 2}


def diff_rows(
    section: str,
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    tolerance_mm: float,
    ignore: frozenset[str],
    categories: set[str] | None,
    kinds: set[str],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, int]]]:
    """The element (or type) changes between two states, sorted by category, kind and name, and
    the counts by category."""
    changes: list[dict[str, Any]] = []
    counts: dict[str, dict[str, int]] = {}

    def count(cat: str, kind: str) -> None:
        bucket = counts.setdefault(cat, {"added": 0, "removed": 0, "changed": 0, "moved": 0})
        bucket[kind] += 1

    for uid in sorted(set(before) | set(after)):
        b, a = before.get(uid), after.get(uid)
        row = a if a is not None else b
        cat = str((row or {}).get("category") or "(none)")
        if categories and cat not in categories:
            continue
        if b is None and a is not None:
            kind, detail = "added", None
        elif a is None and b is not None:
            kind, detail = "removed", None
        else:
            detail = element_changes(b or {}, a or {}, tolerance_mm=tolerance_mm, ignore=ignore)
            if detail is None:
                continue
            kind = "changed"
        count(cat, kind)
        if detail and detail.get("moved_mm") is not None:
            count(cat, "moved")
        if kind not in kinds:
            continue
        entry = {"section": section, "kind": kind, **_identity(uid, row or {})}
        if detail:
            params = detail["parameters"]
            entry["fields"] = detail["fields"]
            entry["parameters"] = params[:MAX_PARAMETERS_LISTED]
            if len(params) > MAX_PARAMETERS_LISTED:
                entry["parameters_more"] = len(params) - MAX_PARAMETERS_LISTED
            entry["moved_mm"] = detail["moved_mm"]
        changes.append(entry)
    changes.sort(
        key=lambda c: (
            str(c.get("category")),
            _ORDER[c["kind"]],
            str(c.get("name")),
            c["unique_id"],
        )
    )
    return changes, dict(sorted(counts.items()))


def diff_records(
    before: Any, after: Any, key: str, fields: tuple[str, ...], label: str = "name"
) -> dict[str, Any]:
    """Added, removed and changed records of a document-level list (views, sheets...)."""
    if not isinstance(before, list) or not isinstance(after, list):
        return {"compared": False}
    a = {str(r.get(key)): r for r in before if isinstance(r, dict)}
    b = {str(r.get(key)): r for r in after if isinstance(r, dict)}
    added = [{key: k, label: b[k].get(label)} for k in sorted(set(b) - set(a))]
    removed = [{key: k, label: a[k].get(label)} for k in sorted(set(a) - set(b))]
    changed = []
    for k in sorted(set(a) & set(b)):
        diffs = [
            {"field": f, "before": a[k].get(f), "after": b[k].get(f)}
            for f in fields
            if a[k].get(f) != b[k].get(f)
        ]
        if diffs:
            changed.append({key: k, label: b[k].get(label), "fields": diffs})
    out: dict[str, Any] = {
        "compared": True,
        "counts": {"added": len(added), "removed": len(removed), "changed": len(changed)},
        "added": added[:MAX_RECORDS],
        "removed": removed[:MAX_RECORDS],
        "changed": changed[:MAX_RECORDS],
    }
    if max(len(added), len(removed), len(changed)) > MAX_RECORDS:
        out["truncated"] = True
    return out


def _schedule_fields(rows: Any) -> Any:
    if not isinstance(rows, list):
        return rows
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        r = dict(r)
        definition = r.pop("definition", None)
        if isinstance(definition, dict):
            r["definition"] = json.dumps(definition, sort_keys=True, ensure_ascii=False)
        out.append(r)
    return out


def diff_warnings(before: Any, after: Any) -> dict[str, Any]:
    if not isinstance(before, dict) or not isinstance(after, dict):
        return {"compared": False}
    a = {g.get("description"): int(g.get("count") or 0) for g in before.get("groups") or []}
    b = {g.get("description"): int(g.get("count") or 0) for g in after.get("groups") or []}
    deltas = [
        {"description": d, "before": a.get(d, 0), "after": b.get(d, 0)}
        for d in sorted(set(a) | set(b), key=str)
        if a.get(d, 0) != b.get(d, 0)
    ]
    return {
        "compared": True,
        "total_before": before.get("total"),
        "total_after": after.get("total"),
        "changed": deltas[:MAX_RECORDS],
    }


def diff_document(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Document-level changes: views, sheets, schedules, project parameters, warnings."""
    out: dict[str, Any] = {}
    if "views" in before or "views" in after:
        out["views"] = diff_records(
            before.get("views"),
            after.get("views"),
            "id",
            ("name", "view_type", "template", "sheet", "scale"),
        )
    if "sheets" in before or "sheets" in after:
        out["sheets"] = diff_records(
            before.get("sheets"),
            after.get("sheets"),
            "id",
            ("number", "name", "placeholder", "titleblock", "views", "schedules"),
        )
    if "schedules" in before or "schedules" in after:
        out["schedules"] = diff_records(
            _schedule_fields(before.get("schedules")),
            _schedule_fields(after.get("schedules")),
            "id",
            ("name", "category", "fields", "itemized", "filters", "sort_group", "definition"),
        )
    if "project_parameters" in before or "project_parameters" in after:
        out["project_parameters"] = diff_records(
            before.get("project_parameters"),
            after.get("project_parameters"),
            "name",
            ("binding", "shared", "guid", "categories", "data_type", "group"),
        )
    if "warnings" in before or "warnings" in after:
        out["warnings"] = diff_warnings(before.get("warnings"), after.get("warnings"))
    return out


def compare(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    tolerance_mm: float = 0.5,
    ignore_parameters: list[str] | None = None,
    categories: list[str] | None = None,
    kinds: list[str] | None = None,
) -> dict[str, Any]:
    """The whole comparison (every change, unpaged): summary, changes, document-level diffs."""
    if tolerance_mm < 0:
        raise RiftError("BAD_REQUEST", "tolerance_mm is 0 or more")
    chosen = set(kinds or KINDS)
    if chosen - set(KINDS):
        raise RiftError("BAD_REQUEST", f"kinds are among {KINDS}")
    ignore = frozenset(ignore_parameters or ())
    cats = set(categories) if categories else None
    changes: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    for section in ("elements", "types"):
        rows_a, rows_b = before.get(section), after.get(section)
        if not isinstance(rows_a, dict) or not isinstance(rows_b, dict):
            continue
        found, counts = diff_rows(
            section,
            rows_a,
            rows_b,
            tolerance_mm=tolerance_mm,
            ignore=ignore,
            categories=cats,
            kinds=chosen,
        )
        changes.extend(found)
        totals = {k: sum(c[k] for c in counts.values()) for k in (*KINDS, "moved")}
        summary[section] = {"totals": totals, "by_category": counts}
    warnings = []
    for side, snap in (("before", before), ("after", after)):
        for section, cov in (snap.get("coverage") or {}).items():
            if isinstance(cov, dict) and cov.get("complete") is False:
                warnings.append(
                    f"the {side} snapshot did not read every {section} "
                    f"(stopped by {cov.get('stopped_by')}): changes beyond it are not seen"
                )
    if before.get("scope") != after.get("scope"):
        warnings.append("the two snapshots have different scopes: compare like with like")
    if before.get("parameters") != after.get("parameters"):
        warnings.append("the two snapshots read different parameters")
    return {
        "summary": summary,
        "changes": changes,
        "document": diff_document(before, after),
        "warnings": warnings,
    }


def page_of(items: list[dict[str, Any]], limit: int, offset: int) -> dict[str, Any]:
    if not 1 <= limit <= 5000:
        raise RiftError("BAD_REQUEST", "limit must be between 1 and 5000")
    if offset < 0:
        raise RiftError("BAD_REQUEST", "offset must be 0 or more")
    rows = items[offset : offset + limit]
    more = offset + len(rows) < len(items)
    return {
        "changes": rows,
        "total": len(items),
        "offset": offset,
        "limit": limit,
        "returned": len(rows),
        "truncated": more,
        "next_offset": offset + len(rows) if more else None,
        "order": "category, kind, name",
    }


def describe_state(snap: dict[str, Any]) -> dict[str, Any]:
    return {
        "path": snap.get("path"),
        "document": snap.get("document"),
        "taken_utc": snap.get("taken_utc"),
        "elements": len(snap.get("elements") or {}),
        "types": len(snap.get("types") or {}),
        "coverage": snap.get("coverage"),
    }
