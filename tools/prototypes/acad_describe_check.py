# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M6 tranche 3 acceptance (check A7 of docs/dev/plans/m6-autocad/03-design.md).

Run with AutoCAD open on a SANDBOX copy of a drawing received from outside, active:

    uv run --directory server python ../tools/prototypes/acad_describe_check.py [out.json]

Calls the six typed reads through the server's own code path, checks that they agree with each
other (layer counts, block insertions, xrefs, layouts), and prints the figures to compare with
AutoCAD's own: the layer manager (number of layers), BCOUNT (insertions per block), the XREF
palette (references and state) and the layout tabs. Writes the full answers to out.json when
given. Nothing is changed in the drawing.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from rift_mcp.client import RevitClient
from rift_mcp.discovery import AUTOCAD, live_instances, read_secret, resolve_target
from rift_mcp.tools import typed

TOOLS = (
    "acad_describe_drawing",
    "acad_list_layers",
    "acad_list_blocks",
    "acad_list_xrefs",
    "acad_list_layouts",
)


async def main(out_path: str | None) -> int:
    inst = resolve_target(live_instances(), hosts=AUTOCAD)
    client = RevitClient(inst, read_secret(inst), client_name="acad-describe-check")
    answers: dict[str, Any] = {}
    try:
        ctx = (await client.call("context", {}, timeout_s=60))["result"]
        doc = ctx["document"]
        if doc.get("class") != "sandbox":
            print(json.dumps({"error": "the active drawing is not a SANDBOX copy", "doc": doc}))
            return 2
        for name in TOOLS:
            answers[name] = await typed.call_typed(client, name, False, {"timeout_s": 300})
        answers["acad_find_entities"] = await typed.call_typed(
            client, "acad_find_entities", False, {"limit": 1, "timeout_s": 300}
        )
    finally:
        client.release_lease_sync()

    d = answers["acad_describe_drawing"]["result"]
    layers = answers["acad_list_layers"]["result"]
    blocks = answers["acad_list_blocks"]["result"]
    xrefs = answers["acad_list_xrefs"]["result"]
    layouts = answers["acad_list_layouts"]["result"]
    found = answers["acad_find_entities"]["result"]
    total = d["counts"]["objects_model"] + d["counts"]["objects_paper"]
    checks = {
        "layers_agree": {r["name"]: r["objects"] for r in d["layers"]}
        == {r["name"]: r["objects"] for r in layers},
        "layer_counts_sum_to_total": sum(r["objects"] for r in layers) == total,
        "find_counts_every_entity": found["count"] == total,
        "blocks_agree": {r["name"]: r["inserts"] for r in d["blocks"]}
        == {r["name"]: r["inserts"] for r in blocks if not r["anonymous"]},
        "xrefs_agree": sorted(r["name"] for r in d["xrefs"]) == sorted(r["name"] for r in xrefs),
        "layouts_agree": [r["name"] for r in d["layouts"]] == [r["name"] for r in layouts],
    }
    summary = {
        "drawing": d["drawing"],
        "units": d["units"],
        "counts": {k: v for k, v in d["counts"].items() if k != "by_class"},
        "by_class": d["counts"]["by_class"],
        "compare_in_autocad": {
            "layer manager — number of layers": len(layers),
            "BCOUNT — insertions per block": {
                r["name"]: r["inserts"] for r in blocks if r["inserts"]
            },
            "XREF palette — references": {r["name"]: r["status"] for r in xrefs},
            "layout tabs": [r["name"] for r in layouts if not r["model"]],
        },
        "checks": checks,
    }
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(answers, f, indent=1, ensure_ascii=False)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else None)))
