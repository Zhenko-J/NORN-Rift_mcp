# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""``for_each_document``: one typed tool over several files (M8 fragment ``beyond``, ADR-043).

Each file the user named is opened in the background (``fleet.open``: a file already open stays
as it is and is never closed), the tool runs with that document as ``expected_document``, the
document is saved only when the user asked and the tool was a write (or in ``upgrade`` mode), and
what RIFT opened is closed again without saving (``fleet.close``). One file at a time, so at most
one background document is held open by a run.

* **Reads** (a typed read, ``snapshot_model`` or ``check_rules``) need no agreement.
* **Writes** without ``save`` are dry runs in every file: receipts, nothing kept.
* **Writes with ``save``**: in Heimdall, every file is first dry-run (its receipt is returned),
  then the user agrees **once** to the whole list (form, or ``CONFIRM_IN_CHAT`` and
  ``confirm_change``), then each file is kept and saved. A saved file is beyond Revit's undo: the
  question says so. In Loki each file is kept and saved at once.
* **Upgrade**: opening a file of an older Revit year upgrades it in memory; saving it is the
  upgrade. Files are saved under ``save_to`` (same name), or over themselves only with
  ``overwrite``; in Heimdall replacing any existing file asks once.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..errors import RiftError
from . import _beyond_agreement as agreement

EXTENSIONS = (".rvt", ".rte", ".rfa")
DEFAULT_MAX_DOCUMENTS = 20
MAX_DOCUMENTS = 50
#: A file's result is returned inline up to this size (JSON characters); beyond, results_folder.
MAX_INLINE_RESULT = 50_000
#: Arguments the run sets itself for each file.
RESERVED = frozenset(
    {"expected_document", "dry_run", "policy", "allow_reference", "pid", "timeout_s"}
)
#: Typed tools that work in the document shown or its selection: meaningless in the background.
SHOWN_ONLY = frozenset({"select_elements", "show_element", "activate_view", "get_selection"})
#: Served reads of this fragment that may run over several files.
SERVED_READS = ("snapshot_model", "check_rules")
#: Errors that stop a run whatever on_error says (the session, not the file, is the problem).
FATAL = frozenset(
    {
        "MODE_REQUIRED",
        "MODE_CHANGED",
        "CONFIRM_IN_CHAT",
        "USER_DECLINED",
        "DRY_RUN_FIRST",
        "PAUSED",
        "LEASE_HELD",
        "TARGET_LOST",
        "NO_TARGET",
        "AGENT_CONFLICT",
    }
)
UNDO_NOTE = (
    "a kept change is one undo entry in each document, but once a document is saved and closed "
    "Revit's undo cannot take it back: only the files themselves (or their copies) can"
)


def check_files(files: list[str], max_documents: int) -> list[str]:
    """The files, checked before anything opens: absolute, present, .rvt/.rte/.rfa, no
    duplicate, within ``max_documents``."""
    from ..tools.typed import check_read_path

    if not 1 <= max_documents <= MAX_DOCUMENTS:
        raise RiftError("BAD_REQUEST", f"max_documents is between 1 and {MAX_DOCUMENTS}")
    if not files:
        raise RiftError("BAD_REQUEST", "files is the list of absolute paths the user named")
    if len(files) > max_documents:
        raise RiftError(
            "BAD_REQUEST",
            f"{len(files)} files for max_documents {max_documents}: raise max_documents "
            f"(at most {MAX_DOCUMENTS}) or split the list",
        )
    checked: list[str] = []
    seen: set[str] = set()
    for f in files:
        path = check_read_path(f, EXTENSIONS)
        key = str(Path(path)).lower()
        if key in seen:
            raise RiftError("BAD_REQUEST", f"{path} is listed twice")
        seen.add(key)
        checked.append(path)
    return checked


def check_folder(folder: str, what: str) -> Path:
    from ..discovery import data_root

    root = Path(str(folder or "").strip().strip('"'))
    if not root.is_absolute():
        raise RiftError("BAD_REQUEST", f"{what} must be an absolute folder the user chose")
    try:
        inside = root.resolve().is_relative_to(Path(data_root()).resolve())
    except OSError:
        inside = False
    if inside:
        raise RiftError("BAD_REQUEST", f"RIFT's own data folder is not a {what}")
    return root


def targets_of(files: list[str], save_to: str | None, overwrite: bool) -> dict[str, str | None]:
    """Where each file is saved: ``save_to/<name>`` (an existing file only with overwrite), or
    ``None`` (over itself)."""
    if save_to is None:
        return dict.fromkeys(files)
    root = check_folder(save_to, "save_to folder")
    out: dict[str, str | None] = {}
    names: set[str] = set()
    existing = []
    for f in files:
        name = Path(f).name
        if name.lower() in names:
            raise RiftError("BAD_REQUEST", f"two files are named {name}: save_to would mix them")
        names.add(name.lower())
        target = root / name
        same = str(target).lower() == str(Path(f)).lower()
        if (target.exists() or same) and not overwrite:
            existing.append(str(target))
        out[f] = str(target)
    if existing:
        raise RiftError(
            "FILE_EXISTS",
            "these files exist in save_to; pass overwrite true to replace them: "
            + ", ".join(existing[:10]),
            {"files": existing},
        )
    return out


def tool_kind(tool: str) -> str:
    """read, write or served (a served read of this fragment), or BAD_REQUEST."""
    from ..registry import get
    from ..tools import typed

    if tool in SERVED_READS:
        return "served"
    if tool in SHOWN_ONLY:
        raise RiftError(
            "BAD_REQUEST", f"{tool} works in the document shown in Revit, not in the background"
        )
    if tool not in typed.ARGS or tool.startswith("acad_"):
        raise RiftError(
            "BAD_REQUEST",
            f"{tool!r} is not a typed Revit tool: for_each_document runs one typed read or write "
            f"(or {', '.join(SERVED_READS)})",
        )
    return "read" if get(tool).risk == "auto" else "write"


def check_arguments(tool: str, kind: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    from ..tools import typed

    arguments = dict(arguments or {})
    reserved = sorted(set(arguments) & RESERVED)
    if reserved:
        raise RiftError(
            "BAD_REQUEST",
            f"arguments must not hold {reserved}: the run sets them for each file",
        )
    if kind == "served":
        from .beyond import FRAGMENT

        known = {a[0] for a in FRAGMENT.served[tool].args}
    else:
        known = {a[0] for a in typed.ARGS[tool]}
    unknown = sorted(set(arguments) - known)
    if unknown:
        raise RiftError("BAD_REQUEST", f"{tool} has no argument {unknown}")
    return arguments


def _small(value: Any) -> tuple[Any, bool]:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None, True
    return (value, False) if len(text) <= MAX_INLINE_RESULT else (None, True)


async def for_each_document(
    client: Any,
    *,
    files: list[str],
    tool: str | None = None,
    arguments: dict[str, Any] | None = None,
    mode: str = "run",
    save: bool = False,
    save_to: str | None = None,
    overwrite: bool = False,
    detach_workshared: bool = False,
    on_error: str = "stop",
    max_documents: int = DEFAULT_MAX_DOCUMENTS,
    results_folder: str | None = None,
    timeout_s: int = 600,
) -> dict[str, Any]:
    from ..tools import operations, typed
    from ..tools.files import output_path

    started = time.monotonic()
    if mode not in ("run", "upgrade"):
        raise RiftError("BAD_REQUEST", "mode is run or upgrade")
    if on_error not in ("stop", "continue"):
        raise RiftError("BAD_REQUEST", "on_error is stop or continue")
    paths = check_files(files, max_documents)
    if mode == "upgrade":
        if tool:
            raise RiftError("BAD_REQUEST", "upgrade opens and saves: it runs no tool")
        if save_to is None and not overwrite:
            raise RiftError(
                "BAD_REQUEST",
                "upgrade saves under save_to (a folder the user chose); to save over the "
                "sources, the user must ask for it: overwrite true",
            )
        kind = "upgrade"
        args: dict[str, Any] = {}
    else:
        if not tool:
            raise RiftError("BAD_REQUEST", "tool is the typed tool to run in each file")
        kind = tool_kind(tool)
        args = check_arguments(tool, kind, arguments)
        if save_to is not None and not (kind == "write" and save):
            raise RiftError("BAD_REQUEST", "save_to is for a write with save true, or upgrade")
    if detach_workshared and (kind == "upgrade" or (kind == "write" and save)) and save_to is None:
        raise RiftError(
            "BAD_REQUEST",
            "a workshared file opened detached is never saved over its central: pass save_to",
        )
    saving = kind == "upgrade" or (kind == "write" and save)
    targets = targets_of(paths, save_to, overwrite) if saving else dict.fromkeys(paths)
    if saving and agreement.mode_of(client) is None and getattr(client, "modes", None) is not None:
        raise RiftError(
            "MODE_REQUIRED",
            "this run changes files: ask the user Heimdall or Loki and call choose_mode first",
        )
    if results_folder is not None:
        check_folder(results_folder, "results folder")
    payload = {
        "files": paths,
        "tool": tool,
        "arguments": args,
        "mode": mode,
        "save": saving,
        "save_to": save_to,
        "overwrite": overwrite,
    }

    async def op(name: str, inputs: dict[str, Any]) -> dict[str, Any]:
        out = await operations.call_op(client, name, {**inputs, "timeout_s": timeout_s})
        return out.get("result") or {}

    async def run_tool(doc: str, dry_run: bool | None) -> dict[str, Any]:
        if kind == "served":
            from .beyond import FRAGMENT

            inputs = dict(args)
            if tool == "snapshot_model" and not inputs.get("name"):
                inputs["name"] = Path(doc).stem + " snapshot"
            return await FRAGMENT.served[str(tool)].handler(client, **inputs, expected_document=doc)
        kwargs: dict[str, Any] = {**args, "expected_document": doc, "timeout_s": timeout_s}
        if dry_run is not None:
            kwargs["dry_run"] = dry_run
        return await typed.call_typed(client, str(tool), kind == "write", kwargs)

    def save_inputs(doc: str, path: str) -> dict[str, Any]:
        target = targets[path]
        if target is None:
            return {"document": doc}
        return {"document": doc, "save_as": target, "overwrite": overwrite or None}

    async def visit(index: int, path: str, step: str) -> dict[str, Any]:
        entry: dict[str, Any] = {"index": index, "path": path, "step": step}
        t0 = time.monotonic()
        opened = await op(
            "open_background_document", {"path": path, "detach": detach_workshared or None}
        )
        owned = (
            bool(opened.get("owned")) and not opened.get("already_open") and opened.get("handle")
        )
        # The document is named by the path the user gave (Revit's own path for it may differ in
        # case); a workshared file opened detached has no path yet, only its title.
        doc = path if opened.get("path") else str(opened.get("title") or path)
        entry.update(
            document=doc,
            opened_by="rift" if owned else "user",
            title=opened.get("title"),
            saved_in_version=opened.get("saved_in_version"),
            upgraded=opened.get("upgraded"),
        )
        try:
            if step in ("read", "dry_run", "keep"):
                out = await run_tool(doc, {"read": None, "dry_run": True, "keep": False}[step])
                if kind == "write":
                    entry["receipt"] = out.get("changes")
                    entry["history_id"] = out.get("history_id")
                    entry["outcome"] = out.get("outcome")
                value = out.get("result") if kind != "served" else out
                if out.get("result_ref"):
                    entry["result_ref"] = out["result_ref"]
                if results_folder is not None:
                    stem = f"{index:02d} {Path(path).stem} {tool}"
                    written = output_path(results_folder, stem, ".json", overwrite)
                    written.parent.mkdir(parents=True, exist_ok=True)
                    written.write_text(
                        json.dumps(value, ensure_ascii=False, indent=1, default=str),
                        encoding="utf-8",
                    )
                    entry["result_file"] = str(written)
                else:
                    inline, omitted = _small(value)
                    entry["result"] = inline
                    if omitted:
                        entry["result_omitted"] = "too large to return inline: pass results_folder"
            if step in ("keep", "upgrade"):
                saved = await op("save_document", save_inputs(doc, path))
                entry["saved"] = saved.get("path") or targets[path] or path
                if not owned and targets[path] is not None:
                    entry["note"] = (
                        "this document was open in Revit: after saving it under save_to, the open "
                        "document is the new file"
                    )
            entry["ok"] = True
        finally:
            if owned:
                closed = await op(
                    "close_background_document",
                    {"handle": opened["handle"], "discard_changes": True},
                )
                entry["closed"] = bool(closed.get("closed"))
                if closed.get("discarded_changes") and step == "keep" and not entry.get("saved"):
                    entry["note"] = (
                        "the kept change was not saved and was dropped with the document"
                    )
            entry["elapsed_s"] = round(time.monotonic() - t0, 1)
        return entry

    async def sweep(step: str) -> tuple[list[dict[str, Any]], bool]:
        done: list[dict[str, Any]] = []
        stopped = False
        for i, path in enumerate(paths, start=1):
            if stopped:
                done.append({"index": i, "path": path, "step": step, "ok": False, "skipped": True})
                continue
            try:
                done.append(await visit(i, path, step))
            except RiftError as exc:
                done.append(
                    {"index": i, "path": path, "step": step, "ok": False, "error": exc.to_dict()}
                )
                if exc.code in FATAL:
                    raise
                stopped = on_error == "stop"
        return done, stopped

    def report(entries: list[dict[str, Any]], phase: str, stopped: bool) -> dict[str, Any]:
        return {
            "ok": True,
            "mode": mode,
            "tool": tool,
            "kind": kind,
            "phase": phase,
            "files": entries,
            "completed": sum(1 for e in entries if e.get("ok")),
            "failed": sum(1 for e in entries if e.get("error")),
            "skipped": sum(1 for e in entries if e.get("skipped")),
            "stopped": stopped,
            "elapsed_s": round(time.monotonic() - started, 1),
            "model_changed": phase in ("kept", "upgraded"),
        }

    if kind in ("read", "served"):
        entries, stopped = await sweep("read")
        return report(entries, "read", stopped)
    if kind == "write" and not save:
        entries, stopped = await sweep("dry_run")
        out = report(entries, "dry_run", stopped)
        out["note"] = "dry runs only: nothing was kept; pass save true to keep and save each file"
        return out

    keys: list[str] = []
    if kind == "write":
        if agreement.heimdall(client):
            dry, stopped = await sweep("dry_run")
            if stopped or any(e.get("error") for e in dry):
                out = report(dry, "dry_run", stopped)
                out["note"] = "a dry run failed: nothing was kept or saved"
                return out
            total = {"added": 0, "modified": 0, "deleted": 0}
            for e in dry:
                for k in total:
                    total[k] += int((e.get("receipt") or {}).get(k) or 0)
            await agreement.agree_once(
                client,
                payload=payload,
                question=f"for_each_document ({tool}, kept and saved in each file)",
                files=paths,
                receipt=total,
                details={
                    "files": [{"path": e["path"], "receipt": e.get("receipt")} for e in dry],
                    "tool": tool,
                    "arguments": args,
                    "save_to": save_to,
                    "undo": UNDO_NOTE,
                },
            )
            writes = typed.family_writes(str(tool), args) if tool in typed.FAMILY_FILE_TOOLS else []
            extra = {"writes": writes} if writes else None
            for e in dry:
                doc = str(e.get("document") or e["path"])
                keys.append(agreement.change_key(str(tool), args, doc, extra))
                keys.append(
                    agreement.change_key("document.save", save_inputs(doc, e["path"]), None)
                )
        step, phase = "keep", "kept"
    else:
        replacing = overwrite and any(t is None or Path(t).exists() for t in targets.values())
        if replacing and agreement.heimdall(client):
            await agreement.agree_once(
                client,
                payload=payload,
                question="for_each_document (upgrade, saved over existing files)",
                files=paths,
                receipt={},
                details={
                    "files": [{"path": p, "save_as": targets[p]} for p in paths],
                    "undo": UNDO_NOTE,
                },
            )
            keys = [agreement.change_key("document.save", save_inputs(p, p), None) for p in paths]
        step, phase = "upgrade", "upgraded"
    tokens = agreement.preapprove(client, keys)
    try:
        entries, stopped = await sweep(step)
    finally:
        agreement.withdraw(client, tokens)
    out = report(entries, phase, stopped)
    out["undo"] = UNDO_NOTE
    return out
