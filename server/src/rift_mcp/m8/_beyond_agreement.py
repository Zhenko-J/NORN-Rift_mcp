# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""One agreement for a change across several files (M8 fragment ``beyond``, ADR-043).

``for_each_document`` keeps one typed write in several documents and saves them. Heimdall asks
the user before a change that cannot be undone from Revit (ADR-037): a saved file is one. The run
asks **once**, through :meth:`rift_mcp.mode.ModeState.agree_to_files` (the client's form, or
``CONFIRM_IN_CHAT`` with a token that ``confirm_change`` accepts), with the list of files, the
tool, its arguments and every file's dry-run receipt. Once the user agreed, the per-file keeps
that would ask on their own (a tool that deletes, an overwrite, more than 1000 elements, a save
over an existing file) are approved for this run only, by their exact fingerprints
(:meth:`~rift_mcp.mode.ModeState.preapprove`), and whatever was not used is withdrawn at the end
of the run (:meth:`~rift_mcp.mode.ModeState.withdraw`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..mode import HEIMDALL, fingerprint


def heimdall(client: Any) -> bool:
    modes = getattr(client, "modes", None)
    return modes is not None and getattr(modes, "mode", None) == HEIMDALL


def mode_of(client: Any) -> str | None:
    modes = getattr(client, "modes", None)
    return getattr(modes, "mode", None) if modes is not None else None


def run_key(payload: dict[str, Any]) -> str:
    """The fingerprint of a whole multi-document run (what the user agrees to)."""
    return fingerprint("tool", {"name": "for_each_document", "inputs": payload}, None)


async def agree_once(
    client: Any,
    *,
    payload: dict[str, Any],
    question: str,
    files: Mapping[str, Mapping[str, Any] | None],
    details: dict[str, Any],
) -> None:
    """Asks the user once in Heimdall (nothing in Loki). ``files`` maps each file to its dry-run
    receipt. Raises ``CONFIRM_IN_CHAT`` (with the token, the files and their receipts in its
    details) or ``USER_DECLINED``."""
    if not heimdall(client):
        return
    await client.modes.agree_to_files(run_key(payload), question, files, details)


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
    return client.modes.preapprove(keys)


def withdraw(client: Any, tokens: list[str]) -> None:
    """Removes the approvals a run did not use, so that none outlives it."""
    if tokens:
        client.modes.withdraw(tokens)
