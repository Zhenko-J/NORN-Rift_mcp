# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M6 tranche 1 prototype (ADR-039): undo and inactive-drawing questions, asked to a real AutoCAD.

Run with AutoCAD open on a drawing whose file name carries a SANDBOX marker (the probe refuses any
other drawing), and, for the inactive-drawing question, a second drawing open:

    uv run --directory server python ../tools/prototypes/acad_undo_probe.py

1. ``get_context`` through the real signed pipe;
2. ``probe.undo.make``: one job, two transactions, each committing one line (command context);
3. ``probe.undo.u``: one ``U`` posted as the user would type it;
4. ``probe.undo.check``: are both lines gone? (one undo entry for the whole job);
5. ``probe.inactive``: can a transaction be held on the drawings that are not active?

Prints one JSON document; nothing is saved, the drawing is left as it was after the ``U``.
"""

from __future__ import annotations

import json
import sys
import time

from rift_mcp.client import RevitClient
from rift_mcp.discovery import AUTOCAD, live_instances, read_secret, resolve_target


def main() -> int:
    inst = resolve_target(live_instances(), hosts=AUTOCAD)
    client = RevitClient(inst, read_secret(inst), client_name="acad-undo-probe")
    out: dict[str, object] = {"pid": inst.pid, "pipe": inst.pipe}
    try:
        ctx = client.call_sync("context", timeout_s=60)
        out["context"] = ctx.get("result")
        made = client.call_sync("tool", {"name": "probe.undo.make"}, timeout_s=60)["result"]
        out["make"] = made
        out["undo"] = client.call_sync("tool", {"name": "probe.undo.u"}, timeout_s=60)["result"]
        time.sleep(2.0)  # the posted U runs once AutoCAD is idle again
        out["check"] = client.call_sync(
            "tool",
            {"name": "probe.undo.check", "inputs": {"handles": made["handles"]}},
            timeout_s=60,
        )["result"]
        out["inactive"] = client.call_sync("tool", {"name": "probe.inactive"}, timeout_s=60)[
            "result"
        ]
        objects = out["check"]["objects"]  # type: ignore[index]
        out["one_undo_entry"] = all(o["erased"] for o in objects)
    finally:
        client.release_lease_sync()
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if out.get("one_undo_entry") else 1


if __name__ == "__main__":
    sys.exit(main())
