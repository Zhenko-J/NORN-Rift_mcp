# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Declarative rules checked against the model (M8 fragment ``beyond``, ADR-043: ``check_rules``).

A rule set is data the user gives (inline JSON, or a JSON file they chose): which things a rule
looks at (elements or types of some categories, views, sheets), an optional filter, and the
condition every one of them must meet. Conditions use a closed set of operators on fields and
parameters, combined with ``all``, ``any`` and ``not``; nothing in a rule is ever run as code.
The model is read through typed tools (``snapshot_elements`` with only the parameters the rules
name, ``list_views``, ``list_sheets``), then the rules are evaluated here.

A rule set::

    {"name": "pre-issue", "rules": [
      {"id": "doors-fire", "title": "Every door has a fire rating", "target": "elements",
       "categories": ["Doors"], "require": {"parameter": "Fire Rating", "op": "has_value"}},
      {"id": "rooms", "title": "Rooms are numbered and enclosed", "target": "elements",
       "categories": ["Rooms"], "require": {"all": [
          {"parameter": "Number", "op": "has_value"},
          {"parameter": "Area", "op": "greater", "value": 0}]}},
      {"id": "views", "title": "Views on sheets follow the naming", "target": "views",
       "where": {"field": "sheet", "op": "has_value"},
       "require": {"field": "name", "op": "matches", "value": "^[A-Z]{2}-\\\\d{3} "}},
      {"id": "workset", "title": "Nothing on the workset Shared Levels and Grids",
       "target": "elements", "categories": ["Walls", "Floors"],
       "require": {"parameter": "Workset", "op": "not_equals",
                   "value": "Shared Levels and Grids"}}]}
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from ..errors import RiftError

FORMAT = "rift-rules"
TARGETS = ("elements", "types", "views", "sheets")
#: Operators, all of them: nothing else is accepted.
TEXT_OPS = ("equals", "not_equals", "contains", "not_contains", "begins_with", "ends_with")
REGEX_OPS = ("matches", "not_matches")
NUMBER_OPS = ("greater", "greater_or_equal", "less", "less_or_equal")
PRESENCE_OPS = ("has_value", "has_no_value")
SET_OPS = ("in", "not_in")
OPERATORS = TEXT_OPS + REGEX_OPS + NUMBER_OPS + PRESENCE_OPS + SET_OPS
#: Fields a condition may name, by target (parameters are named with "parameter").
FIELDS = {
    "elements": ("id", "unique_id", "name", "category", "class", "type", "family", "level"),
    "types": ("id", "unique_id", "name", "category", "class", "family"),
    "views": ("id", "name", "view_type", "sheet", "template", "scale"),
    "sheets": ("id", "number", "name", "placeholder", "titleblock", "view_count"),
}
MAX_RULES = 100
MAX_DEPTH = 5
MAX_CONDITIONS = 50
MAX_PATTERN = 200
#: Text a pattern is matched against, at most (model text is untrusted).
MAX_SUBJECT = 1000
MAX_RULE_FILE_BYTES = 1024 * 1024
#: Elements read per rule set, at most.
DEFAULT_MAX_ELEMENTS = 50_000
_NESTED_QUANTIFIER = re.compile(r"\([^)]*[+*][^)]*\)\s*[+*{]")


def _err(where: str, message: str) -> RiftError:
    return RiftError("BAD_REQUEST", f"{where}: {message}")


def _check_condition(cond: Any, target: str, where: str, depth: int, count: list[int]) -> None:
    count[0] += 1
    if count[0] > MAX_CONDITIONS:
        raise _err(where, f"more than {MAX_CONDITIONS} conditions")
    if depth > MAX_DEPTH:
        raise _err(where, f"conditions nest at most {MAX_DEPTH} deep")
    if not isinstance(cond, dict):
        raise _err(where, "a condition is an object")
    combinators = [k for k in ("all", "any", "not") if k in cond]
    if combinators:
        if len(cond) != 1:
            raise _err(where, "all / any / not stand alone in their object")
        key = combinators[0]
        if key == "not":
            _check_condition(cond["not"], target, f"{where}.not", depth + 1, count)
            return
        items = cond[key]
        if not isinstance(items, list) or not items:
            raise _err(where, f"{key} takes a non-empty list of conditions")
        for i, item in enumerate(items):
            _check_condition(item, target, f"{where}.{key}[{i}]", depth + 1, count)
        return
    allowed = {"field", "parameter", "op", "value"}
    extra = set(cond) - allowed
    if extra:
        raise _err(
            where, f"unknown keys {sorted(extra)} (a condition has field or parameter, op, value)"
        )
    if ("field" in cond) == ("parameter" in cond):
        raise _err(where, "a condition names exactly one of field or parameter")
    if "field" in cond and cond["field"] not in FIELDS[target]:
        raise _err(where, f"field {cond['field']!r} is not one of {FIELDS[target]}")
    if "parameter" in cond:
        if target not in ("elements", "types"):
            raise _err(where, f"{target} rules test fields only, not parameters")
        if not isinstance(cond["parameter"], str) or not cond["parameter"].strip():
            raise _err(where, "parameter is a parameter name")
    op = cond.get("op")
    if op not in OPERATORS:
        raise _err(where, f"op {op!r} is not one of {OPERATORS}")
    value = cond.get("value")
    if op in PRESENCE_OPS:
        if "value" in cond:
            raise _err(where, f"{op} takes no value")
    elif op in SET_OPS:
        if not isinstance(value, list) or not value or len(value) > 500:
            raise _err(where, f"{op} takes a list of 1 to 500 values")
    elif op in NUMBER_OPS:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise _err(where, f"{op} takes a number (mm for lengths)")
    elif op in REGEX_OPS:
        if not isinstance(value, str) or not value or len(value) > MAX_PATTERN:
            raise _err(where, f"{op} takes a pattern of 1 to {MAX_PATTERN} characters")
        if _NESTED_QUANTIFIER.search(value):
            raise _err(
                where, "nested quantifiers such as (a+)+ are refused (they can run for ever)"
            )
        try:
            re.compile(value)
        except re.error as exc:
            raise _err(where, f"bad pattern: {exc}") from exc
    elif value is None or isinstance(value, dict | list):
        raise _err(where, f"{op} takes a text or a number")


def validate(rule_set: Any) -> dict[str, Any]:
    """The rule set, checked: every rule, condition and operator from the closed set."""
    if isinstance(rule_set, list):
        rule_set = {"rules": rule_set}
    if not isinstance(rule_set, dict) or not isinstance(rule_set.get("rules"), list):
        raise RiftError("BAD_REQUEST", "a rule set is {name?, rules: [...]}")
    rules = rule_set["rules"]
    if not rules or len(rules) > MAX_RULES:
        raise RiftError("BAD_REQUEST", f"a rule set has 1 to {MAX_RULES} rules")
    seen: set[str] = set()
    out = []
    for i, rule in enumerate(rules):
        where = f"rules[{i}]"
        if not isinstance(rule, dict):
            raise _err(where, "a rule is an object")
        extra = set(rule) - {"id", "title", "target", "categories", "where", "require", "severity"}
        if extra:
            raise _err(where, f"unknown keys {sorted(extra)}")
        rid = str(rule.get("id") or f"R{i + 1}")
        if rid in seen:
            raise _err(where, f"id {rid!r} is used twice")
        seen.add(rid)
        target = rule.get("target", "elements")
        if target not in TARGETS:
            raise _err(where, f"target is one of {TARGETS}")
        cats = rule.get("categories")
        if target in ("elements", "types"):
            if not isinstance(cats, list) or not cats or not all(isinstance(c, str) for c in cats):
                raise _err(where, f"{target} rules name their categories (a list of names)")
        elif cats is not None:
            raise _err(where, f"{target} rules take no categories")
        if "require" not in rule:
            raise _err(where, "require is the condition every one must meet")
        count = [0]
        if "where" in rule:
            _check_condition(rule["where"], target, f"{where}.where", 1, count)
        _check_condition(rule["require"], target, f"{where}.require", 1, count)
        severity = rule.get("severity", "error")
        if severity not in ("error", "warning"):
            raise _err(where, "severity is error or warning")
        out.append({**rule, "id": rid, "target": target, "severity": severity})
    return {"format": FORMAT, "name": rule_set.get("name"), "rules": out}


def parameters_named(cond: Any) -> set[str]:
    if not isinstance(cond, dict):
        return set()
    if "parameter" in cond:
        return {cond["parameter"]}
    found: set[str] = set()
    for key in ("all", "any"):
        for item in cond.get(key) or []:
            found |= parameters_named(item)
    if "not" in cond:
        found |= parameters_named(cond["not"])
    return found


# -- evaluation -------------------------------------------------------------------------------


def _subject(row: dict[str, Any], cond: dict[str, Any]) -> tuple[bool, Any, Any]:
    """(present, raw, text) of what a condition tests on a row."""
    if "field" in cond:
        value = row.get(cond["field"])
        if value is None or value == "":
            return False, None, None
        return True, value, value if isinstance(value, str) else str(value)
    params = row.get("parameters") or {}
    entry = params.get(cond["parameter"])
    if entry is None:
        return False, None, None
    if isinstance(entry, dict):
        raw, display = entry.get("v"), entry.get("d")
    elif isinstance(entry, list) and len(entry) == 2:
        raw, display = entry
    else:
        raw, display = entry, None
    text = display if display is not None else ("" if raw is None else str(raw))
    present = raw not in (None, "") and not (isinstance(raw, int) and raw == -1 and display is None)
    if isinstance(raw, str):
        present = raw.strip() != ""
    return present, raw, text


def _number(x: Any) -> float | None:
    if isinstance(x, bool):
        return float(x)
    if isinstance(x, int | float):
        return float(x)
    return None


def holds(row: dict[str, Any], cond: dict[str, Any]) -> bool:
    if "all" in cond:
        return all(holds(row, c) for c in cond["all"])
    if "any" in cond:
        return any(holds(row, c) for c in cond["any"])
    if "not" in cond:
        return not holds(row, cond["not"])
    op = cond["op"]
    present, raw, text = _subject(row, cond)
    if op == "has_value":
        return present
    if op == "has_no_value":
        return not present
    value = cond.get("value")
    if op in NUMBER_OPS:
        n = _number(raw)
        if n is None:
            return False
        v = float(value)
        return {
            "greater": n > v,
            "greater_or_equal": n >= v,
            "less": n < v,
            "less_or_equal": n <= v,
        }[op]
    if op in SET_OPS:
        member = any(_equal(raw, text, v) for v in value)
        return member if op == "in" else not member
    if op in ("equals", "not_equals"):
        eq = present and _equal(raw, text, value)
        return eq if op == "equals" else not eq
    subject = (text or "")[:MAX_SUBJECT]
    if op in REGEX_OPS:
        found = re.search(str(value), subject) is not None
        return found if op == "matches" else not found
    s, v = subject.lower(), str(value).lower()
    return {
        "contains": v in s,
        "not_contains": v not in s,
        "begins_with": s.startswith(v),
        "ends_with": s.endswith(v),
    }[op]


def _equal(raw: Any, text: Any, value: Any) -> bool:
    n, v = _number(raw), _number(value)
    if n is not None and v is not None and not isinstance(value, bool):
        return abs(n - v) <= 1e-6 * max(1.0, abs(v))
    return str(text if text is not None else "").strip().lower() == str(value).strip().lower()


def detail(row: dict[str, Any], cond: dict[str, Any]) -> dict[str, Any]:
    """What the failing row holds for the fields and parameters its condition names."""
    out: dict[str, Any] = {}

    def walk(c: Any) -> None:
        if not isinstance(c, dict):
            return
        for key in ("all", "any"):
            for item in c.get(key) or []:
                walk(item)
        if "not" in c:
            walk(c["not"])
        if "field" in c:
            out[c["field"]] = row.get(c["field"])
        if "parameter" in c:
            _, raw, text = _subject(row, c)
            out[c["parameter"]] = text if text not in (None, "") else raw

    walk(cond)
    return out


def view_rows(views: Any) -> list[dict[str, Any]]:
    return [v for v in views or [] if isinstance(v, dict)]


def sheet_rows(sheets: Any) -> list[dict[str, Any]]:
    out = []
    for s in sheets or []:
        if not isinstance(s, dict):
            continue
        tb = s.get("titleblock")
        out.append(
            {
                **s,
                "titleblock": tb.get("type") if isinstance(tb, dict) else tb,
                "view_count": len(s.get("views") or []),
            }
        )
    return out


def evaluate(
    rule_set: dict[str, Any], rows_by_rule: dict[str, list[dict[str, Any]]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Per-rule results and every violation, in rule order then id order."""
    results, violations = [], []
    for rule in rule_set["rules"]:
        rows = rows_by_rule.get(rule["id"]) or []
        checked = 0
        failed = 0
        for row in rows:
            if "where" in rule and not holds(row, rule["where"]):
                continue
            checked += 1
            if holds(row, rule["require"]):
                continue
            failed += 1
            violations.append(
                {
                    "rule": rule["id"],
                    "severity": rule["severity"],
                    "id": row.get("id"),
                    "unique_id": row.get("unique_id"),
                    "category": row.get("category"),
                    "name": row.get("name") or row.get("number"),
                    "values": detail(row, rule["require"]),
                }
            )
        results.append(
            {
                "rule": rule["id"],
                "title": rule.get("title"),
                "severity": rule["severity"],
                "target": rule["target"],
                "checked": checked,
                "violations": failed,
                "passed": failed == 0,
            }
        )
    return results, violations


# -- files ------------------------------------------------------------------------------------


def load_file(path: str) -> dict[str, Any]:
    from ..tools.typed import check_read_path

    checked = Path(check_read_path(path, (".json",)))
    if checked.stat().st_size > MAX_RULE_FILE_BYTES:
        raise RiftError("BAD_REQUEST", f"{checked} is larger than {MAX_RULE_FILE_BYTES} bytes")
    try:
        data = json.loads(checked.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RiftError("BAD_REQUEST", f"{checked} is not a JSON rule set: {exc}") from exc
    return validate(data)


def save_file(rule_set: dict[str, Any], path: str, overwrite: bool) -> str:
    """Writes the checked rule set to an absolute ``.json`` path the user chose (never inside
    RIFT's own folder; an existing file only with ``overwrite``)."""
    from ..tools.files import output_path

    target = Path(str(path or "").strip().strip('"'))
    if target.suffix.lower() != ".json":
        raise RiftError("BAD_REQUEST", "save_rules_to is an absolute .json file path")
    written = output_path(str(target.parent), target.stem, ".json", overwrite)
    written.parent.mkdir(parents=True, exist_ok=True)
    written.write_text(json.dumps(rule_set, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(written)


# -- the served tool --------------------------------------------------------------------------


async def check_rules(
    client: Any,
    *,
    rules: dict[str, Any] | list[dict[str, Any]] | None = None,
    rules_file: str | None = None,
    save_rules_to: str | None = None,
    overwrite: bool = False,
    limit: int = 200,
    offset: int = 0,
    max_elements: int = DEFAULT_MAX_ELEMENTS,
    budget_s: int = 600,
    expected_document: str | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    from . import _beyond_snapshot as snap

    if (rules is None) == (rules_file is None):
        raise RiftError("BAD_REQUEST", "pass rules (the rule set) or rules_file, one of them")
    rule_set = validate(rules) if rules is not None else load_file(str(rules_file))
    saved = save_file(rule_set, save_rules_to, overwrite) if save_rules_to else None
    if not 1 <= max_elements <= snap.MAX_ELEMENTS:
        raise RiftError("BAD_REQUEST", f"max_elements is between 1 and {snap.MAX_ELEMENTS}")
    deadline = time.monotonic() + max(1, min(budget_s, snap.MAX_BUDGET_S))
    rows_by_rule: dict[str, list[dict[str, Any]]] = {}
    coverage: dict[str, Any] = {}
    cache: dict[str, Any] = {}
    for rule in rule_set["rules"]:
        target = rule["target"]
        if target in ("views", "sheets"):
            if target not in cache:
                tool = "list_views" if target == "views" else "list_sheets"
                value, _ = await snap.typed_read(client, tool, {}, expected_document, timeout_s)
                cache[target] = view_rows(value) if target == "views" else sheet_rows(value)
            rows_by_rule[rule["id"]] = cache[target]
            coverage[rule["id"]] = {"complete": True}
            continue
        names = sorted(parameters_named(rule.get("where")) | parameters_named(rule["require"]))
        rows, cov, _doc = await snap.read_elements(
            client,
            kind="instances" if target == "elements" else "types",
            scope={"categories": rule["categories"]},
            parameters=names,
            geometry=False,
            max_elements=max_elements,
            deadline=deadline,
            expected_document=expected_document,
            timeout_s=timeout_s,
        )
        rows_by_rule[rule["id"]] = rows
        coverage[rule["id"]] = cov
    results, violations = evaluate(rule_set, rows_by_rule)
    page = snap.page_of(violations, limit, offset)
    page["violations"] = page.pop("changes")
    page["order"] = "rule, id"
    incomplete = [r for r, c in coverage.items() if c.get("complete") is False]
    return {
        "ok": True,
        "rule_set": rule_set.get("name"),
        "rules": results,
        "passed": all(r["passed"] for r in results) and not incomplete,
        "errors": sum(r["violations"] for r in results if r["severity"] == "error"),
        "warnings": sum(r["violations"] for r in results if r["severity"] == "warning"),
        "incomplete_rules": incomplete,
        **page,
        "saved_rules_to": saved,
        "model_changed": False,
    }
