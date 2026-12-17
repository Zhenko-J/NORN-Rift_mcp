# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Family authoring acceptance (criteria 1 to 6 of docs/dev/plans/family-authoring/01-product.md).

Run with Revit open on a SANDBOX document (its file name carries a SANDBOX marker), through the
server's own code path, in Heimdall as rift-mcp selftest does (dry run, then keep):

    uv run --directory server python ../tools/prototypes/family_recette.py [--keep]

Without --keep every scenario is a dry run (nothing lasting, no file). With --keep the table is
kept, placed 20 times, edited and reloaded, and the wall type is kept: one undo entry each.
Prints one JSON document; exit 0 when every check passes.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from typing import Any

from rift_mcp.client import RevitClient
from rift_mcp.discovery import live_instances, read_secret, resolve_target
from rift_mcp.errors import RiftError
from rift_mcp.mode import HEIMDALL, ModeState
from rift_mcp.tools import run_modify as rm
from rift_mcp.tools import run_query as rq
from rift_mcp.tools import typed

TABLE_BODY = """
F.param(fdoc, "Width", "length", value=1600)
F.param(fdoc, "Depth", "length", value=800)
F.param(fdoc, "Height", "length", value=750)
F.param(fdoc, "Top thickness", "length", value=30)
F.param(fdoc, "Leg size", "length", value=60)
F.param(fdoc, "Top material", "material")
F.param(fdoc, "Leg material", "material")
F.ref_plane(fdoc, "Left", -800, "x", "left")
F.ref_plane(fdoc, "Right", 800, "x", "right")
F.ref_plane(fdoc, "Front", -400, "y", "front")
F.ref_plane(fdoc, "Back", 400, "y", "back")
F.ref_plane(fdoc, "Bottom", 0, "z", "bottom")
F.ref_plane(fdoc, "Top", 750, "z", "top")
F.ref_plane(fdoc, "Under top", 720, "z", "weak")
F.ref_plane(fdoc, "Left leg", -740, "x", "weak")
F.ref_plane(fdoc, "Right leg", 740, "x", "weak")
F.ref_plane(fdoc, "Front leg", -340, "y", "weak")
F.ref_plane(fdoc, "Back leg", 340, "y", "weak")
F.label_dim(fdoc, "Left", "Right", "Width", offset_mm=600)
F.equal_dim(fdoc, ["Left", "center_x", "Right"], offset_mm=700)
F.label_dim(fdoc, "Front", "Back", "Depth", offset_mm=1000)
F.equal_dim(fdoc, ["Front", "center_y", "Back"], offset_mm=1100)
F.label_dim(fdoc, "Bottom", "Top", "Height", offset_mm=1000)
F.label_dim(fdoc, "Under top", "Top", "Top thickness", offset_mm=1200)
F.label_dim(fdoc, "Left", "Left leg", "Leg size", offset_mm=-600)
F.label_dim(fdoc, "Right leg", "Right", "Leg size", offset_mm=-600)
F.label_dim(fdoc, "Front", "Front leg", "Leg size", offset_mm=-1000)
F.label_dim(fdoc, "Back leg", "Back", "Leg size", offset_mm=-1000)
F.subcategory(fdoc, "Table top")
F.subcategory(fdoc, "Table legs")
F.box(fdoc, "Left", "Right", "Front", "Back", "Under top", "Top", subcategory="Table top", material_param="Top material")
for (a, b, c, d) in (("Left", "Left leg", "Front", "Front leg"), ("Right leg", "Right", "Front", "Front leg"),
                     ("Left", "Left leg", "Back leg", "Back"), ("Right leg", "Right", "Back leg", "Back")):
    F.box(fdoc, a, b, c, d, "Bottom", "Under top", subcategory="Table legs", material_param="Leg material")
F.set_type(fdoc, "1600x800", {"Width": 1600, "Depth": 800, "Height": 750})
F.set_type(fdoc, "1200x600", {"Width": 1200, "Depth": 600, "Height": 720})
F.set_type(fdoc, "2000x900", {"Width": 2000, "Depth": 900, "Height": 760})
"""

SHELF_BODY = """
F.param(fdoc, "Shelf", "yesno", value=1)
F.param(fdoc, "Shelf height", "length", value=200)
F.ref_plane(fdoc, "Shelf top", 220, "z", "weak")
F.ref_plane(fdoc, "Shelf bottom", 200, "z", "weak")
F.label_dim(fdoc, "Bottom", "Shelf bottom", "Shelf height", offset_mm=1400)
shelf = F.box(fdoc, "Left leg", "Right leg", "Front leg", "Back leg", "Shelf bottom", "Shelf top", subcategory="Table top", material_param="Top material")
F.associate(fdoc, shelf, "Visible", "Shelf")
F.set_type(fdoc, "1600x800", {"Top thickness": 40})
"""

SYMBOL_BODY = """
F.detail_lines(fdoc, [(-300, -200), (300, -200), (0, 300)], closed=True)
F.text(fdoc, "N", (0, -50))
"""

LABEL_BODY = """
from Autodesk.Revit.DB import *
F.detail_lines(fdoc, [(-4, -2), (4, -2), (4, 2), (-4, 2)], closed=True)
try:
    F.label(fdoc, (0, 0))
except ValueError as e:
    print("no source:", e)
src = F.open_family(project, inputs["label_source"])
el = F.label(fdoc, (0, 0), source=src)
print("copied label", el.Id.Value, F.labels(fdoc))
"""

TITLEBLOCK_BODY = """
F.detail_lines(fdoc, [(10, 10), (410, 10), (410, 287), (10, 287)], closed=True)
F.detail_lines(fdoc, [(220, 10), (220, 60), (410, 60)], closed=False)
F.text(fdoc, "PROJECT", (300, 40))
"""

#: A door tag of the library loaded in the SANDBOX document (its labels are copied; the name depends on the template).
LABEL_SOURCE = os.environ.get("RIFT_LABEL_SOURCE", "Etiquette de porte")

COUNT_FAMILIES = "from Autodesk.Revit.DB import *\nresult = {'families': len(list(FilteredElementCollector(doc).OfClass(Family))), 'docs': len([d for d in app.Documents if not d.IsLinked])}\n"

PLACE_20 = """
from Autodesk.Revit.DB import *
import rift_family as F
fam = [f for f in FilteredElementCollector(doc).OfClass(Family) if f.Name == inputs['family']][0]
ids = []
t = Transaction(doc, "place 20")
t.Start()
try:
    for i in range(20):
        inst = F.place(doc, fam, inputs['type'], None, (i * 2500, 0, 0))
        ids.append(inst.Id.Value)
    t.Commit()
except Exception:
    t.RollBack()
    raise
result = ids
"""

MEASURE = """
from Autodesk.Revit.DB import *
fam = [f for f in FilteredElementCollector(doc).OfClass(Family) if f.Name == inputs['family']]
out = {'instances': 0, 'sizes': {}, 'types': []}
if fam:
    fam = fam[0]
    for sid in fam.GetFamilySymbolIds():
        s = doc.GetElement(sid)
        out['types'].append(s.Name)
        insts = list(FilteredElementCollector(doc).OfClass(FamilyInstance).WherePasses(FamilyInstanceFilter(doc, sid)))
        out['instances'] += len(insts)
        if insts:
            bb = insts[0].get_BoundingBox(None)
            out['sizes'][s.Name] = [round((bb.Max.X - bb.Min.X) * 304.8, 2), round((bb.Max.Y - bb.Min.Y) * 304.8, 2), round((bb.Max.Z - bb.Min.Z) * 304.8, 2)]
    fm_params = []
result = out
"""

WALL_TYPES = """
from Autodesk.Revit.DB import *
walls = [t for t in FilteredElementCollector(doc).OfClass(WallType) if t.Kind == WallKind.Basic]
floors = list(FilteredElementCollector(doc).OfClass(FloorType))
mats = [m.Name for m in FilteredElementCollector(doc).OfClass(Material)][:6]
result = {'wall': walls[0].Name if walls else None, 'floor': floors[0].Name if floors else None, 'materials': mats}
"""

READ_LAYERS = """
from Autodesk.Revit.DB import *
t = [t for t in FilteredElementCollector(doc).WhereElementIsElementType() if isinstance(t, (WallType, FloorType)) and t.Name == inputs['name']]
if not t:
    result = None
else:
    cs = t[0].GetCompoundStructure()
    result = [{'function': str(l.Function), 'width': round(l.Width * 304.8, 3), 'core': cs.IsCoreLayer(i)} for i, l in enumerate(cs.GetLayers())]
"""


async def query(client: RevitClient, script: str, inputs: dict[str, Any] | None = None) -> Any:
    out = await rq.run_query(
        client, rq.RunQueryInput(script=script, title="family-recette", inputs=inputs or {})
    )
    return out["run"]["result"]


async def modify(
    client: RevitClient,
    script: str,
    title: str,
    doc: str,
    keep: bool,
    inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    args = rm.RunModifyInput(
        script=script, expected_document=doc, title=title, inputs=inputs or {}, dry_run=True
    )
    out = await rm.run_modify(client, args)
    if keep and out.get("ok"):
        out = await rm.run_modify(
            client,
            rm.RunModifyInput(
                script=script,
                expected_document=doc,
                title=title,
                inputs=inputs or {},
                dry_run=False,
            ),
        )
    return out


async def tool(client: RevitClient, tool_name: str, keep: bool, **kwargs: Any) -> dict[str, Any]:
    try:
        out = await typed.call_typed(client, tool_name, True, {**kwargs, "dry_run": True})
    except RiftError as exc:
        return {"ok": False, "error": exc.to_dict()}
    if not keep or out.get("outcome") != "rolled_back":
        return out
    try:
        return await typed.call_typed(client, tool_name, True, {**kwargs, "dry_run": False})
    except RiftError as exc:
        if exc.code == "CONFIRM_IN_CHAT":
            # The operator of the recette answers yes, as the user would in the chat (ADR-037 §3).
            client.modes.confirm((exc.details or {})["token"])
            kept = await typed.call_typed(client, tool_name, True, {**kwargs, "dry_run": False})
            kept["agreed"] = exc.message
            return kept
        return {"ok": False, "error": exc.to_dict(), "dry_run": out}


def brief(out: dict[str, Any]) -> dict[str, Any]:
    if not out.get("ok", True) or "error" in out:
        return {"error": out.get("error")}
    r = out.get("result") or {}
    return {
        "outcome": out.get("outcome"),
        "reason": out.get("reason"),
        "family": r.get("family"),
        "types": r.get("types"),
        "flex": r.get("flex"),
        "file": r.get("file"),
        "placed": r.get("placed"),
        "documents": (out.get("run") or {}).get("documents"),
        "files": (out.get("run") or {}).get("files"),
        "instances": r.get("instances"),
        "layers": r.get("layers"),
        "changes": {k: (out.get("changes") or {}).get(k) for k in ("added", "modified", "deleted")},
    }


async def main(keep: bool) -> int:
    pid = int(os.environ["RIFT_PID"]) if os.environ.get("RIFT_PID") else None
    inst = resolve_target(live_instances(), pid=pid)
    client = RevitClient(inst, read_secret(inst), client_name="rift-family-recette")
    client.modes = ModeState(mode=HEIMDALL, chosen_by="recette")
    out: dict[str, Any] = {"pid": inst.pid, "keep": keep}
    checks: dict[str, bool] = {}
    stamp = time.strftime("%H%M%S")
    folder = os.path.join(tempfile.gettempdir(), "rift-recette-" + stamp)
    os.makedirs(folder, exist_ok=True)
    try:
        ctx = (await client.call("context", {}, timeout_s=60))["result"]
        doc = ctx["document"]
        out["document"] = {k: doc.get(k) for k in ("title", "class", "path")}
        if doc.get("class") != "sandbox":
            print(
                json.dumps({"error": "the active document is not a SANDBOX copy", **out}, indent=1)
            )
            return 2
        title = doc["title"]
        before = await query(client, COUNT_FAMILIES)

        # ── criterion 6 first: a dry run leaves nothing ────────────────────────────────────
        table = "RIFT table " + stamp
        dry = await tool(
            client,
            "create_family",
            False,
            template="Metric Furniture",
            name=table,
            body=TABLE_BODY,
            save_to=folder,
            place=True,
            expected_document=title,
        )
        out["c6_dry_run"] = brief(dry)
        after = await query(client, COUNT_FAMILIES)
        checks["c6_nothing_lasting"] = after == before and not os.listdir(folder)
        dry_run = dry.get("run") or {}
        dry_file = (dry.get("result") or {}).get("file") or {}
        checks["c6_reports_file"] = (
            dry_file.get("written") is False and dry_file.get("existed") is False
        )
        checks["c6_family_document_closed"] = bool(dry_run.get("documents")) and all(
            d["closed"] for d in dry_run["documents"]
        )

        # ── criterion 1: a parametric table, three types, 1 mm ─────────────────────────────
        res = await tool(
            client,
            "create_family",
            keep,
            template="Metric Furniture",
            name=table,
            body=TABLE_BODY,
            save_to=folder,
            place={"type": "1600x800", "at_mm": [0, 0, 0]},
            expected_document=title,
        )
        out["c1_table"] = brief(res)
        r = res.get("result") or {}
        checks["c1_created_three_types"] = sorted(r.get("types") or []) == [
            "1200x600",
            "1600x800",
            "2000x900",
        ]
        checks["c1_flex_ok"] = all(v == "ok" for v in (r.get("flex") or {}).values()) and bool(
            r.get("flex")
        )
        size = ((r.get("placed") or {}).get("bbox_mm") or {}).get("size") or [0, 0, 0]
        checks["c1_size_within_1mm"] = all(abs(a - b) <= 1 for a, b in zip(size, [1600, 800, 750]))
        if keep:
            checks["c1_file_written"] = os.path.exists(os.path.join(folder, table + ".rfa"))
            measured = await query(client, MEASURE, {"family": table})
            out["c1_measured"] = measured
            checks["c1_in_project"] = measured["instances"] == 1

        # ── criterion 4: 20 instances, edit, reload ────────────────────────────────────────
        if keep:
            placed = await modify(
                client,
                PLACE_20,
                "place 20 tables",
                title,
                True,
                {"family": table, "type": "1200x600"},
            )
            out["c4_place_20"] = {
                "outcome": placed.get("outcome"),
                "added": (placed.get("changes") or {}).get("added"),
            }
            edited = await tool(
                client, "edit_family", True, family=table, body=SHELF_BODY, expected_document=title
            )
            out["c4_edit"] = brief(edited)
            measured = await query(client, MEASURE, {"family": table})
            out["c4_measured"] = measured
            checks["c4_instances_follow"] = measured["instances"] == 21
            checks["c4_reloaded"] = (
                edited.get("outcome") == "committed"
                and (edited.get("result") or {}).get("instances", {}).get("after") == 21
            )

        # ── criterion 2: annotation symbol, tag label, title block ─────────────────────────
        sym = await tool(
            client,
            "create_family",
            False,
            template="Metric Generic Annotation",
            name="RIFT north " + stamp,
            body=SYMBOL_BODY,
            place=True,
            expected_document=title,
        )
        out["c2_symbol"] = brief(sym)
        checks["c2_symbol_placed"] = bool((sym.get("result") or {}).get("placed"))
        tag = await tool(
            client,
            "create_family",
            False,
            template="Metric Door Tag",
            name="RIFT tag " + stamp,
            body=LABEL_BODY,
            label_source=LABEL_SOURCE,
            place=True,
            expected_document=title,
        )
        out["c2_tag_label"] = {"stdout": tag.get("stdout"), **brief(tag)}
        tag_out = (tag.get("run") or {}).get("stdout") or ""
        checks["c2_label_refused_without_source"] = "no source:" in tag_out
        checks["c2_label_copied_from_library"] = "copied label" in tag_out
        tb = await tool(
            client,
            "create_family",
            False,
            template="A3 metric",
            name="RIFT A3 " + stamp,
            body=TITLEBLOCK_BODY,
            expected_document=title,
        )
        out["c2_titleblock"] = brief(tb)
        checks["c2_titleblock_created"] = tb.get("outcome") in (
            "rolled_back",
            "committed",
        ) and bool((tb.get("result") or {}).get("family"))

        # ── criterion 3: a five-layer wall, a floor ────────────────────────────────────────
        kinds = await query(client, WALL_TYPES)
        out["c3_types"] = kinds
        mats = kinds["materials"]
        layers = [
            {"function": "finish1", "material": mats[0], "thickness_mm": 15},
            {"function": "substrate", "material": mats[1], "thickness_mm": 20},
            {"function": "structure", "material": mats[2], "thickness_mm": 200, "core": True},
            {"function": "insulation", "material": mats[3], "thickness_mm": 100},
            {"function": "finish2", "material": mats[4], "thickness_mm": 15},
        ]
        wall_name = "RIFT wall 5 " + stamp
        wall = await tool(
            client,
            "set_type_layers",
            keep,
            type=kinds["wall"],
            new_name=wall_name,
            layers=layers,
            wrapping={"inserts": "both", "ends": "exterior"},
            expected_document=title,
        )
        out["c3_wall"] = brief(wall)
        got = [
            (l["function"].lower(), l["thickness_mm"], l["core"])
            for l in (wall.get("result") or {}).get("layers") or []
        ]
        checks["c3_wall_layers"] = got == [
            ("finish1", 15.0, False),
            ("substrate", 20.0, False),
            ("structure", 200.0, True),
            ("insulation", 100.0, False),
            ("finish2", 15.0, False),
        ]
        checks["c3_wall_thickness"] = (wall.get("result") or {}).get("thickness_mm") == 350.0
        if keep:
            read = await query(client, READ_LAYERS, {"name": wall_name})
            checks["c3_wall_read_back"] = bool(read) and [round(l["width"], 1) for l in read] == [
                15,
                20,
                200,
                100,
                15,
            ]
        floor = await tool(
            client,
            "set_type_layers",
            False,
            type=kinds["floor"],
            new_name="RIFT floor " + stamp,
            layers=[
                {"function": "finish1", "thickness_mm": 20},
                {"function": "structure", "thickness_mm": 250, "core": True},
            ],
            expected_document=title,
        )
        out["c3_floor"] = brief(floor)
        checks["c3_floor_layers"] = (floor.get("result") or {}).get("thickness_mm") == 270.0
    finally:
        client.release_lease_sync()
    out["checks"] = checks
    out["folder"] = folder
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    return 0 if checks and all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--keep" in sys.argv)))
