# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Tables read on this machine for ``import_parameters`` (ADR-043, domain ``know``): CSV and XLSX.

XLSX is read with the standard library only (``zipfile`` and ``xml.etree``): the server takes no
spreadsheet dependency for one tool. Only cell values are read (shared strings, inline strings,
numbers, booleans, formula results as cached by the application that saved the file); styles,
formulas and dates as dates are not interpreted. Sizes are bounded before anything is parsed.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

#: Extensions read (closed list).
EXTENSIONS = (".csv", ".txt", ".tsv", ".xlsx")
#: A table file larger than this is refused before it is read.
MAX_FILE_BYTES = 20 * 1024 * 1024
#: An XLSX part larger than this once uncompressed is refused (a zip bomb stops here).
MAX_PART_BYTES = 80 * 1024 * 1024

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CELL = re.compile(r"^([A-Z]+)(\d+)$")


class TableError(ValueError):
    """The file cannot be read as a table (the message says why)."""


def read_table(path: Path, sheet: str | None = None) -> tuple[list[str], list[list[str]]]:
    """The header and the rows of a CSV or XLSX file, every cell as text (``""`` when empty).
    ``sheet``: an XLSX sheet name (default: the first one)."""
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise TableError(f"{path.name} is {size} bytes: at most {MAX_FILE_BYTES} are read")
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        rows = _xlsx_rows(path, sheet)
    else:
        if sheet:
            raise TableError("sheet applies to an .xlsx file only")
        rows = _csv_rows(path.read_bytes(), "\t" if suffix == ".tsv" else None)
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise TableError(f"{path.name} has no rows")
    header = [h.strip() for h in rows[0]]
    if not any(header):
        raise TableError(f"{path.name}: the first row must name the columns")
    width = len(header)
    body = [(r + [""] * width)[:width] for r in rows[1:]]
    return header, body


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _csv_rows(raw: bytes, delimiter: str | None) -> list[list[str]]:
    text = _decode(raw)
    if delimiter is None:
        first = text.split("\n", 1)[0]
        counts = {d: first.count(d) for d in (",", ";", "\t")}
        delimiter = max(counts, key=lambda d: counts[d]) if any(counts.values()) else ","
    return [list(r) for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]


def _part(z: zipfile.ZipFile, name: str) -> bytes:
    info = z.getinfo(name)
    if info.file_size > MAX_PART_BYTES:
        raise TableError(f"{name} is too large once uncompressed ({info.file_size} bytes)")
    return z.read(info)


def _xml(data: bytes) -> ElementTree.Element:
    if b"<!DOCTYPE" in data[:2048] or b"<!ENTITY" in data[:4096]:
        raise TableError("the spreadsheet declares a DOCTYPE or entities: refused")
    return ElementTree.fromstring(data)  # noqa: S314 - no DTD (refused above), bounded size


def _xlsx_rows(path: Path, sheet: str | None) -> list[list[str]]:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise TableError(f"{path.name} is not an .xlsx file: {exc}") from exc
    with z:
        names = set(z.namelist())
        if "xl/workbook.xml" not in names:
            raise TableError(f"{path.name} has no workbook (is it an .xlsx file?)")
        workbook = _xml(_part(z, "xl/workbook.xml"))
        sheets = [
            (s.get("name") or "", s.get(f"{_REL}id") or "") for s in workbook.iter(f"{_MAIN}sheet")
        ]
        if not sheets:
            raise TableError(f"{path.name} has no sheet")
        if sheet:
            chosen = next((s for s in sheets if s[0] == sheet), None) or next(
                (s for s in sheets if s[0].lower() == sheet.lower()), None
            )
            if chosen is None:
                raise TableError(
                    f"no sheet {sheet!r} in {path.name} (sheets: {', '.join(s[0] for s in sheets)})"
                )
        else:
            chosen = sheets[0]
        target = _sheet_target(z, names, chosen[1])
        shared = _shared_strings(z, names)
        return _sheet_rows(_xml(_part(z, target)), shared)


def _sheet_target(z: zipfile.ZipFile, names: set[str], rel_id: str) -> str:
    rels = "xl/_rels/workbook.xml.rels"
    if rels in names:
        for r in _xml(_part(z, rels)).iter(f"{_PKG_REL}Relationship"):
            if r.get("Id") == rel_id:
                target = (r.get("Target") or "").lstrip("/")
                target = target if target.startswith("xl/") else "xl/" + target
                if target in names:
                    return target
    first = sorted(n for n in names if n.startswith("xl/worksheets/sheet"))
    if not first:
        raise TableError("the workbook has no worksheet part")
    return first[0]


def _shared_strings(z: zipfile.ZipFile, names: set[str]) -> list[str]:
    if "xl/sharedStrings.xml" not in names:
        return []
    root = _xml(_part(z, "xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{_MAIN}t")) for si in root.iter(f"{_MAIN}si")]


def _column(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _number(text: str) -> str:
    """A cell number as the user typed it: 3000 rather than 3000.0, 0.1 rather than
    0.10000000000000001."""
    try:
        value = float(text)
    except ValueError:
        return text
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _sheet_rows(root: ElementTree.Element, shared: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in root.iter(f"{_MAIN}row"):
        cells: dict[int, str] = {}
        position = 0
        for c in row.iter(f"{_MAIN}c"):
            m = _CELL.match(c.get("r") or "")
            if m:
                position = _column(m.group(1))
            kind = c.get("t")
            v = c.find(f"{_MAIN}v")
            if kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(f"{_MAIN}t"))
            elif v is None or v.text is None:
                text = ""
            elif kind == "s":
                index = int(v.text)
                text = shared[index] if 0 <= index < len(shared) else ""
            elif kind == "b":
                text = "TRUE" if v.text.strip() == "1" else "FALSE"
            elif kind in ("str", "e"):
                text = v.text
            else:
                text = _number(v.text)
            cells[position] = text
            position += 1
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(i, "") for i in range(width)])
        else:
            rows.append([])
    return rows
