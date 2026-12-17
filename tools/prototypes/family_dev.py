# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Try the working copy of Tools/_family.py inside Revit without reinstalling the add-in.

The body of create_family executes the repository's _family.py as a throw-away module (F), then a
body given on the command line or in a file; everything is a dry run on the active SANDBOX
document. Saving is not covered (the throw-away module has no run context).

    uv run --directory server python ../tools/prototypes/family_dev.py <template> <body.py> [--place]
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from rift_mcp.client import RevitClient
from rift_mcp.discovery import live_instances, read_secret, resolve_target
from rift_mcp.errors import RiftError
from rift_mcp.mode import HEIMDALL, ModeState
from rift_mcp.tools import typed

HERE = os.path.dirname(os.path.abspath(__file__))
PRELUDE = os.path.join(HERE, "..", "addin", "src", "Rift.Scripting", "Tools", "_family.py")

WRAPPER = """
import types
_ns = {}
exec(inputs['src'], _ns)
F = types.SimpleNamespace(**_ns)
exec(inputs['dev_body'], {'fdoc': fdoc, 'doc': fdoc, 'project': project, 'app': app, 'F': F, 'MM': MM, 'print': print, 'inputs': inputs})
"""


async def main(template: str, body_file: str, place: bool) -> int:
    pid = int(os.environ["RIFT_PID"]) if os.environ.get("RIFT_PID") else None
    inst = resolve_target(live_instances(), pid=pid)
    client = RevitClient(inst, read_secret(inst), client_name="rift-family-dev")
    client.modes = ModeState(mode=HEIMDALL, chosen_by="dev")
    src = open(PRELUDE, encoding="utf-8").read()
    body = open(body_file, encoding="utf-8").read()
    try:
        ctx = (await client.call("context", {}, timeout_s=60))["result"]
        title = ctx["document"]["title"]
        try:
            out = await typed.call_typed(
                client,
                "create_family",
                True,
                {
                    "template": template,
                    "name": "RIFT dev " + os.path.basename(body_file).split(".")[0],
                    "body": WRAPPER,
                    "src": src,
                    "dev_body": body,
                    "place": True if place else None,
                    "expected_document": title,
                    "dry_run": True,
                    "timeout_s": 300,
                },
            )
        except RiftError as exc:
            out = {"ok": False, "error": exc.to_dict()}
    finally:
        client.release_lease_sync()
    run = out.get("run") or (out.get("error") or {}).get("details") or {}
    print(
        json.dumps(
            {
                "outcome": out.get("outcome") or run.get("outcome"),
                "error": (out.get("error") or {}).get("message")
                or (run.get("error") or {}).get("message"),
                "traceback": (run.get("error") or {}).get("traceback"),
                "result": out.get("result"),
                "documents": run.get("documents"),
                "stdout": run.get("stdout"),
                "changes": {k: (run.get("changes") or {}).get(k) for k in ("added", "modified")},
            },
            indent=1,
            ensure_ascii=True,
            default=str,
        )
    )
    return 0 if out.get("ok", True) and not run.get("error") else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1], sys.argv[2], "--place" in sys.argv)))
