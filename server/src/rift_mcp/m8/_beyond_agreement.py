# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""One agreement for a change across several files (M8 fragment ``beyond``, ADR-043).

``for_each_document`` keeps one typed write in several documents and saves them. Heimdall asks
the user before a change that cannot be undone from Revit (ADR-037): a saved file is one. The run
asks **once**, through the existing mechanism of :class:`rift_mcp.mode.ModeState` (the client's
form, or ``CONFIRM_IN_CHAT`` with a token that ``confirm_change`` accepts), with the list of files,
the tool, its arguments and the summed dry-run receipt. Once the user agreed, the per-file keeps
that would ask on their own (a tool that deletes, an overwrite, more than 1000 elements, a save
over an existing file) are approved for this run only, by their exact fingerprints, and whatever
was not used is withdrawn at the end of the run.

``mode.py`` is a shared file that a domain does not edit (ADR-043): this adapter calls its
agreement step and its token table, which are private. ``test_m8_beyond.py`` pins the behaviour,
and ``changelog/beyond.md`` asks the integrator for a public ``ModeState.agree`` /
``ModeState.preapprove`` so that this module can drop the private access.
"""

from __future__ import annotations

import secrets
from typing import Any

from ..errors import RiftError
from ..mode import CONFIRM_TTL_S, HEIMDALL, fingerprint


def heimdall(client: Any) -> bool:
    modes = getattr(client, "modes", None)
    return modes is not None and getattr(modes, "mode", None) == HEIMDALL


def mode_of(client: Any) -> str | None:
    modes = getattr(client, "modes", None)
    return getattr(modes, "mode", None) if modes is not None else None


def _private(modes: Any, name: str) -> Any:
    member = getattr(modes, name, None)
    if member is None:
        raise RiftError(
            "INTERNAL",
            f"ModeState.{name} is not available: the multi-document agreement needs it "
            "(see changelog/beyond.md, Pour l'intégrateur)",
        )
    return member


def run_key(payload: dict[str, Any]) -> str:
    """The fingerprint of a whole multi-document run (what the user agrees to)."""
    return fingerprint("tool", {"name": "for_each_document", "inputs": payload}, None)


async def agree_once(
    client: Any,
    *,
    payload: dict[str, Any],
    question: str,
    files: list[str],
    receipt: dict[str, int],
    details: dict[str, Any],
) -> None:
    """Asks the user once in Heimdall (nothing in Loki). Raises ``CONFIRM_IN_CHAT`` (with the
    token, the files and the per-file receipts in its details) or ``USER_DECLINED``."""
    if not heimdall(client):
        return
    modes = client.modes
    key = run_key(payload)
    receipts = _private(modes, "_receipts")
    receipts[key] = receipt
    shown = ", ".join(files[:10]) + (f" and {len(files) - 10} more" if len(files) > 10 else "")
    document = {"title": f"{len(files)} file(s): {shown}"}
    try:
        await _private(modes, "_agreement")(key, question, document, None, None)
    except RiftError as exc:
        if exc.code == "CONFIRM_IN_CHAT":
            merged = {**(exc.details or {}), **details}
            raise RiftError(exc.code, exc.message, merged) from None
        raise
    finally:
        receipts.pop(key, None)


def change_key(
    name: str, inputs: dict[str, Any], document: str | None, extra: dict[str, Any] | None = None
) -> str:
    """The fingerprint ``ModeState.before`` computes for ``op: tool`` with these arguments
    (volatile keys such as ``dry_run`` and ``timeout_s`` are left out by ``fingerprint``)."""
    from ..tools.run_query import expected_document

    args: dict[str, Any] = {
        "name": name,
        "inputs": {k: v for k, v in inputs.items() if v is not None},
    }
    args.update(extra or {})
    return fingerprint("tool", args, expected_document(document))


def preapprove(client: Any, keys: list[str]) -> list[str]:
    """Approves, for this run, the agreements these exact changes would ask (after the user's
    one yes). Returns the tokens to withdraw with :func:`withdraw`."""
    if not heimdall(client) or not keys:
        return []
    from ..mode import _Pending

    modes = client.modes
    tokens = _private(modes, "_tokens")
    made = []
    for key in keys:
        token = "run-" + secrets.token_hex(6)
        tokens[token] = _Pending(key, modes.clock() + CONFIRM_TTL_S, approved=True)
        made.append(token)
    return made


def withdraw(client: Any, tokens: list[str]) -> None:
    """Removes the approvals a run did not use, so that none outlives it."""
    if not tokens:
        return
    table = getattr(client.modes, "_tokens", {})
    for token in tokens:
        table.pop(token, None)
