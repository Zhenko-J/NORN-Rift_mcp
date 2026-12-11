# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Tools the server serves itself (ADR-042 §5): files written or read on this machine.

The model is read through typed tools (``find_elements``, ``get_element_parameters``,
``list_shared_parameters``); the file is written here, in a folder the user chose, never in RIFT's
own folders, and an existing file is replaced only with ``overwrite``. No script running in Revit
touches the file system. ``list_recent_documents`` reads Revit's own recent list and opens nothing.
"""

from __future__ import annotations

import configparser
import json
import os
from pathlib import Path
from typing import Any

from ..discovery import data_root
from ..errors import RiftError
from .ops import safe_file_name, to_csv
from .run_query import Caller
from .typed import call_typed

#: Rows an export reads from the model at most (pages of 1000).
EXPORT_MAX = 50_000
PAGE_ROWS = 1000
#: Elements whose parameters are read per call.
PARAM_CHUNK = 200


def output_path(folder: str, stem: str, extension: str, overwrite: bool) -> Path:
    """<folder>/<stem><extension>: folder absolute, outside RIFT's data folder; an existing file is
    replaced only with overwrite (same rules as the add-in's exports)."""
    root = Path(str(folder or "").strip().strip('"'))
    if not root.is_absolute():
        raise RiftError("BAD_REQUEST", "folder must be an absolute folder path the user chose")
    try:
        inside_rift = root.resolve().is_relative_to(Path(data_root()).resolve())
    except OSError:
        inside_rift = False
    if inside_rift:
        raise RiftError("BAD_REQUEST", "RIFT's own data folder is not an export folder")
    path = root / (safe_file_name(stem) + extension)
    if path.exists() and not overwrite:
        raise RiftError(
            "FILE_EXISTS", f"{path} exists; pass overwrite true to replace it", {"path": str(path)}
        )
    return path


def _value(p: dict[str, Any]) -> Any:
    display = p.get("display")
    return display if display not in (None, "") else p.get("value")


async def export_elements_csv(
    client: Caller,
    *,
    category: str,
    folder: str,
    name: str | None = None,
    view: int | str | None = None,
    rules: list[dict[str, Any]] | None = None,
    parameters: list[str] | None = None,
    include_type: bool = True,
    format: str = "csv",
    overwrite: bool = False,
    raw: bool = False,
    expected_document: str | None = None,
    timeout_s: int = 300,
) -> dict[str, Any]:
    """The parameters of a category's elements (rvt-mcp's export_elements_data), as a CSV or JSON
    file: one row per element, id, name, category, type, then one column per parameter."""
    if format not in ("csv", "json"):
        raise RiftError("BAD_REQUEST", "format must be csv or json")
    path = output_path(folder, name or category, "." + format, overwrite)
    ids: list[int] = []
    rows: dict[int, dict[str, Any]] = {}
    offset, total, target = 0, 0, None
    while len(ids) < EXPORT_MAX:
        found = await call_typed(
            client,
            "find_elements",
            False,
            {
                "category": category,
                "view": view,
                "rules": rules,
                "limit": PAGE_ROWS,
                "offset": offset,
                "expected_document": expected_document,
                "timeout_s": timeout_s,
            },
        )
        target = found.get("target")
        page = found.get("result") or {}
        total = int(page.get("total") or 0)
        for el in page.get("elements") or []:
            ids.append(int(el["id"]))
            rows[int(el["id"])] = {
                "id": el.get("id"),
                "name": el.get("name"),
                "category": el.get("category"),
                "type_id": el.get("type_id"),
            }
        if not page.get("truncated") or page.get("next_offset") is None:
            break
        offset = int(page["next_offset"])
    columns: list[str] = []
    for start in range(0, len(ids), PARAM_CHUNK):
        chunk = ids[start : start + PARAM_CHUNK]
        got = await call_typed(
            client,
            "get_element_parameters",
            False,
            {
                "element_ids": chunk,
                "include_type": include_type,
                "names": parameters,
                "expected_document": expected_document,
                "timeout_s": timeout_s,
            },
        )
        for item in got.get("result") or []:
            row = rows.get(int(item.get("id")))
            if row is None:
                continue
            for scope in ("instance", "type"):
                for p in item.get(scope) or []:
                    key = p["name"] if scope == "instance" else "Type: " + p["name"]
                    if key not in row:
                        row[key] = _value(p)
                        if key not in columns:
                            columns.append(key)
    if parameters:
        wanted = [c for c in columns if c in parameters or c.removeprefix("Type: ") in parameters]
        columns = wanted
    header = ["id", "name", "category", "type_id", *columns]
    ordered = [rows[i] for i in ids]
    path.parent.mkdir(parents=True, exist_ok=True)
    if format == "csv":
        text = to_csv(header, [[r.get(c) for c in header] for r in ordered], raw=raw)
        path.write_text(text, encoding="utf-8-sig", newline="")
    else:
        data = [{c: r.get(c) for c in header} for r in ordered]
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {
        "ok": True,
        "path": str(path),
        "format": format,
        "elements": len(ordered),
        "columns": len(header),
        "total_in_model": total,
        "truncated": total > len(ordered),
        "model_changed": False,
        "target": target,
    }


#: Revit's shared parameter file, as Revit writes it (tab separated, UTF-16 with a BOM).
SHARED_HEADER = (
    "# This is a Revit shared parameter file.\r\n"
    "# Do not edit manually.\r\n"
    "*META\tVERSION\tMINVERSION\r\n"
    "META\t2\t1\r\n"
    "*GROUP\tID\tNAME\r\n"
)
SHARED_PARAM_HEADER = (
    "*PARAM\tGUID\tNAME\tDATATYPE\tDATACATEGORY\tGROUP\tVISIBLE\tDESCRIPTION\tUSERMODIFIABLE"
    "\tHIDEWHENNOVALUE\r\n"
)


def _field(text: Any) -> str:
    return " ".join(str(text or "").replace("\t", " ").split())


def shared_parameter_file(groups: dict[str, list[dict[str, Any]]]) -> str:
    """The text of a shared parameter file from {group: [{guid, name, data_type_id, ...}]}."""
    lines = [SHARED_HEADER]
    numbers = {g: i for i, g in enumerate(sorted(groups), start=1)}
    for g, n in numbers.items():
        lines.append(f"GROUP\t{n}\t{_field(g)}\r\n")
    lines.append(SHARED_PARAM_HEADER)
    for g, params in sorted(groups.items()):
        for p in sorted(params, key=lambda x: str(x.get("name"))):
            data_type = p.get("data_type_id") or "autodesk.spec:spec.string-2.0.0"
            lines.append(
                "PARAM\t{guid}\t{name}\t{dt}\t\t{group}\t{visible}\t{desc}\t{mod}\t{hide}\r\n".format(
                    guid=p.get("guid"),
                    name=_field(p.get("name")),
                    dt=data_type,
                    group=numbers[g],
                    visible=0 if p.get("visible") is False else 1,
                    desc=_field(p.get("description")),
                    mod=0 if p.get("user_modifiable") is False else 1,
                    hide=1 if p.get("hide_when_no_value") else 0,
                )
            )
    return "".join(lines)


async def export_shared_parameters(
    client: Caller,
    *,
    folder: str,
    name: str | None = None,
    group: str = "Exported",
    overwrite: bool = False,
    expected_document: str | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """The shared parameters bound in the model, written as a shared parameter file (rvt-mcp's
    export_shared_parameter_file). The file Revit is set to is never the target: a new file in a
    folder the user chose."""
    path = output_path(folder, name or "shared-parameters", ".txt", overwrite)
    params: list[dict[str, Any]] = []
    offset, target = 0, None
    while True:
        got = await call_typed(
            client,
            "list_shared_parameters",
            False,
            {
                "source": "model",
                "limit": PAGE_ROWS,
                "offset": offset,
                "expected_document": expected_document,
                "timeout_s": timeout_s,
            },
        )
        target = got.get("target")
        page = got.get("result") or {}
        params.extend(p for p in page.get("parameters") or [] if p.get("guid"))
        if not page.get("truncated") or page.get("next_offset") is None:
            break
        offset = int(page["next_offset"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(shared_parameter_file({group: params}), encoding="utf-16")
    return {
        "ok": True,
        "path": str(path),
        "parameters": len(params),
        "group": group,
        "model_changed": False,
        "target": target,
    }


def revit_ini_files(appdata: str | None = None) -> list[Path]:
    """Revit.ini of every Revit year of this user, newest first."""
    base = Path(appdata or os.environ.get("APPDATA") or "") / "Autodesk" / "Revit"
    if not base.is_dir():
        return []
    found = [
        p / "Revit.ini" for p in base.glob("Autodesk Revit 20*") if (p / "Revit.ini").is_file()
    ]
    return sorted(found, key=lambda p: p.parent.name, reverse=True)


def _read_ini(path: Path) -> configparser.ConfigParser:
    raw = path.read_bytes()
    for encoding in ("utf-16", "utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        if encoding == "utf-16" and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str  # type: ignore[assignment,method-assign]
        try:
            parser.read_string(text)
        except configparser.Error:
            continue
        return parser
    return configparser.ConfigParser(interpolation=None)


def list_recent_documents(limit: int = 20, ini_files: list[Path] | None = None) -> dict[str, Any]:
    """The files in Revit's recent list, newest Revit year first (rvt-mcp's list_recent_models).
    Read on this machine; Revit is not called and nothing is opened."""
    out: list[dict[str, Any]] = []
    for ini in ini_files if ini_files is not None else revit_ini_files():
        parser = _read_ini(ini)
        section = next((s for s in parser.sections() if s.lower() == "recent file list"), None)
        if section is None:
            continue
        year = "".join(ch for ch in ini.parent.name if ch.isdigit())[-4:] or None
        entries = sorted(
            parser.items(section),
            key=lambda kv: int("".join(ch for ch in kv[0] if ch.isdigit()) or 0),
        )
        for _, value in entries:
            path = value.strip().strip('"')
            if not path:
                continue
            out.append({"path": path, "revit": year, "exists": Path(path).is_file()})
            if len(out) >= limit:
                return {"ok": True, "documents": out, "truncated": True}
    return {"ok": True, "documents": out, "truncated": False}
