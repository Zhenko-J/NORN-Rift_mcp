# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""``import_parameters`` (ADR-043, domain ``know``): parameter values from a CSV or XLSX file the
user named, written through the typed write path.

The server reads the file; Revit never does. Rows are matched to elements by a key column (element
id, UniqueId, or the value of a parameter such as Mark or Sheet Number) with the typed read
``find_elements_by_key``; the current values are read with ``get_element_parameters``; every cell is
checked here (parameter found, writable, value of the right kind) and only the cells that change
something are sent, in ONE ``set_element_parameters`` call: one transaction, one undo entry, a dry
run by default with its change receipt, and Heimdall's rules (dry run first, the agreement above a
thousand elements) applied by the client as for any typed write. A ``Type: <name>`` column (what
``export_elements_csv`` writes for type parameters) sets the parameter of the element's type.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ._know_tables import EXTENSIONS, TableError, read_table

#: Columns ``export_elements_csv`` writes beside the parameters: never applied.
EXPORT_COLUMNS = frozenset({"id", "name", "category", "type_id"})
TYPE_PREFIX = "Type: "
MAX_ROWS = 10_000
#: Elements whose parameters are read per call, keys resolved per call.
PARAM_CHUNK = 200
KEY_CHUNK = 5000
#: Rows detailed in the answer (the counts always cover every row).
DETAIL_ROWS = 200

_NUMBER = re.compile(r"^\s*[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?\s*([^\d\s].*)?$")
_INTEGER = re.compile(r"^\s*[-+]?\d+\s*$")
_YES = frozenset({"yes", "true", "oui", "vrai", "1", "x"})
_NO = frozenset({"no", "false", "non", "faux", "0"})

APPLY = "apply"
TO_APPLY = "to_apply"
APPLIED = "applied"
UNCHANGED = "unchanged"
BLANK = "blank"
NOT_FOUND = "not_found"
AMBIGUOUS = "ambiguous_key"
NO_PARAMETER = "parameter_not_found"
AMBIGUOUS_PARAMETER = "parameter_ambiguous"
READ_ONLY = "read_only"
WRONG = "wrong_unit_or_type"
CONFLICT = "conflict"


def _file(path: str) -> Path:
    from ..discovery import data_root
    from ..errors import RiftError
    from ..tools.typed import check_read_path

    checked = Path(check_read_path(path, EXTENSIONS))
    try:
        inside = checked.resolve().is_relative_to(Path(data_root()).resolve())
    except OSError:
        inside = False
    if inside:
        raise RiftError("BAD_REQUEST", "RIFT's own data folder is not read by import_parameters")
    return checked


def _number(text: str) -> float | None:
    m = _NUMBER.match(text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ".") + (m.group(3) or ""))
    except ValueError:
        return None


def _same_number(cell: str, current: Any, display: Any) -> bool:
    a = _number(cell)
    if a is None:
        return False
    for other in (display, current):
        if other is None or other == "":
            continue
        b = other if isinstance(other, int | float) else _number(str(other))
        if b is not None and abs(a - float(b)) <= 1e-9 * max(1.0, abs(a)):
            # Same number; for a display value, the unit written must match too.
            if isinstance(other, str):
                ua = (_NUMBER.match(cell).group(4) or "").strip()  # type: ignore[union-attr]
                ub = (_NUMBER.match(other).group(4) or "").strip()  # type: ignore[union-attr]
                if ua and ub and ua != ub:
                    continue
            return True
    return False


def _find(params: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    if name.upper().startswith("GUID:"):
        guid = name[5:].strip().lower()
        return [p for p in params if str(p.get("guid") or "").lower() == guid]
    exact = [p for p in params if p.get("name") == name]
    if exact:
        return exact
    bip = name.removeprefix("BIP:")
    return [p for p in params if p.get("bip") == bip]


def check_cell(cell: str, p: dict[str, Any], lengths_in_mm: bool) -> tuple[str, Any, str | None]:
    """(status, value to send, message) for one cell against the parameter's current state, as
    ``get_element_parameters`` reads it (``storage``, ``value``, ``display``, ``read_only``)."""
    text = cell.strip()
    if text == "":
        return BLANK, None, None
    current, display = p.get("value"), p.get("display")
    storage = str(p.get("storage") or "")
    if text == str(display or "").strip() or (
        storage != "Double" and current is not None and text == str(current)
    ):
        return UNCHANGED, None, None
    if p.get("read_only"):
        return READ_ONLY, None, f"'{p.get('name')}' is read-only"
    if storage == "String":
        if text == (current or ""):
            return UNCHANGED, None, None
        return APPLY, cell, None
    if storage == "Double":
        if _number(text) is None:
            return WRONG, None, f"'{p.get('name')}' takes a number, with its unit as Revit shows it"
        if _same_number(text, current if p.get("unit") != "mm" or lengths_in_mm else None, display):
            return UNCHANGED, None, None
        if lengths_in_mm and p.get("unit") == "mm" and _NUMBER.match(text).group(4) is None:  # type: ignore[union-attr]
            value = _number(text)
            if current is not None and abs(float(current) - float(value or 0)) < 1e-6:
                return UNCHANGED, None, None
            return APPLY, value, None
        # Revit's own parser, in the project's units: exactly what the export wrote.
        return APPLY, text, None
    if storage == "Integer":
        lowered = text.lower()
        if _INTEGER.match(text):
            value: Any = int(text)
        elif lowered in _YES:
            value = True
        elif lowered in _NO:
            value = False
        else:
            return WRONG, None, f"'{p.get('name')}' takes an integer or yes/no"
        if current is not None and int(value) == int(current):
            return UNCHANGED, None, None
        return APPLY, value, None
    if storage == "ElementId":
        if text == str(p.get("value_name") or "").strip():
            return UNCHANGED, None, None
        if not _INTEGER.match(text):
            return WRONG, None, f"'{p.get('name')}' takes an element id (names are not looked up)"
        if current is not None and int(text) == int(current):
            return UNCHANGED, None, None
        return APPLY, int(text), None
    return WRONG, None, f"'{p.get('name')}' cannot be set ({storage or 'no storage'})"


async def import_parameters(
    client: Any,
    *,
    path: str,
    expected_document: str,
    key_column: str = "id",
    match_by: str = "id",
    key_parameter: str | None = None,
    category: str | None = None,
    columns: list[str] | None = None,
    sheet: str | None = None,
    lengths_in_mm: bool = False,
    max_rows: int = 1000,
    dry_run: bool = True,
    timeout_s: int = 300,
) -> dict[str, Any]:
    from ..errors import RiftError
    from ..tools.typed import call_typed

    if match_by not in ("id", "unique_id", "parameter"):
        raise RiftError("BAD_REQUEST", "match_by is id, unique_id or parameter")
    if not 1 <= max_rows <= MAX_ROWS:
        raise RiftError("BAD_REQUEST", f"max_rows must be between 1 and {MAX_ROWS}")
    if not (expected_document or "").strip():
        raise RiftError(
            "EXPECTED_DOCUMENT_REQUIRED",
            "import_parameters changes the model: pass expected_document (path or title)",
        )
    file = _file(path)
    try:
        header, rows = read_table(file, sheet)
    except TableError as exc:
        raise RiftError("BAD_REQUEST", str(exc)) from exc
    if len(rows) > max_rows:
        raise RiftError(
            "BAD_REQUEST",
            f"{file.name} has {len(rows)} rows, more than max_rows ({max_rows}): raise max_rows "
            f"(at most {MAX_ROWS}) or split the file",
        )
    lower = {h.lower(): i for i, h in reversed(list(enumerate(header)))}
    key_index = lower.get(key_column.strip().lower())
    if key_index is None:
        raise RiftError(
            "BAD_REQUEST", f"no column {key_column!r} in {file.name} (columns: {', '.join(header)})"
        )
    if columns:
        missing = [c for c in columns if c.strip().lower() not in lower]
        if missing:
            raise RiftError("BAD_REQUEST", f"no column {', '.join(map(repr, missing))}")
        chosen = [lower[c.strip().lower()] for c in columns]
    else:
        chosen = [
            i
            for i, h in enumerate(header)
            if h and i != key_index and h.lower() not in EXPORT_COLUMNS
        ]
    chosen = [i for i in chosen if i != key_index]
    if not chosen:
        raise RiftError("BAD_REQUEST", "no parameter column to apply")
    targets = []
    for i in chosen:
        name = header[i]
        if name.startswith(TYPE_PREFIX):
            targets.append((i, name, "type", name[len(TYPE_PREFIX) :].strip()))
        else:
            targets.append((i, name, "instance", name.strip()))

    common = {"expected_document": expected_document, "timeout_s": timeout_s}
    keys = [r[key_index].strip() for r in rows]
    by = match_by
    if match_by == "parameter":
        key_parameter = key_parameter or header[key_index]
    matches: dict[str, dict[str, Any]] = {}
    unique = [k for k in dict.fromkeys(keys) if k]
    for start in range(0, len(unique), KEY_CHUNK):
        got = await call_typed(
            client,
            "find_elements_by_key",
            False,
            {
                "keys": unique[start : start + KEY_CHUNK],
                "by": by,
                "parameter": key_parameter if by == "parameter" else None,
                "category": category,
                **common,
            },
        )
        for m in (got.get("result") or {}).get("matches") or []:
            matches[str(m.get("key"))] = m

    ids = sorted({m["ids"][0] for m in matches.values() if len(m.get("ids") or []) == 1})
    names = sorted({t[3] for t in targets})
    current: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), PARAM_CHUNK):
        got = await call_typed(
            client,
            "get_element_parameters",
            False,
            {
                "element_ids": ids[start : start + PARAM_CHUNK],
                "include_type": any(t[2] == "type" for t in targets),
                "names": names,
                **common,
            },
        )
        for item in got.get("result") or []:
            current[int(item["id"])] = item

    report: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    type_values: dict[tuple[int, str], tuple[Any, int]] = {}
    counts: dict[str, int] = {}
    for n, (row, key) in enumerate(zip(rows, keys, strict=True), start=1):
        entry: dict[str, Any] = {"row": n, "key": key}
        m = matches.get(key)
        found = (m or {}).get("ids") or []
        if not key or not found:
            entry["status"] = NOT_FOUND
        elif len(found) > 1:
            entry["status"] = AMBIGUOUS
            entry["ids"] = found[:20]
        else:
            el_id = int(found[0])
            entry["id"] = el_id
            state = current.get(el_id) or {}
            cells: list[dict[str, Any]] = []
            for index, column, scope, pname in targets:
                params = state.get("instance" if scope == "instance" else "type") or []
                hits = _find(params, pname)
                cell: dict[str, Any] = {"column": column}
                if not hits:
                    cell["status"] = NO_PARAMETER
                    cell["message"] = f"no {scope} parameter '{pname}' on element {el_id}"
                elif len(hits) > 1:
                    cell["status"] = AMBIGUOUS_PARAMETER
                    cell["message"] = f"{len(hits)} parameters named '{pname}': use GUID:<guid>"
                else:
                    status, value, message = check_cell(row[index], hits[0], lengths_in_mm)
                    cell["status"] = status
                    if message:
                        cell["message"] = message
                    if status == APPLY:
                        cell["before"] = hits[0].get("display") or hits[0].get("value")
                        cell["value"] = value
                        target = el_id if scope == "instance" else state.get("type_id")
                        if target is None:
                            cell["status"] = NO_PARAMETER
                            cell["message"] = f"element {el_id} has no type"
                        elif scope == "type":
                            seen = type_values.get((int(target), pname))
                            if seen is None:
                                type_values[(int(target), pname)] = (value, n)
                                items.append(
                                    {"id": int(target), "parameter": pname, "value": value}
                                )
                            elif seen[0] != value:
                                cell["status"] = CONFLICT
                                cell["message"] = (
                                    f"row {seen[1]} sets another value on the same type "
                                    f"({int(target)}): the first one is kept"
                                )
                        else:
                            items.append({"id": el_id, "parameter": pname, "value": value})
                cells.append(cell)
            statuses = [c["status"] for c in cells]
            if APPLY in statuses:
                entry["status"] = TO_APPLY
            else:
                errors = [s for s in statuses if s not in (UNCHANGED, BLANK)]
                entry["status"] = errors[0] if errors else UNCHANGED
            entry["cells"] = [c for c in cells if c["status"] != BLANK]
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
        report.append(entry)

    out: dict[str, Any] = {
        "ok": True,
        "path": str(file),
        "rows": len(rows),
        "columns": [t[1] for t in targets],
        "match_by": match_by,
        "summary": counts,
        "cells_sent": len(items),
        "dry_run": dry_run,
    }
    if items:
        try:
            written = await call_typed(
                client,
                "set_element_parameters",
                True,
                {"items": items, "dry_run": dry_run, **common},
            )
        except RiftError as exc:
            out.update({"ok": False, "error": exc.to_dict(), "model_changed": False})
            out["details"] = report[:DETAIL_ROWS]
            return out
        for key in ("outcome", "reason", "history_id", "changes", "policy_applied", "target"):
            out[key] = written.get(key)
        out["dry_run"] = written.get("dry_run", dry_run)
        out["model_changed"] = written.get("outcome") == "committed"
        if out["model_changed"]:
            # Kept: the rows that were to apply are applied (one undo entry for all of them).
            for entry in report:
                if entry["status"] == TO_APPLY:
                    entry["status"] = APPLIED
            counts[APPLIED] = counts.pop(TO_APPLY, 0)
    else:
        out["model_changed"] = False
        out["note"] = "nothing to change: no cell differs from the model"
    out["details"] = report[:DETAIL_ROWS]
    out["details_truncated"] = len(report) > DETAIL_ROWS
    if dry_run and items:
        out["next"] = (
            "read the receipt, then call import_parameters again with the same arguments and "
            "dry_run false to keep it (one undo entry)"
        )
    return out
