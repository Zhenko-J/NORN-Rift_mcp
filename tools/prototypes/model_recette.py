# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M7 acceptance in Revit (docs/dev/plans/m7-coverage/05-acceptance.md): a small project modelled,
documented, measured and exchanged through the typed tools, on the SANDBOX document shown in
Revit, in Heimdall. Every change is dry-run, then kept with the same arguments; the document is a
throw-away copy that is never saved. Each step is read back by a read tool.

    RIFT_PID=<pid> RIFT_LINK=<absolute .rvt of a second SANDBOX copy> \
    RIFT_EXPORT=<absolute empty folder> uv run --directory server python ../tools/prototypes/model_recette.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from rift_mcp.client import RevitClient
from rift_mcp.discovery import live_instances, read_secret, resolve_target
from rift_mcp.errors import RiftError
from rift_mcp.mode import HEIMDALL, ModeState
from rift_mcp.tools import operations as ops
from rift_mcp.tools import run_query as rq
from rift_mcp.tools import typed

#: Reference geometry (mm), on two levels well above the template's own.
Z0, Z1 = 10000.0, 13000.0
W, D = 8000.0, 5000.0

TYPES = """
from Autodesk.Revit.DB import *
out = {}
cats = {"door": BuiltInCategory.OST_Doors, "window": BuiltInCategory.OST_Windows,
        "column": BuiltInCategory.OST_StructuralColumns, "beam": BuiltInCategory.OST_StructuralFraming}
for key, bic in cats.items():
    found = None
    for t in FilteredElementCollector(doc).OfCategory(bic).WhereElementIsElementType():
        hosted = isinstance(t, FamilySymbol) and t.Family.FamilyPlacementType == FamilyPlacementType.OneLevelBasedHosted
        if key in ("door", "window") and not hosted:
            continue
        found = t
        break
    out[key] = found.Id.Value if found is not None else None
from Autodesk.Revit.DB.Mechanical import DuctType, MechanicalSystemType
from Autodesk.Revit.DB.Plumbing import PipeType, PipingSystemType
for key, cls in (("duct", DuctType), ("pipe", PipeType), ("duct_system", MechanicalSystemType), ("pipe_system", PipingSystemType)):
    t = FilteredElementCollector(doc).OfClass(cls).FirstElement()
    out[key] = t.Id.Value if t is not None else None
out["phases"] = [p.Name for p in doc.Phases]
out["warnings"] = len(doc.GetWarnings())
result = out
"""


class Recette:
    def __init__(self, client: RevitClient, doc: str) -> None:
        self.client = client
        self.doc = doc
        self.steps: list[dict[str, Any]] = []

    async def read(self, tool_name: str, **inputs: Any) -> Any:
        out = await typed.call_typed(self.client, tool_name, False, {**inputs, "timeout_s": 300})
        return out.get("result")

    async def keep(self, tool_name: str, **inputs: Any) -> dict[str, Any]:
        """Dry run, then keep with the same arguments (Heimdall); the kept answer."""
        args = {**inputs, "expected_document": self.doc, "timeout_s": 300}
        dry = await typed.call_typed(self.client, tool_name, True, {**args, "dry_run": True})
        assert dry["outcome"] == "rolled_back", ("dry run", dry.get("outcome"), dry.get("run"))
        try:
            kept = await typed.call_typed(self.client, tool_name, True, {**args, "dry_run": False})
        except RiftError as exc:
            if exc.code != "CONFIRM_IN_CHAT":
                raise
            # Heimdall asks (a large change): the operator answers yes, as the user would.
            self.client.modes.confirm((exc.details or {})["token"])
            kept = await typed.call_typed(self.client, tool_name, True, {**args, "dry_run": False})
        assert kept["outcome"] == "committed", ("keep", kept.get("outcome"), kept.get("run"))
        return {
            "result": kept.get("result"),
            "dry_changes": dry.get("changes"),
            "changes": kept.get("changes"),
        }

    async def op(self, tool_name: str, **inputs: Any) -> Any:
        args = {**inputs, "expected_document": self.doc}
        try:
            return (await ops.call_op(self.client, tool_name, args)).get("result")
        except RiftError as exc:
            if exc.code != "CONFIRM_IN_CHAT":
                raise
            self.client.modes.confirm((exc.details or {})["token"])
            return (await ops.call_op(self.client, tool_name, args)).get("result")

    async def step(self, label: str, fn: Callable[[], Awaitable[Any]]) -> Any:
        started = time.monotonic()
        try:
            detail = await fn()
            status = "ok"
        except _Skip as skip:
            detail, status = str(skip), "skipped"
        except AssertionError as exc:
            detail, status = repr(exc.args)[:900], "failed"
        except RiftError as exc:
            detail, status = f"{exc.code}: {exc.message}"[:900], "failed"
        except Exception as exc:  # noqa: BLE001 - the report says what broke
            detail, status = f"{type(exc).__name__}: {exc}"[:900], "failed"
        self.steps.append(
            {
                "step": label,
                "status": status,
                "s": round(time.monotonic() - started, 2),
                "detail": detail,
            }
        )
        return detail if status == "ok" else None


class _Skip(Exception):
    pass


def first_id(r: Any) -> int:
    """The id a creation tool returned, whatever the shape of its answer."""
    if isinstance(r, dict):
        for key in ("id", "element_id"):
            if isinstance(r.get(key), int):
                return r[key]
        for key in ("ids", "created", "elements", "rooms", "tags"):
            v = r.get(key)
            if isinstance(v, dict):
                v = v.get("ids")
            if isinstance(v, list) and v:
                x = v[0]
                return x if isinstance(x, int) else x.get("id")
    raise AssertionError(("no id in", r))


def near(a: Any, b: float, tol: float = 0.5) -> bool:
    return isinstance(a, (int, float)) and abs(float(a) - b) <= tol


async def main() -> int:
    pid = int(os.environ["RIFT_PID"]) if os.environ.get("RIFT_PID") else None
    inst = resolve_target(live_instances(), pid=pid)
    client = RevitClient(inst, read_secret(inst), client_name="rift-model-recette")
    client.modes = ModeState(mode=HEIMDALL, chosen_by="recette")
    stamp = time.strftime("%H%M%S")
    ctx = (await client.call("context", {}, timeout_s=60))["result"]
    doc = ctx["document"]
    if not doc or doc.get("class") != "sandbox":
        print(json.dumps({"error": "the active document is not a SANDBOX copy"}))
        return 2
    r = Recette(client, doc["title"])
    ids: dict[str, Any] = {}
    started = time.monotonic()
    try:
        base = await rq.run_query(client, rq.RunQueryInput(script=TYPES, title="recette types"))
        types = base["run"]["result"]
        ids["types"] = types
        l0, l1 = f"RIFT L0 {stamp}", f"RIFT L1 {stamp}"

        async def levels() -> str:
            a = await r.keep("create_level", elevation_mm=Z0, name=l0, view_plans=True)
            b = await r.keep("create_level", elevation_mm=Z1, name=l1, view_plans=True)
            ids["plan"] = a["result"]["views"][0]["id"]
            ids["plan1"] = b["result"]["views"][0]["id"]
            got = {x["name"]: x for x in (await r.read("list_levels")) or [] if isinstance(x, dict)}
            assert l0 in got and l1 in got, sorted(got)[:5]
            return f"2 levels with their plans; {a['result']['elevation_mm']} / {b['result']['elevation_mm']}"

        await r.step("01 levels", levels)

        async def grids() -> str:
            made = []
            for name, a, b in (
                ("RA" + stamp, [0, -1000], [0, D + 1000]),
                ("RB" + stamp, [W, -1000], [W, D + 1000]),
                ("R1" + stamp, [-1000, 0], [W + 1000, 0]),
                ("R2" + stamp, [-1000, D], [W + 1000, D]),
            ):
                made.append(first_id((await r.keep("create_grid", from_mm=a, to_mm=b, name=name))["result"]))
            ids["grids"] = made
            return f"4 grids {made}"

        await r.step("02 grids", grids)

        async def walls() -> str:
            corners = [[0, 0], [W, 0], [W, D], [0, D]]
            made, lengths = [], []
            for i in range(4):
                k = await r.keep(
                    "create_wall", from_mm=corners[i], to_mm=corners[(i + 1) % 4], level=l0, height_mm=3000
                )
                made.append(first_id(k["result"]))
                lengths.append(k["result"].get("length_mm"))
            ids["walls"] = made
            geo = await r.read("get_element_geometry", element_ids=made[:1], detail=["box"])
            return f"walls {made} lengths {lengths}; box {json.dumps(geo)[:200]}"

        await r.step("03 walls", walls)
        boundary = [[0, 0], [W, 0], [W, D], [0, D]]

        async def floor_ceiling() -> str:
            f = await r.keep("create_floor", boundary_mm=boundary, level=l0)
            c = await r.keep("create_ceiling", boundary_mm=boundary, level=l0, height_offset_mm=2700)
            ids["floor"], ids["ceiling"] = first_id(f["result"]), first_id(c["result"])
            geo = await r.read("get_element_geometry", element_ids=[ids["floor"]], detail=["area", "box"])
            return f"floor {ids['floor']}, ceiling {ids['ceiling']}; floor {json.dumps(geo)[:300]}"

        await r.step("04 floor and ceiling", floor_ceiling)

        async def door_window() -> str:
            if not types.get("door") or not types.get("window"):
                raise _Skip("no door or window type in this template")
            d = await r.keep(
                "place_family_instance", type=types["door"], at_mm=[2000, 0, 0], level=l0, host=ids["walls"][0]
            )
            w = await r.keep(
                "place_family_instance", type=types["window"], at_mm=[W, 2500, 900], level=l0, host=ids["walls"][1]
            )
            ids["door"], ids["window"] = first_id(d["result"]), first_id(w["result"])
            rel = await r.read("get_element_relationships", element_ids=[ids["door"]], relations=["host"])
            return f"door {ids['door']}, window {ids['window']}; door host {json.dumps(rel)[:200]}"

        await r.step("05 door and window", door_window)

        async def rooms() -> str:
            await r.keep("create_room_separator", points_mm=[[4000, 0], [4000, D]], view=ids["plan"])
            m = await r.keep("create_room", level=l0, at_mm=[6000, 2500], name="RIFT manual", number="R-" + stamp)
            a = await r.keep("create_room", level=l0, all_enclosed=True, max_created=20)
            listed = await r.read("list_rooms", level=l0)
            rooms_ = listed.get("rooms") or []
            areas = sorted(round(x.get("area_m2") or 0, 2) for x in rooms_)
            ids["rooms"] = [x["id"] for x in rooms_]
            return f"manual {first_id(m['result'])}, auto {json.dumps(a['result'])[:150]}; areas {areas}"

        await r.step("06 rooms", rooms)

        async def tags() -> str:
            t = await r.keep("tag_elements", category="Rooms", view=ids["plan"], skip_tagged=True)
            out = f"rooms tagged {json.dumps(t['result'])[:150]}"
            if ids.get("door"):
                d = await r.keep("tag_elements", element_ids=[ids["door"]], view=ids["plan"])
                out += f"; door tagged {json.dumps(d['result'])[:120]}"
            empty = await r.read("find_empty_tags", view=ids["plan"])
            return out + f"; empty tags {empty.get('total')}"

        await r.step("07 tags", tags)

        async def dimension() -> str:
            k = await r.keep(
                "create_dimension",
                view=ids["plan"],
                element_ids=[ids["walls"][0], ids["walls"][2]],
                reference="faces",
                offset_mm=1500,
            )
            und = await r.read("find_undimensioned_elements", view=ids["plan"], category="Walls")
            return f"dimension {json.dumps(k['result'])[:200]}; undimensioned walls {und.get('total')}"

        await r.step("08 dimension", dimension)

        async def text() -> str:
            k = await r.keep("create_text_note", view=ids["plan"], at_mm=[4000, -2500], text="RIFT recette " + stamp)
            return json.dumps(k["result"])[:200]

        await r.step("09 text", text)

        async def views() -> str:
            s = await r.keep(
                "create_view",
                view_type="section",
                name="RIFT section " + stamp,
                section_box={"from_mm": [-1000, 2500], "to_mm": [W + 1000, 2500], "depth_mm": 3000,
                             "bottom_mm": Z0 - 500, "top_mm": Z1 + 500},
            )
            v3 = await r.keep("create_view", view_type="3d", name="RIFT 3D " + stamp)
            ids["section"], ids["view3d"] = first_id(s["result"]), first_id(v3["result"])
            return f"section {ids['section']}, 3D {ids['view3d']}"

        await r.step("10 section and 3D", views)

        async def sheet() -> str:
            number = "R-" + stamp
            await r.keep("create_sheet", number=number, name="RIFT recette")
            await r.keep("place_view_on_sheet", view=ids["plan"], sheet=number, x_mm=200, y_mm=150)
            await r.keep("place_view_on_sheet", view=ids["view3d"], sheet=number, x_mm=500, y_mm=150)
            ids["sheet"] = number
            layout = await r.read("get_sheet_layout", sheet=number)
            return f"sheet {number}: {json.dumps(layout)[:300]}"

        await r.step("11 sheet with 2 views", sheet)

        async def revision() -> str:
            rv = await r.keep("create_revision", description="RIFT rev " + stamp, date="2026-11-05", issued_by="RIFT")
            rid = first_id(rv["result"])
            s = await r.keep("set_sheet_revisions", sheets=[ids["sheet"]], add=[rid])
            listed = await r.read("list_revisions")
            return f"revision {rid}; sheet {json.dumps(s['result'])[:150]}; {listed.get('total')} revisions"

        await r.step("12 revision", revision)

        async def phase_group_set() -> str:
            phase = types["phases"][0]
            p = await r.keep("set_element_phase", element_ids=[ids["walls"][3]], phase_created=phase)
            g = await r.keep("create_group", element_ids=ids["walls"][2:4], name="RIFT walls " + stamp)
            s = await r.keep("save_selection_set", name="RIFT sel " + stamp, element_ids=ids["walls"])
            sets = await r.read("list_selection_sets")
            return (f"phase {json.dumps(p['result'])[:120]}; group {first_id(g['result'])}; "
                    f"set {json.dumps(s['result'])[:80]}; {sets.get('total')} sets")

        await r.step("13 phase, group, selection set", phase_group_set)

        async def material() -> str:
            name = "RIFT mat " + stamp
            await r.keep("create_material", name=name)
            k = await r.keep("set_material_properties", material=name, color="#D93611", transparency=10)
            props = await r.read("get_material_properties", material=name)
            return f"{json.dumps(k['result'])[:160]}; read {json.dumps(props)[:160]}"

        await r.step("14 material", material)

        async def measure() -> str:
            d = await r.read("measure_distance", from_ref=ids["walls"][0], to_ref=ids["walls"][2])
            return json.dumps(d)[:300]

        await r.step("15 distance between facing walls", measure)

        async def clash() -> str:
            # Crossing walls are joined by Revit (not a clash); a duct through two walls is one.
            if not types.get("duct"):
                raise _Skip("no duct type in this template")
            d = await r.keep("create_mep_segment", kind="duct", from_mm=[-1000, 2500, Z0 + 1500],
                             to_mm=[W + 1000, 2500, Z0 + 1500], level=l0, width_mm=300, height_mm=200)
            duct = first_id(d["result"])
            c = await r.read("find_clashes", category_a="Ducts", category_b="Walls", element_ids_a=[duct],
                             element_ids_b=[ids["walls"][1], ids["walls"][3]], budget_s=60)
            hits = sorted(x.get("b_id") or x.get("b", {}).get("id") for x in c.get("clashes") or [])
            assert c.get("total") == 2, c
            return f"duct {duct} clashes with walls {hits}; {json.dumps(c.get('clashes'))[:250]}"

        await r.step("16 clash between crossing walls", clash)

        async def transform_join() -> str:
            t = await r.keep("transform_elements", element_ids=[ids["walls"][0]], operation="pin")
            j = await r.keep("join_elements", element_ids=[ids["walls"][0], ids["floor"]])
            return f"pin {json.dumps(t['result'])[:120]}; join {json.dumps(j['result'])[:120]}"

        await r.step("17 pin and join", transform_join)

        async def exports() -> str:
            folder = os.environ.get("RIFT_EXPORT")
            if not folder:
                raise _Skip("RIFT_EXPORT not set")
            a = await r.op("export_views", format="dwf", views=[ids["plan"]], folder=folder, name="rift-" + stamp)
            b = await r.op("export_views", format="fbx", views=[ids["view3d"]], folder=folder, name="rift-" + stamp)
            return f"dwf {a.get('files')} {a.get('bytes')} B; fbx {b.get('files')} {b.get('bytes')} B"

        await r.step("18 exports dwf and fbx", exports)

        async def link() -> str:
            path = os.environ.get("RIFT_LINK")
            if not path:
                raise _Skip("RIFT_LINK not set")
            try:
                made = await r.op("link_model", path=path, placement="origin")
                link_type, how = made["link_type"], f"linked {made.get('name')} ({made.get('load_result')})"
            except RiftError as exc:
                if "already contains a linked model" not in exc.message:
                    raise
                # Linked by an earlier pass and left unloaded: reload it instead.
                links = await r.read("list_links", kind="revit")
                link_type = links["links"][0]["id"]
                back = await r.op("reload_link", link=link_type)
                how = f"already linked; reload {back.get('state_before')} -> {back.get('state_after')}"
            links = await r.read("list_links", kind="revit")
            row = next(x for x in links["links"] if x["id"] == link_type)
            instance = (row.get("instances") or [{}])[0].get("id")
            inside = await r.read("find_elements", category="Levels", link=instance, limit=5)
            gone = await r.op("unload_link", link=link_type)
            return (f"{how}; {links.get('total')} link(s); {inside.get('total')} levels inside; "
                    f"unload {gone.get('state_before')} -> {gone.get('state_after')}")

        await r.step("19 link, read inside, unload", link)

        async def structure() -> str:
            if not types.get("column") or not types.get("beam"):
                raise _Skip("no structural column or framing type in this template")
            c = await r.keep("create_column", type=types["column"], at_mm=[0, 0], level=l0, top_level=l1)
            b = await r.keep("create_beam", type=types["beam"], from_mm=[0, 0, Z1], to_mm=[W, 0, Z1], level=l1)
            return f"column {json.dumps(c['result'])[:150]}; beam {json.dumps(b['result'])[:150]}"

        await r.step("20 column and beam", structure)

        async def mep() -> str:
            if not types.get("duct") or not types.get("pipe"):
                raise _Skip("no duct or pipe type in this template")
            d = await r.keep("create_mep_segment", kind="duct", from_mm=[0, 6000, Z0 + 2500], to_mm=[W, 6000, Z0 + 2500],
                             level=l0, width_mm=300, height_mm=200)
            p = await r.keep("create_mep_segment", kind="pipe", from_mm=[0, 6500, Z0 + 2500], to_mm=[W, 6500, Z0 + 2500],
                             level=l0, diameter_mm=50)
            return f"duct {json.dumps(d['result'])[:150]}; pipe {json.dumps(p['result'])[:150]}"

        await r.step("21 duct and pipe", mep)

        async def pages() -> str:
            p1 = await r.read("find_elements", category="Walls", limit=2, offset=0)
            assert p1.get("returned") == 2 and p1.get("next_offset") == 2, p1
            p2 = await r.read("find_elements", category="Walls", limit=2, offset=2)
            a = {e["id"] for e in p1["elements"]}
            b = {e["id"] for e in p2["elements"]}
            assert not (a & b), (a, b)
            return f"{p1['total']} walls, pages disjoint"

        await r.step("22 pagination", pages)

        async def survey() -> str:
            s = await r.read("survey", element_ids=[ids["walls"][0]], budget_s=20, max_per_group=3)
            return json.dumps({k: s.get(k) for k in ("coverage", "stopped_by", "elapsed_s")}) + " " + json.dumps(
                (s.get("targets") or [{}])[0].get("groups"))[:300]

        await r.step("23 survey with budget", survey)

        async def stats() -> str:
            s = await r.read("get_model_statistics", categories=["Walls", "Rooms", "Doors"])
            after = await rq.run_query(client, rq.RunQueryInput(script=TYPES, title="recette types"))
            w = after["run"]["result"]["warnings"]
            return f"warnings {types['warnings']} -> {w}; stats {json.dumps(s)[:300]}"

        await r.step("24 statistics and warnings", stats)
    finally:
        client.release_lease_sync()
    summary = {s: sum(1 for x in r.steps if x["status"] == s) for s in ("ok", "failed", "skipped")}
    print(json.dumps({"pid": inst.pid, "document": doc["title"], "elapsed_s": round(time.monotonic() - started, 1),
                      "summary": summary, "steps": r.steps}, indent=1, ensure_ascii=True, default=str))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
