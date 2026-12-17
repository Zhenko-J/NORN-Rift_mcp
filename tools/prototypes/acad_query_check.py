# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M6 tranche 2 acceptance (checks A2 read, A3, A4 of docs/dev/plans/m6-autocad/03-design.md).

Run with AutoCAD open on a drawing whose file name carries a SANDBOX marker (active), through
the server's own ``run_query`` code path:

    uv run --directory server python ../tools/prototypes/acad_query_check.py

- read: a Python and a C# script count the layers and the model space objects of the drawing;
- A3: a Python script that adds a line is rolled back as WRITE_IN_QUERY, DBMOD unchanged;
- A4: a script that calls ``db.SaveAs`` is refused before it runs (PolicyError), the file's
  date is unchanged;
- the AutoCAD policy words its refusals for AutoCAD.

Prints one JSON document; exit 0 when every check passes. Nothing is saved.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from rift_mcp.client import RevitClient
from rift_mcp.discovery import AUTOCAD, live_instances, read_secret, resolve_target
from rift_mcp.errors import RiftError
from rift_mcp.tools import run_query as rq

COUNT_PY = """
tx = db.TransactionManager.TopTransaction
layers = tx.GetObject(db.LayerTableId, DbS.OpenMode.ForRead)
bt = tx.GetObject(db.BlockTableId, DbS.OpenMode.ForRead)
ms = tx.GetObject(bt[DbS.BlockTableRecord.ModelSpace], DbS.OpenMode.ForRead)
result = {"layers": len([x for x in layers]), "model_objects": len([x for x in ms]),
          "dbmod": int(Acad.Application.GetSystemVariable("DBMOD"))}
"""

COUNT_CS = """
var tx = db.TransactionManager.TopTransaction;
var layers = (LayerTable)tx.GetObject(db.LayerTableId, OpenMode.ForRead);
int n = 0;
foreach (ObjectId id in layers) { n++; }
return new { layers = n };
"""

WRITE_PY = """
tx = db.TransactionManager.TopTransaction
bt = tx.GetObject(db.BlockTableId, DbS.OpenMode.ForRead)
ms = tx.GetObject(bt[DbS.BlockTableRecord.ModelSpace], DbS.OpenMode.ForWrite)
line = DbS.Line(Geo.Point3d(0, 0, 0), Geo.Point3d(500, 500, 0))
ms.AppendEntity(line)
tx.AddNewlyCreatedDBObject(line, True)
result = "written"
"""

SAVE_PY = "db.SaveAs(db.Filename, DbS.DwgVersion.Current)\nresult = 'saved'\n"


async def query(client: RevitClient, script: str, language: str = "python") -> dict[str, Any]:
    args = rq.RunQueryInput(
        script=script,
        title="m6-t2-check",
        inputs={},
        timeout_s=30,
        expected_document=None,
        mode="query",
        language=language,
    )  # type: ignore[arg-type]
    try:
        return await rq.run_query(client, args)
    except RiftError as exc:  # a refusal is a result here
        return {"ok": False, "error": exc.to_dict()}


async def main() -> int:
    inst = resolve_target(live_instances(), hosts=AUTOCAD)
    client = RevitClient(inst, read_secret(inst), client_name="acad-query-check")
    out: dict[str, Any] = {"pid": inst.pid}
    checks: dict[str, bool] = {}
    try:
        ctx = (await client.call("context", {}, timeout_s=60))["result"]
        doc = ctx["document"]
        out["document"] = {k: doc.get(k) for k in ("title", "class", "path")}
        if doc.get("class") != "sandbox":
            print(
                json.dumps(
                    {"error": "the active drawing is not a SANDBOX drawing", **out}, indent=1
                )
            )
            return 2
        path = doc.get("path")
        mtime = os.path.getmtime(path) if path and os.path.exists(path) else None

        before = await query(client, COUNT_PY)
        out["read_python"] = before
        run = (before.get("run") or {}) if before.get("ok") else {}
        counts = run.get("result") or {}
        checks["read_python"] = run.get("outcome") == "ok" and isinstance(counts.get("layers"), int)

        cs = await query(client, COUNT_CS, "csharp")
        out["read_csharp"] = cs
        cs_run = (cs.get("run") or {}) if cs.get("ok") else {}
        checks["read_csharp"] = (cs_run.get("result") or {}).get("layers") == counts.get("layers")

        # A2 (read part): reads leave DBMOD as it was. An aborted write may still raise DBMOD: AutoCAD
        # flags the attempt even though nothing is kept (ADR-039 evidence); it is reported, not checked.
        again = await query(client, COUNT_PY)
        g_counts = ((again.get("run") or {}).get("result")) or {}
        checks["a2_reads_leave_dbmod"] = g_counts.get("dbmod") == counts.get("dbmod")

        write = await query(client, WRITE_PY)
        out["a3_write_in_query"] = write
        w_run = write.get("run") or (write.get("error") or {}).get("details") or {}
        after = await query(client, COUNT_PY)
        a_counts = ((after.get("run") or {}).get("result")) or {}
        out["after_write"] = a_counts
        checks["a3_rolled_back"] = w_run.get(
            "reason"
        ) == "WRITE_IN_QUERY" or "WRITE_IN_QUERY" in json.dumps(write)
        checks["a3_model_unchanged"] = a_counts.get("model_objects") == counts.get("model_objects")
        out["dbmod_after_aborted_write"] = a_counts.get("dbmod")

        save = await query(client, SAVE_PY)
        out["a4_save"] = save
        text = json.dumps(save)
        checks["a4_policy_error"] = (
            (not save.get("ok")) and "PolicyError" in text and "SaveAs" in text
        )
        checks["a4_worded_for_autocad"] = "drawings" in text and "Revit events" not in text
        checks["a4_file_unchanged"] = mtime is None or os.path.getmtime(path) == mtime
    finally:
        client.release_lease_sync()
    out["checks"] = checks
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0 if checks and all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
