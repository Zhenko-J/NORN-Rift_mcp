# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M4 operations that the add-in runs outside the script guards: exports and the document life
cycle (``op: tool`` names ``export.*`` and ``document.*``), plus ``launch_revit``, served here.

Exports write files into a folder the user chose and never change the model. Saving, closing and
synchronising need a working mode and show nothing in Revit (ADR-037): in Heimdall the server asks
the user before closing or synchronising (:mod:`rift_mcp.mode`), in Loki nobody is asked.
"""

from __future__ import annotations

import inspect
import os
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from ..errors import RiftError
from ..fragment import load_fragments
from .run_query import (
    JOB_MARGIN_S,
    MAX_TIMEOUT_S,
    PIPE_WAIT_S,
    Caller,
    expected_document,
    readable,
)
from .typed import _absolute, check_read_path

REQUIRED = inspect.Parameter.empty
Refs = list[int | str]

_FOLDER = ("folder", str, REQUIRED, "absolute folder the user chose (created when missing)")
_NAME = ("name", str | None, None, "file name without extension (default: the view or document)")
_OVERWRITE = ("overwrite", bool, False, "replace files of that name already in the folder")

#: ADR-042 §4: the link operations, which name the document they change.
LINK_TOOLS = frozenset({"link_model", "reload_link", "unload_link"})

_SHEETS = [
    ("sheet_set", str | None, None, "export the views and sheets of this view/sheet set"),
    (
        "number_like",
        str | None,
        None,
        "export the sheets whose number matches this pattern (* and ?), e.g. 'A1*'",
    ),
]

#: MCP tool → (add-in operation, [(argument, type, default or REQUIRED, description)], timeout)
OPS: dict[str, tuple[str, list[tuple[str, Any, Any, str]], int]] = {
    "export_pdf": (
        "export.pdf",
        [
            _FOLDER,
            ("views", Refs | None, None, "view or sheet ids or names (default: the active view)"),
            _NAME,
            ("combine", bool, True, "one PDF for all the views"),
            *_SHEETS,
            _OVERWRITE,
        ],
        600,
    ),
    "export_dwg": (
        "export.dwg",
        [
            _FOLDER,
            ("views", Refs | None, None, "view or sheet ids or names (default: the active view)"),
            _NAME,
            ("setup", str | None, None, "name of a DWG export setup of the document"),
            *_SHEETS,
            _OVERWRITE,
        ],
        600,
    ),
    "export_ifc": (
        "export.ifc",
        [
            _FOLDER,
            _NAME,
            ("version", Literal["IFC2x3", "IFC4", "IFC4x3"], "IFC4", "IFC schema"),
            ("view", int | str | None, None, "export only what this view shows"),
            _OVERWRITE,
        ],
        1800,
    ),
    "export_nwc": (
        "export.nwc",
        [
            _FOLDER,
            _NAME,
            ("views", Refs | None, None, "one view to export (default: the whole model)"),
            _OVERWRITE,
        ],
        1800,
    ),
    "export_image": (
        "export.image",
        [
            _FOLDER,
            ("views", Refs | None, None, "view or sheet ids or names (default: the active view)"),
            _NAME,
            ("image_type", Literal["png", "jpg", "tif"], "png", "image format"),
            ("pixel_size", int, 2000, "width in pixels, 256-8192"),
            _OVERWRITE,
        ],
        600,
    ),
    # ADR-042: DWF, DWFx, DGN and FBX through the same exporter operation as PDF and DWG.
    "export_views": (
        "export.views",
        [
            ("format", Literal["dwf", "dwfx", "dgn", "fbx"], REQUIRED, "exporter"),
            (
                "views",
                Refs | None,
                None,
                "view or sheet ids or names (default: the active view; fbx: one 3D view)",
            ),
            _FOLDER,
            _NAME,
            ("setup", str | None, None, "dgn: name of a DGN export setup of the document"),
            _OVERWRITE,
        ],
        900,
    ),
    # ADR-042 §4: links are operations outside the transaction group; Revit cannot undo them.
    "link_model": (
        "link.create",
        [
            ("path", str, REQUIRED, "absolute path of the .rvt to link, given by the user"),
            (
                "placement",
                Literal["origin", "shared", "center", "base_point"],
                "origin",
                "positioning: internal origins, shared coordinates, centres, or project base "
                "points",
            ),
            ("reference_type", Literal["overlay", "attachment"], "overlay", "reference type"),
            ("path_type", Literal["absolute", "relative"], "relative", "how the path is stored"),
        ],
        3600,
    ),
    "reload_link": (
        "link.reload",
        [
            ("link", int | str, REQUIRED, "Revit link type or instance id or name"),
            ("from_path", str | None, None, "reload from this .rvt instead of the link's path"),
        ],
        3600,
    ),
    "unload_link": (
        "link.unload",
        [("link", int | str, REQUIRED, "Revit link type or instance id or name")],
        600,
    ),
    "open_document": (
        "document.open",
        [
            ("path", str, REQUIRED, "absolute path of a .rvt, .rte or .rfa file (not a .rft)"),
            (
                "background",
                bool,
                False,
                "open without showing it; the document can then be the expected_document of "
                "any tool",
            ),
        ],
        600,
    ),
    "save_document": (
        "document.save",
        [
            ("document", str | None, None, "title or path of an open document (default: active)"),
            (
                "save_as",
                str | None,
                None,
                "save under this absolute path (.rvt/.rte for a project, .rfa for a family); "
                "needed for a never-saved document",
            ),
            ("overwrite", bool, False, "replace an existing file at save_as (Heimdall asks)"),
        ],
        900,
    ),
    "close_document": (
        "document.close",
        [
            ("document", str, REQUIRED, "title or path of an open document that is not active"),
            ("save", bool, False, "save before closing"),
        ],
        900,
    ),
    "propose_baked_tool": (
        "baked.propose",
        [
            ("name", str, REQUIRED, "3-40 lower-case letters, digits or underscores"),
            ("description", str, REQUIRED, "what the command does, for the user who reviews it"),
            ("mode", Literal["query", "modify"], REQUIRED, "query reads only; modify changes"),
            ("script", str, REQUIRED, "IronPython 3.4 script; assign the answer to `result`"),
        ],
        60,
    ),
    "list_baked_tools": ("baked.list", [], 60),
    "accept_baked_tool": (
        "baked.accept",
        [
            ("id", str, REQUIRED, "the proposal's id (list_baked_tools)"),
            ("sha256", str, REQUIRED, "the SHA-256 of the script the user was shown"),
        ],
        60,
    ),
    "reject_baked_tool": (
        "baked.reject",
        [("id", str, REQUIRED, "the proposal's id (list_baked_tools)")],
        60,
    ),
    "run_baked_tool": (
        "baked.run",
        [
            ("name", str, REQUIRED, "name of an accepted command"),
            ("inputs", dict[str, Any] | None, None, "the command's inputs"),
            ("dry_run", bool, True, "modify commands: roll back and return the receipt"),
            ("policy", Literal["auto", "ask"], "auto", "ask: Keep/Discard in Revit (never needed)"),
            ("allow_reference", bool, False, "no effect since ADR-037 (kept for older clients)"),
        ],
        120,
    ),
    "sync_with_central": (
        "document.sync",
        [
            ("document", str | None, None, "title or path of an open document (default: active)"),
            ("comment", str | None, None, "synchronisation comment"),
            ("relinquish", bool, True, "relinquish the elements and worksets borrowed"),
        ],
        1800,
    ),
}


#: M8 (ADR-043): each fragment's add-in operations, and which of them name their document.
for _f in load_fragments():
    for _tool, _spec in _f.ops.items():
        if _tool in OPS:
            raise RiftError("BAD_REQUEST", f"fragment {_f.domain}: operation {_tool} exists")
        OPS[_tool] = (_spec.op, _spec.args, _spec.timeout_s)
#: Operations that change a document: ``expected_document`` is required.
DOCUMENT_REQUIRED = LINK_TOOLS | frozenset(
    t for f in load_fragments() for t, o in f.ops.items() if o.document == "required"
)
#: Operations that may name the document they read (refused unless it is the active one).
DOCUMENT_OPTIONAL = frozenset(
    t for f in load_fragments() for t, o in f.ops.items() if o.document == "optional"
)


_MODELS = (".rvt", ".rte", ".rfa")

#: M8 integration: file paths of add-in operations checked by the server before anything is sent
#: (the add-in checks them again): add-in operation → (input key, "read" or "write", extensions).
#: A read must name an existing file; a write an absolute path whose folder exists, outside
#: RIFT's own data folder.
OP_PATHS: dict[str, tuple[tuple[str, str, tuple[str, ...]], ...]] = {
    "docfile.new": (("template", "read", (".rte",)), ("save_to", "write", (".rvt", ".rte"))),
    "docfile.saveas": (("path", "write", _MODELS),),
    "docfile.open": (("path", "read", _MODELS),),
    "docfile.info": (("path", "read", _MODELS),),
    "printing.submit": (("to_file", "write", (".pdf", ".prn", ".plt", ".xps", ".oxps")),),
    "fleet.open": (("path", "read", _MODELS),),
    "acaddoc.open": (("path", "read", (".dwg", ".dxf", ".dwt")),),
    "acaddoc.save": (("save_as", "write", (".dwg",)),),
    "acadxref.edit": (("path", "read", (".dwg",)),),
}


def check_write_path(path: Any, extensions: tuple[str, ...]) -> str:
    """A file Revit or AutoCAD will write on the assistant's request: absolute, local or UNC, no
    device prefix, no URL, no '..', an allowed extension, an existing folder, and not inside RIFT's
    own data folder (its keys, journals and history)."""
    from ..discovery import data_root

    p = str(path or "").strip().strip('"')
    lowered = p.lower()
    if lowered.startswith(("\\\\?\\", "\\\\.\\")) or "://" in p or lowered.startswith("file:"):
        raise RiftError("BAD_REQUEST", "the path must be a plain local or network file path")
    if not _absolute(p) or ".." in p.replace("/", "\\").split("\\"):
        raise RiftError("BAD_REQUEST", "the path must be absolute, without '..'")
    if not lowered.endswith(extensions):
        raise RiftError("BAD_REQUEST", "the file must be " + ", ".join(extensions))
    target = Path(p)
    if not target.parent.is_dir():
        raise RiftError("BAD_REQUEST", f"no such folder: {target.parent}")
    try:
        root = data_root().resolve()
        if target.resolve().is_relative_to(root):
            raise RiftError("BAD_REQUEST", "RIFT's own data folder is not a place to write to")
    except OSError:
        pass
    return p


def check_op_paths(op: str, inputs: dict[str, Any]) -> None:
    """Refuses before sending an operation whose file paths are malformed, missing or forbidden."""
    for key, kind, extensions in OP_PATHS.get(op, ()):
        value = inputs.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if kind == "read":
            inputs[key] = check_read_path(value, extensions)
        else:
            inputs[key] = check_write_path(value, extensions)


async def call_op(client: Caller, tool: str, kwargs: dict[str, Any]) -> dict[str, Any]:
    op, _, _ = OPS[tool]
    kwargs = dict(kwargs)
    kwargs.pop("pid", None)
    timeout_s = int(kwargs.pop("timeout_s", OPS[tool][2]))
    document = kwargs.pop("expected_document", None)
    inputs = {k: v for k, v in kwargs.items() if v is not None}
    args: dict[str, Any] = {"name": op, "timeout_s": timeout_s}
    if op == "baked.run":
        # The write arguments travel beside the inputs, as for typed writes and run_modify.
        for key in ("dry_run", "policy", "allow_reference"):
            if key in inputs:
                args[key] = inputs.pop(key)
        if not (document or "").strip():
            raise RiftError(
                "EXPECTED_DOCUMENT_REQUIRED",
                "run_baked_tool may change the model: pass expected_document (the document's "
                "path or title)",
            )
    if tool in DOCUMENT_REQUIRED and not (document or "").strip():
        # ADR-042 §4: a link changes the model outside any undo; the document is named (and so
        # does every M8 operation that changes a document, ADR-043).
        raise RiftError(
            "EXPECTED_DOCUMENT_REQUIRED",
            f"{tool} changes the model: pass expected_document (the document's path or title)",
        )
    if op.startswith("link."):
        for key in ("path", "from_path"):
            if inputs.get(key) is not None:
                inputs[key] = check_read_path(inputs[key], (".rvt",))
    folder = inputs.get("folder")
    if folder is not None and not Path(folder).is_absolute():
        raise RiftError("BAD_REQUEST", "folder must be an absolute folder path")
    check_op_paths(op, inputs)
    args["inputs"] = inputs
    try:
        response = await client.call(
            "tool",
            args,
            timeout_s=timeout_s + JOB_MARGIN_S,
            wait_s=min(timeout_s + 5, PIPE_WAIT_S),
            tool=tool,
            expected_document=expected_document(document),
        )
    except RiftError as exc:
        raise readable(exc) from exc
    out: dict[str, Any] = {"ok": True, "tool": tool, "result": response.get("result")}
    out["target"] = response.get("target")
    return out


def signature(tool: str) -> inspect.Signature:
    _, args, timeout = OPS[tool]
    params = [
        inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default=default,
            annotation=Annotated[kind, Field(description=description)],
        )
        for name, kind, default, description in args
    ]
    if tool in DOCUMENT_REQUIRED:
        params.append(
            inspect.Parameter(
                "expected_document",
                inspect.Parameter.KEYWORD_ONLY,
                default=inspect.Parameter.empty,
                annotation=Annotated[
                    str, Field(description="path or title of the document to change")
                ],
            )
        )
    elif tool.startswith("export_") or tool == "run_baked_tool" or tool in DOCUMENT_OPTIONAL:
        params.append(
            inspect.Parameter(
                "expected_document",
                inspect.Parameter.KEYWORD_ONLY,
                default=None,
                annotation=Annotated[
                    str | None, Field(description="refuse unless this document is active")
                ],
            )
        )
    params.append(
        inspect.Parameter(
            "timeout_s",
            inspect.Parameter.KEYWORD_ONLY,
            default=timeout,
            annotation=Annotated[int, Field(ge=1, le=MAX_TIMEOUT_S, description="deadline, s")],
        )
    )
    params.append(
        inspect.Parameter(
            "pid", inspect.Parameter.KEYWORD_ONLY, default=None, annotation=int | None
        )
    )
    return inspect.Signature(params, return_annotation=dict[str, Any])


Guarded = Callable[..., Awaitable[dict[str, Any]]]


def make_tool(tool: str, guarded: Guarded) -> Callable[..., Awaitable[dict[str, Any]]]:
    """An MCP tool function for an add-in operation; the call goes only to an instance of the
    tool's hosts (ADR-038, ADR-044): an ``acad_*`` operation never reaches Revit, and a Revit
    operation never reaches AutoCAD."""
    from ..registry import get

    hosts = get(tool).hosts

    async def run(**kwargs: Any) -> dict[str, Any]:
        return await guarded(kwargs.get("pid"), lambda c: call_op(c, tool, kwargs), hosts)

    run.__name__ = tool
    run.__signature__ = signature(tool)  # type: ignore[attr-defined]
    return run


# ── launch_revit ──────────────────────────────────────────────────────────────────────────────


def revit_installations(roots: list[Path] | None = None) -> dict[str, Path]:
    """Revit.exe of each ``Autodesk/Revit <year>`` folder under Program Files."""
    if roots is None:
        roots = [
            Path(
                os.environ.get("ProgramW6432")
                or os.environ.get("ProgramFiles")
                or r"C:\Program Files"
            )
        ]
    found: dict[str, Path] = {}
    for root in roots:
        base = root / "Autodesk"
        if not base.is_dir():
            continue
        for d in sorted(base.glob("Revit 20[0-9][0-9]")):
            exe = d / "Revit.exe"
            if exe.is_file():
                found[d.name.split()[-1]] = exe
    return found


def launch_revit(
    version: str | None,
    *,
    installations: dict[str, Path] | None = None,
    start: Callable[[list[str]], int] | None = None,
) -> dict[str, Any]:
    found = revit_installations() if installations is None else installations
    if not found:
        raise RiftError("NO_REVIT", "no Revit installation found under Program Files")
    year = version or max(found)
    if year not in found:
        raise RiftError("NO_REVIT", f"Revit {year} is not installed", {"installed": sorted(found)})
    pid = (start or _start)([str(found[year])])
    return {
        "ok": True,
        "version": year,
        "pid": pid,
        "note": "Revit starts in a minute or so; call get_context or list_targets once the "
        "RIFT add-in is loaded",
    }


def _start(argv: list[str]) -> int:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    proc = subprocess.Popen(  # noqa: S603 - fixed executable found under Program Files
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )
    return proc.pid
