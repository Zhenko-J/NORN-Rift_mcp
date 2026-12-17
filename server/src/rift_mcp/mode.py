# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The working mode of the session (ADR-037): Heimdall or Loki, chosen by the user in the chat.

The server keeps the mode for its process and sends it with every request (``client.mode``); the
add-in refuses every change without one (``MODE_REQUIRED``) and shows nothing in Revit. The guards
of Heimdall live here, at the one place every request goes through (:meth:`RevitClient.call`):

* **dry run first** — a change is kept (``dry_run: false``) only when the same change (same op, same
  arguments, same document) was dry-run in the last 30 minutes, otherwise ``DRY_RUN_FIRST``;
* **agreement before deleting** — a tool that deletes (by name, or by an argument that removes),
  a batch holding one, assistant code (``run_modify``, ``run_baked_tool``) whose dry run deleted
  elements (ADR-051), ``close_document`` and
  ``sync_with_central`` need the user's yes: through the client's form (MCP elicitation) when it has
  one, otherwise ``CONFIRM_IN_CHAT`` with a token that :func:`ModeState.confirm` accepts once the
  assistant has asked the user in the chat.

Loki has no guard here: changes are kept at once and assistant scripts are unrestricted (add-in
side: no script policy, no import refused, no C# allow-list).
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .discovery import data_root
from .errors import RiftError
from .fragment import load_fragments

HEIMDALL = "heimdall"
LOKI = "loki"
Mode = Literal["heimdall", "loki"]
MODES: tuple[str, ...] = (HEIMDALL, LOKI)

#: How long a dry run allows the same change to be kept, and a confirmation token stays valid.
DRY_RUN_TTL_S = 30 * 60
CONFIRM_TTL_S = 10 * 60

#: Typed tools that delete (add-in names, as sent in ``args.name``).
DELETES = frozenset(
    {
        "delete_elements",
        "delete_view_template",
        "purge_unused",
        "remove_parameter_binding",
        "unload_family",
    }
)
#: Operations without a dry run that Heimdall lets through only on the user's yes: documents that
#: cannot be undone from Revit, and freezing a baked command (ADR-034 revised by ADR-037).
DOCUMENT_AGREEMENT = frozenset(
    {"document.close", "document.sync", "baked.accept", "link.reload", "link.unload"}
)
#: Operations without a dry run, kept at once (``document.save``, ``baked.reject`` and linking a
#: model ask nothing; ADR-042 §4: reloading or unloading a link cannot be undone, so it asks).
DOCUMENT_CHANGES = DOCUMENT_AGREEMENT | {"document.save", "baked.reject", "link.create"}

# ADR-043: the M8 fragments add their deleting writes and their add-in operations that change a
# document without a dry run (``Op.changes``: ``agreement`` asks in Heimdall, ``kept`` does not).
DELETES = DELETES | frozenset(n for f in load_fragments() for n in f.deletes)
DOCUMENT_AGREEMENT = DOCUMENT_AGREEMENT | frozenset(
    o for f in load_fragments() for o in f.agreement_ops
)
DOCUMENT_CHANGES = DOCUMENT_CHANGES | frozenset(o for f in load_fragments() for o in f.change_ops)

#: ADR-042 §3: keeping a change whose dry run added and modified more elements than this asks.
AGREEMENT_THRESHOLD = 1000

#: Arguments that do not change what a change does (left out of its fingerprint).
_VOLATILE = frozenset({"dry_run", "timeout_s", "policy", "allow_reference", "wait_s"})

MODE_TEXT = {
    HEIMDALL: "Heimdall: almost full auto. Every change is dry-run first, then kept; RIFT asks you "
    "before deleting, closing or synchronising. Nothing is asked in Revit.",
    LOKI: "Loki: minimum guards. Changes are kept at once, nothing is asked, assistant scripts are "
    "trusted. Use it on a model you can restore.",
}

#: ADR-054: what the assistant follows in Heimdall. Sent when Heimdall is in force (the answers of
#: choose_mode and get_context, the details of MODE_CHANGED), no longer to every session.
HEIMDALL_RULES = (
    "Dry-run every change, read the receipt, then keep it with the same arguments and dry_run "
    "false (DRY_RUN_FIRST otherwise). Before deleting, closing, synchronising, a worksharing "
    "operation, printing, answering a dialog or a change over several files, before an "
    "overwrite and before keeping over 1000 elements, RIFT asks the user: a form, or "
    "CONFIRM_IN_CHAT (ask in the chat, confirm_change with the token only on their yes). A "
    "script's System is limited to value types, maths, dates, collections, LINQ, text and "
    "regex: no open(), event, PostCommand, updater, opening of documents, reflection or dunder "
    "internals (PolicyError; use open_document and the export tools). Never switch back to "
    "Loki unless the user asks."
)

#: What get_context says in Loki about the other mode.
LOKI_SWITCH = (
    "Heimdall (dry run first, the user's agreement before deleting) when the user asks for "
    "guard rails: choose_mode heimdall, or the RIFT ribbon"
)

#: ADR-054: the mode a session starts in, and the value of default_mode that starts in none.
DEFAULT_MODE = LOKI
ASK = "ask"
#: ``chosen_by`` of a mode that comes from config.json's default_mode.
DEFAULT_SOURCE = "default"


def default_mode(root: Path | None = None) -> str | None:
    """The mode a session starts in (ADR-054): ``default_mode`` of the add-in's ``config.json``
    (``loki``, ``heimdall``, or ``ask`` for none), Loki when the file or the key is missing or
    unreadable. The add-in reads the same key at start-up; when the two differ, the add-in's
    mode wins on the first answer (``target.mode``)."""
    try:
        data = json.loads(((root or data_root()) / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return DEFAULT_MODE
    value = data.get("default_mode") if isinstance(data, dict) else None
    if isinstance(value, str):
        text = value.strip().lower()
        if text == ASK:
            return None
        if text in MODES:
            return text
    return DEFAULT_MODE


def set_default_mode(mode: str, root: Path | None = None) -> Path:
    """Writes ``default_mode`` (``loki``, ``heimdall`` or ``ask``) to ``config.json`` and keeps
    every other key; read by the add-in at the next Revit start and by the next server."""
    text = mode.strip().lower()
    if text != ASK and text not in MODES:
        raise RiftError("BAD_REQUEST", f"default mode must be one of {', '.join(MODES)}, {ASK}")
    path = (root or data_root()) / "config.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as exc:
        raise RiftError("BAD_REQUEST", f"{path.name} cannot be read as JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RiftError("BAD_REQUEST", f"{path.name} is not a JSON object")
    data["default_mode"] = text
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


#: Asks the user a question through the MCP client (elicitation): the accepted form (an instance of
#: the schema), False when the user declined, None when the client cannot show forms or the form
#: was cancelled (then the question goes to the chat).
Asker = Callable[[str, type], Awaitable[Any]]


@dataclass
class _Pending:
    fingerprint: str
    expires: float
    approved: bool = False


@dataclass
class ModeState:
    """The mode of this server process and the Heimdall bookkeeping. One per MCP session."""

    mode: str | None = None
    #: How the mode was chosen: "form" (the user answered the client's form), "chat", "revit"
    #: (the ribbon, or another client) or "default" (config.json's default_mode, ADR-054).
    chosen_by: str | None = None
    ask: Asker | None = None
    clock: Callable[[], float] = time.monotonic
    _dry: dict[str, float] = field(default_factory=dict)
    _receipts: dict[str, dict[str, Any]] = field(default_factory=dict)
    _tokens: dict[str, _Pending] = field(default_factory=dict)
    #: ADR-041 §3: fingerprint → what the dry run announced it would overwrite.
    _overwrites: dict[str, list[str]] = field(default_factory=dict)
    #: ADR-042 §3: fingerprint → elements the dry run added and modified, above the threshold.
    _large: dict[str, int] = field(default_factory=dict)

    # -- the choice ---------------------------------------------------------------------------

    @classmethod
    def starting(cls, root: Path | None = None) -> ModeState:
        """The state of a new session (ADR-054): config.json's default_mode, Loki unless the
        user wrote heimdall or ask there."""
        mode = default_mode(root)
        return cls(mode=mode, chosen_by=DEFAULT_SOURCE if mode else None)

    def choose(self, mode: str, chosen_by: str) -> None:
        if mode not in MODES:
            raise RiftError("BAD_REQUEST", f"mode must be one of {', '.join(MODES)}")
        self.mode = mode
        self.chosen_by = chosen_by

    def sync(self, held: Any) -> None:
        """Follows the mode the add-in holds (``target.mode``): the user may have switched it
        from the RIFT ribbon in Revit (ADR-037 revision 2026-10-30). Nothing changes when the
        add-in holds none."""
        if held in MODES and held != self.mode:
            self.mode = held
            self.chosen_by = "revit"

    def describe(self) -> dict[str, Any]:
        if self.mode is None:
            return {
                "mode": None,
                "hint": "ask the user: Heimdall or Loki? then call choose_mode with their answer",
            }
        out = {"mode": self.mode, "chosen_by": self.chosen_by, "meaning": MODE_TEXT[self.mode]}
        # ADR-054: Heimdall's rules travel with Heimdall; Loki only says how to reach it.
        if self.mode == HEIMDALL:
            out["rules"] = HEIMDALL_RULES
        else:
            out["switch"] = LOKI_SWITCH
        return out

    # -- the guards ----------------------------------------------------------------------------

    async def before(
        self,
        op: str,
        args: dict[str, Any] | None,
        expected_document: dict[str, Any] | None,
    ) -> None:
        """Raises before a request that Heimdall does not let through yet."""
        args = args or {}
        if self.mode != HEIMDALL or not is_change(op, args):
            return
        fp = fingerprint(op, args, expected_document)
        name = str(args.get("name") or op)
        if keeps(op, args) and name not in DOCUMENT_CHANGES:
            self._purge()
            if fp not in self._dry:
                raise RiftError(
                    "DRY_RUN_FIRST",
                    "Heimdall keeps a change only after its dry run: call again with the same "
                    "arguments and dry_run true, read the change receipt, then keep it",
                    {"tool": name},
                )
        large = self._large.get(fp)
        # Audit R8, ADR-051: code written by the assistant whose dry run deleted elements asks
        # like delete_elements; a typed tool's receipt alone never does (Revit cascades).
        deletes = runs_assistant_code(op, args) and deleted_count(self._receipts.get(fp)) > 0
        if keeps(op, args) and (
            needs_agreement(op, args) or deletes or self._overwrites.get(fp) or large
        ):
            await self._agreement(
                fp,
                name,
                expected_document,
                self._overwrites.get(fp),
                None if deletes else large,
                args.get("inputs"),
            )
        if keeps(op, args):
            # One dry run allows one keep: the same change kept again needs a new dry run.
            self._dry.pop(fp, None)
            self._receipts.pop(fp, None)
            self._overwrites.pop(fp, None)
            self._large.pop(fp, None)

    def after(
        self,
        op: str,
        args: dict[str, Any] | None,
        expected_document: dict[str, Any] | None,
        response: dict[str, Any],
    ) -> None:
        """Records a successful dry run, so that the same change can be kept."""
        args = args or {}
        if not is_change(op, args) or keeps(op, args):
            return
        result = response.get("result") or {}
        run = result.get("run") if isinstance(result.get("run"), dict) else result
        if isinstance(run, dict) and run.get("reason") == "dry_run":
            fp = fingerprint(op, args, expected_document)
            self._dry[fp] = self.clock() + DRY_RUN_TTL_S
            changes = run.get("changes")
            if isinstance(changes, dict):
                self._receipts[fp] = changes
            size = large_change(changes)
            if size:
                self._large[fp] = size
            else:
                self._large.pop(fp, None)
            found = overwrites(result)
            if found:
                self._overwrites[fp] = found
            else:
                self._overwrites.pop(fp, None)

    def confirm(self, token: str) -> dict[str, Any]:
        """The user agreed in the chat: the change of this token may be kept once."""
        self._purge()
        pending = self._tokens.get(token)
        if pending is None:
            raise RiftError(
                "BAD_REQUEST", "unknown or expired confirmation token: run the change again"
            )
        pending.approved = True
        return {
            "ok": True,
            "confirmed": True,
            "next": "call the same tool again with the same arguments",
        }

    # -- one change across several files (ADR-043, domain beyond) -------------------------------

    async def agree_to_files(
        self,
        key: str,
        change: str,
        files: Mapping[str, Mapping[str, Any] | None],
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """One agreement for one change kept in several files (``for_each_document``). Nothing
        is asked outside Heimdall. ``key`` fingerprints the whole run; ``files`` maps each file to
        its dry-run receipt (or None). The question names the change, the files and the summed
        receipt; ``CONFIRM_IN_CHAT`` carries the token and, in its details, every file with its
        receipt (``details`` adds to or replaces them). Raises ``USER_DECLINED`` on a no."""
        if self.mode != HEIMDALL:
            return
        paths = list(files)
        total: dict[str, int] = {}
        for receipt in files.values():
            for k in ("added", "modified", "deleted"):
                value = (receipt or {}).get(k)
                if isinstance(value, int) and not isinstance(value, bool):
                    total[k] = total.get(k, 0) + value
        shown = ", ".join(paths[:10]) + (f" and {len(paths) - 10} more" if len(paths) > 10 else "")
        extra: dict[str, Any] = {
            "files": [{"path": p, "receipt": r} for p, r in files.items()],
            **(details or {}),
        }
        if total:
            self._receipts[key] = total
        try:
            await self._agreement(
                key, change, {"title": f"{len(paths)} file(s): {shown}"}, extra=extra
            )
        finally:
            self._receipts.pop(key, None)

    def preapprove(self, fingerprints: Sequence[str]) -> list[str]:
        """After the user's one yes to a run over several files: the agreements these exact
        changes would ask are approved, once each, for at most the confirmation delay. Returns
        the tokens; :meth:`withdraw` removes the unused ones when the run ends."""
        if self.mode != HEIMDALL:
            return []
        made = []
        for fp in fingerprints:
            token = "run-" + secrets.token_hex(6)
            self._tokens[token] = _Pending(fp, self.clock() + CONFIRM_TTL_S, approved=True)
            made.append(token)
        return made

    def withdraw(self, tokens: Sequence[str]) -> None:
        """Removes approvals a run did not use, so that none outlives it."""
        for token in tokens:
            self._tokens.pop(token, None)

    def pending_approvals(self) -> list[str]:
        """Tokens still waiting (asked in the chat, or approved and not used yet)."""
        self._purge()
        return list(self._tokens)

    async def _agreement(
        self,
        fp: str,
        name: str,
        document: dict[str, Any] | None,
        overwritten: list[str] | None = None,
        large: int | None = None,
        inputs: Any = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        for token, pending in list(self._tokens.items()):
            if pending.fingerprint == fp and pending.approved:
                del self._tokens[token]
                return
        title = (
            (document or {}).get("title") or (document or {}).get("path") or "the active document"
        )
        if name == "baked.accept":
            question = "Heimdall: freeze this baked command so that it can run? Go ahead?"
        elif name == "dialog.answer" and isinstance(inputs, dict) and inputs.get("button"):
            # ADR-043, domain see: the user agrees to one button, named in the question.
            button = str(inputs["button"])[:80]
            question = (
                f"Heimdall: press '{button}' in the Revit dialog blocking {title}? Pressing it "
                "may change the model outside Revit's undo. Go ahead?"
            )
        elif overwritten:
            question = (
                f"Heimdall: {name} on {title} would overwrite {', '.join(overwritten)}. Go ahead?"
            )
        elif large and not needs_agreement("tool", {"name": name}):
            question = (
                f"Heimdall: {name} on {title} would add or modify {large} elements "
                f"(more than {AGREEMENT_THRESHOLD}). Go ahead?"
            )
        else:
            question = (
                f"Heimdall: {name} on {title} deletes or cannot be undone from Revit. Go ahead?"
            )
        receipt = self._receipts.get(fp)
        if receipt:
            question += " Dry run: " + _summary(receipt) + "."
            ids = deleted_ids(receipt)
            if ids:
                question += " First deleted ids: " + ", ".join(ids) + "."
        answer = await self._ask(question)
        if answer is True:
            return
        if answer is False:
            raise RiftError(
                "USER_DECLINED", "the user said no: nothing was changed", {"tool": name}
            )
        token = secrets.token_hex(4)
        self._tokens[token] = _Pending(fp, self.clock() + CONFIRM_TTL_S)
        raise RiftError(
            "CONFIRM_IN_CHAT",
            f"Heimdall asks the user before this change: {question} Ask the user in the chat, and "
            f"only if they agree call confirm_change with token {token}, then call this tool again "
            "with the same arguments",
            {"tool": name, "dry_run_changes": receipt, **(extra or {}), "token": token},
        )

    async def _ask(self, question: str) -> bool | None:
        """True or False when the user answered the client's form, None when there is no form."""
        if self.ask is None:
            return None
        try:
            answer = await self.ask(question, Agreement)
        except Exception:  # noqa: BLE001 - a client without forms, or a transport that refuses them
            return None
        if answer is None or answer is False:
            return answer
        return bool(getattr(answer, "go_ahead", False))

    def _purge(self) -> None:
        now = self.clock()
        for fp in [k for k, until in self._dry.items() if until < now]:
            del self._dry[fp]
            self._receipts.pop(fp, None)
        for token in [k for k, p in self._tokens.items() if p.expires < now]:
            del self._tokens[token]


# -- classification ------------------------------------------------------------------------------


def is_change(op: str, args: dict[str, Any]) -> bool:
    """A request that changes the model or a document (reads, exports and opening are not)."""
    if op == "run":
        return args.get("mode") == "modify"
    if op != "tool":
        return False
    name = str(args.get("name") or "")
    return "dry_run" in args or name in DOCUMENT_CHANGES


def keeps(op: str, args: dict[str, Any]) -> bool:
    """Whether the request keeps its change (a document operation always does)."""
    if op == "tool" and str(args.get("name") or "") in DOCUMENT_CHANGES:
        return True
    return args.get("dry_run") is False


def needs_agreement(op: str, args: dict[str, Any]) -> bool:
    if op != "tool":
        return False
    name = str(args.get("name") or "")
    if name in DELETES or name in DOCUMENT_AGREEMENT:
        return True
    if name == "document.save" and (args.get("inputs") or {}).get("overwrite"):
        return True  # ADR-041 §3: saving over an existing file
    if name == "batch":
        items = (args.get("inputs") or {}).get("items") or []
        return any(
            isinstance(i, dict) and _removes(str(i.get("tool") or ""), i.get("inputs"))
            for i in items
        )
    return _removes(name, args.get("inputs"))


#: ADR-051: typed tools whose argument asks for a removal (tool → argument → values).
REMOVING_ARGUMENTS: dict[str, tuple[str, frozenset[str]]] = {
    "edit_curtain_grid": ("operation", frozenset({"remove_segments"})),
    "set_mep_insulation": ("operation", frozenset({"remove"})),
}

#: ADR-051: tools that run code written by the assistant; their dry-run receipt decides whether
#: keeping them deletes (typed tools are judged by name and arguments only).
ASSISTANT_CODE = frozenset({"baked.run", "run_baked_tool", "run", "run_modify"})


def _removes(name: str, inputs: Any) -> bool:
    """A typed tool that deletes by name, or by an argument that asks for a removal."""
    if name in DELETES:
        return True
    rule = REMOVING_ARGUMENTS.get(name)
    return bool(rule and isinstance(inputs, dict) and inputs.get(rule[0]) in rule[1])


def runs_assistant_code(op: str, args: dict[str, Any]) -> bool:
    """``run`` in modify mode, ``run_baked_tool``, or a batch holding one of them (ADR-051)."""
    if op == "run":
        return True
    name = str(args.get("name") or "")
    if name == "batch":
        # Defensive: the add-in refuses such a batch ("batch items must be typed write tools").
        items = (args.get("inputs") or {}).get("items") or []
        return any(isinstance(i, dict) and i.get("tool") in ASSISTANT_CODE for i in items)
    return op == "tool" and name in ASSISTANT_CODE


def deleted_ids(changes: Any, limit: int = 10) -> list[str]:
    """The first deleted element ids among the receipt's samples (at most ``limit``)."""
    samples = changes.get("samples") if isinstance(changes, dict) else None
    ids = [
        str(s.get("id"))
        for s in samples or []
        if isinstance(s, dict) and s.get("kind") == "deleted" and s.get("id") is not None
    ]
    return ids[:limit]


def overwrites(result: dict[str, Any]) -> list[str]:
    """What a dry run announced it would overwrite (ADR-041 §3): existing files, a loaded family
    replaced. Empty when nothing would be."""
    run = result.get("run") if isinstance(result.get("run"), dict) else result
    found: list[str] = []
    for f in run.get("files") or [] if isinstance(run, dict) else []:
        if isinstance(f, dict) and f.get("existed"):
            found.append(f"the file {f.get('path')}")
    inner = result.get("result")
    if isinstance(inner, dict):
        # edit_family on a family of the model reloads it: the change asked for, not an overwrite.
        own_reload = result.get("tool") == "edit_family" and inner.get("source") == "model"
        if inner.get("replaced") and not own_reload:
            found.append(f"the loaded family {inner.get('family')}")
        file = inner.get("file")
        if isinstance(file, dict) and file.get("existed") and not file.get("written"):
            # The family tools report the file a dry run would have written (the guard saw no save).
            if f"the file {file.get('path')}" not in found:
                found.append(f"the file {file.get('path')}")
    return found


def large_change(changes: Any) -> int | None:
    """Elements a dry run added and modified, when above :data:`AGREEMENT_THRESHOLD` (ADR-042 §3);
    counts may be totals or per-category maps."""
    if not isinstance(changes, dict):
        return None
    total = _count(changes.get("added")) + _count(changes.get("modified"))
    return total if total > AGREEMENT_THRESHOLD else None


def deleted_count(changes: Any) -> int:
    """Elements a dry run deleted (audit R8); a total or a per-category map, 0 when unknown."""
    return _count(changes.get("deleted")) if isinstance(changes, dict) else 0


def _count(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, dict):
        return sum(_count(v) for v in value.values())
    return 0


def fingerprint(op: str, args: dict[str, Any], expected_document: dict[str, Any] | None) -> str:
    stable = {k: v for k, v in args.items() if k not in _VOLATILE}
    text = json.dumps([op, stable, expected_document or {}], sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _summary(changes: dict[str, Any]) -> str:
    parts = [f"{changes.get(k, 0)} {k}" for k in ("added", "modified", "deleted")]
    return ", ".join(parts)


# -- the forms shown by the client (MCP elicitation) --------------------------------------------

try:  # pydantic ships with mcp
    from pydantic import BaseModel, Field

    class ModeChoice(BaseModel):
        # Elicitation accepts primitive fields only: a str whose schema lists the two values.
        mode: str = Field(
            description="Heimdall: almost full auto, dry run first, asks before deleting. "
            "Loki: minimum guards, everything kept at once.",
            json_schema_extra={"enum": list(MODES)},
        )

    class Agreement(BaseModel):
        go_ahead: bool = Field(description="Yes to make this change")

except ImportError:  # pragma: no cover
    ModeChoice = Agreement = dict  # type: ignore[assignment,misc]
