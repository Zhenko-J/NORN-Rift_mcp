# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""The remaining gestures of criterion 5 (docs/dev/plans/family-authoring/02-architecture.md, annex),
replayed through the server's own code path in Heimdall on a SANDBOX document, as dry runs
except the document operations of gestures 26 and 27 (a second SANDBOX copy opened in the
background, a type made there, saved under a new name, closed).

    RIFT_PID=<pid> RIFT_OTHER=<absolute path of a second SANDBOX .rte/.rvt> \
    RIFT_NEST=<absolute .rfa> uv run --directory server python ../tools/prototypes/family_gestures.py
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
from rift_mcp.tools import operations as ops
from rift_mcp.tools import run_modify as rm
from rift_mcp.tools import run_query as rq
from rift_mcp.tools import typed

API = "from Autodesk.Revit.DB import *\n"

FACE_BASED = """
F.param(fdoc, "Size", "length", value=300)
F.ref_plane(fdoc, "Left", -150, "x", "left")
F.ref_plane(fdoc, "Right", 150, "x", "right")
F.ref_plane(fdoc, "Front", -150, "y", "front")
F.ref_plane(fdoc, "Back", 150, "y", "back")
F.ref_plane(fdoc, "Top", 50, "z", "top")
F.label_dim(fdoc, "Left", "Right", "Size", offset_mm=300)
F.box(fdoc, "Left", "Right", "Front", "Back", "ref_level", "Top")
"""

LIGHTING = """
F.param(fdoc, "Diameter", "length", value=200)
F.ref_plane(fdoc, "Left", -100, "x", "left")
F.ref_plane(fdoc, "Right", 100, "x", "right")
F.ref_plane(fdoc, "Front", -100, "y", "front")
F.ref_plane(fdoc, "Back", 100, "y", "back")
F.ref_plane(fdoc, "Top", 80, "z", "top")
F.label_dim(fdoc, "Left", "Right", "Diameter", offset_mm=300)
F.box(fdoc, "Left", "Right", "Front", "Back", "ref_level", "Top", material_param=None)
"""

DETAIL_ITEM = """
F.param(fdoc, "Width", "length", value=100)
F.param(fdoc, "Height", "length", value=50)
F.ref_plane(fdoc, "Left", -50, "x", "left")
F.ref_plane(fdoc, "Right", 50, "x", "right")
F.label_dim(fdoc, "Left", "Right", "Width", offset_mm=100)
F.detail_lines(fdoc, [(-50, 0), (50, 0), (50, 50), (-50, 50)], closed=True)
F.filled_region(fdoc, [(-40, 5), (40, 5), (40, 45), (-40, 45)])
"""

PROFILE = """
F.detail_lines(fdoc, [(0, 0), (80, 0), (80, 12), (12, 12), (12, 120), (0, 120)], closed=True)
"""

NEST = """
inst = F.nest(fdoc, inputs["nest_path"], at_mm=(0, 0, 0))
print("nested", inst.Id.Value, inst.Symbol.Family.Name)
"""

LINE_STYLE = (
    API
    + """
import rift_family as F
t = Transaction(doc, "line style")
t.Start()
try:
    lines = doc.Settings.Categories.get_Item(BuiltInCategory.OST_Lines)
    sub = doc.Settings.Categories.NewSubcategory(lines, inputs["name"])
    sub.SetLineWeight(5, GraphicsStyleType.Projection)
    sub.LineColor = Color(200, 60, 20)
    pats = [p for p in FilteredElementCollector(doc).OfClass(LinePatternElement)]
    if pats:
        sub.SetLinePatternId(pats[0].Id, GraphicsStyleType.Projection)
    t.Commit()
except Exception:
    t.RollBack()
    raise
result = {"style": sub.Name, "weight": sub.GetLineWeight(GraphicsStyleType.Projection)}
"""
)

ELEMENTS = (
    API
    + """
from Autodesk.Revit.DB import Structure
level = sorted(FilteredElementCollector(doc).OfClass(Level), key=lambda l: l.Elevation)[0]
wt = [t for t in FilteredElementCollector(doc).OfClass(WallType) if t.Kind == WallKind.Basic][0]
ft = list(FilteredElementCollector(doc).OfClass(FloorType))[0]
doors = [s for s in FilteredElementCollector(doc).OfClass(FamilySymbol) if s.Category is not None and s.Category.Id.Value == int(BuiltInCategory.OST_Doors)]
mm = 304.8
t = Transaction(doc, "elements")
t.Start()
try:
    pts = [XYZ(0, 0, 0), XYZ(6000 / mm, 0, 0), XYZ(6000 / mm, 4000 / mm, 0), XYZ(0, 4000 / mm, 0)]
    walls = []
    for i in range(4):
        walls.append(Wall.Create(doc, Line.CreateBound(pts[i], pts[(i + 1) % 4]), wt.Id, level.Id, 2700 / mm, 0, False, False))
    loop = CurveLoop()
    for i in range(4):
        loop.Append(Line.CreateBound(pts[i], pts[(i + 1) % 4]))
    from System.Collections.Generic import List
    loops = List[CurveLoop]()
    loops.Add(loop)
    floor = Floor.Create(doc, loops, ft.Id, level.Id)
    door = None
    if doors:
        s = doors[0]
        if not s.IsActive:
            s.Activate()
        door = doc.Create.NewFamilyInstance(XYZ(3000 / mm, 0, 0), s, walls[0], level, Structure.StructuralType.NonStructural)
    t.Commit()
except Exception:
    t.RollBack()
    raise
result = {"walls": [w.Id.Value for w in walls], "floor": floor.Id.Value, "door": door.Id.Value if door else None}
"""
)

ANNOTATE = (
    API
    + """
import rift_family as F
mm = 304.8
level = sorted(FilteredElementCollector(doc).OfClass(Level), key=lambda l: l.Elevation)[0]
plans = [v for v in FilteredElementCollector(doc).OfClass(ViewPlan) if not v.IsTemplate and v.GenLevel is not None and v.GenLevel.Id == level.Id]
view = plans[0]
wt = [t for t in FilteredElementCollector(doc).OfClass(WallType) if t.Kind == WallKind.Basic][0]
tags = [f for f in FilteredElementCollector(doc).OfClass(Family) if f.FamilyCategory is not None and f.FamilyCategory.Id.Value == int(BuiltInCategory.OST_DoorTags)]
doors = [s for s in FilteredElementCollector(doc).OfClass(FamilySymbol) if s.Category is not None and s.Category.Id.Value == int(BuiltInCategory.OST_Doors)]
from Autodesk.Revit.DB import Structure
t = Transaction(doc, "annotate")
t.Start()
try:
    wall = Wall.Create(doc, Line.CreateBound(XYZ(0, 0, 0), XYZ(5000 / mm, 0, 0)), wt.Id, level.Id, 2700 / mm, 0, False, False)
    doc.Regenerate()
    opt = Options()
    opt.ComputeReferences = True
    opt.View = view
    refs = ReferenceArray()
    for g in wall.get_Geometry(opt):
        if isinstance(g, Solid):
            for f in g.Faces:
                if isinstance(f, PlanarFace) and abs(abs(f.FaceNormal.X) - 1) < 1e-6:
                    refs.Append(f.Reference)
    dim = doc.Create.NewDimension(view, Line.CreateBound(XYZ(0, -1000 / mm, 0), XYZ(5000 / mm, -1000 / mm, 0)), refs)
    tag = None
    if tags and doors:
        s = doors[0]
        if not s.IsActive:
            s.Activate()
        door = doc.Create.NewFamilyInstance(XYZ(2500 / mm, 0, 0), s, wall, level, Structure.StructuralType.NonStructural)
        doc.Regenerate()
        tag = F.tag(doc, door, tags[0], view, (2500, 800))
    t.Commit()
except Exception:
    t.RollBack()
    raise
result = {"dimension": dim.Id.Value, "value_mm": round(dim.Value * mm, 1) if dim.Value else None, "tag": tag.Id.Value if tag else "no door tag loaded", "tag_text": tag.TagText if tag else None}
"""
)

VIEWS = (
    API
    + """
level = sorted(FilteredElementCollector(doc).OfClass(Level), key=lambda l: l.Elevation)[0]
mm = 304.8
plan_type = [t for t in FilteredElementCollector(doc).OfClass(ViewFamilyType) if t.ViewFamily == ViewFamily.FloorPlan][0]
sec_type = [t for t in FilteredElementCollector(doc).OfClass(ViewFamilyType) if t.ViewFamily == ViewFamily.Section][0]
elev_type = [t for t in FilteredElementCollector(doc).OfClass(ViewFamilyType) if t.ViewFamily == ViewFamily.Elevation][0]
plans = [v for v in FilteredElementCollector(doc).OfClass(ViewPlan) if not v.IsTemplate and v.ViewType == ViewType.FloorPlan]
t = Transaction(doc, "views")
t.Start()
try:
    plan = ViewPlan.Create(doc, plan_type.Id, level.Id)
    plan.Name = inputs["stamp"] + " plan"
    box = BoundingBoxXYZ()
    tr = Transform.Identity
    tr.Origin = XYZ(0, 0, 0)
    tr.BasisX = XYZ(1, 0, 0)
    tr.BasisY = XYZ(0, 0, 1)
    tr.BasisZ = XYZ(0, -1, 0)
    box.Transform = tr
    box.Min = XYZ(-5000 / mm, -1000 / mm, -2000 / mm)
    box.Max = XYZ(5000 / mm, 4000 / mm, 2000 / mm)
    section = ViewSection.CreateSection(doc, sec_type.Id, box)
    section.Name = inputs["stamp"] + " section"
    marker = ElevationMarker.CreateElevationMarker(doc, elev_type.Id, XYZ(0, -3000 / mm, 0), 100)
    elevation = marker.CreateElevation(doc, plans[0].Id, 0)
    elevation.Name = inputs["stamp"] + " elevation"
    t.Commit()
except Exception:
    t.RollBack()
    raise
result = {"plan": plan.Name, "section": section.Name, "elevation": elevation.Name}
"""
)

LEGEND = (
    API
    + """
legends = [v for v in FilteredElementCollector(doc).OfClass(View) if v.ViewType == ViewType.Legend and not v.IsTemplate]
if not legends:
    result = {"refused": "Revit's API creates no empty legend view: the project holds none to duplicate; create one in Revit once, then duplicate it"}
else:
    t = Transaction(doc, "legend")
    t.Start()
    try:
        vid = legends[0].Duplicate(ViewDuplicateOption.Duplicate)
        v = doc.GetElement(vid)
        v.Name = inputs["stamp"] + " legend"
        t.Commit()
    except Exception:
        t.RollBack()
        raise
    result = {"legend": v.Name, "from": legends[0].Name}
"""
)

TYPE_NAMES = (
    API
    + """
from Autodesk.Revit.DB.Architecture import RailingType
def first(cls, pred=lambda t: True):
    for t in FilteredElementCollector(doc).OfClass(cls):
        if pred(t):
            return t.Name
    return None
result = {
    "text": first(TextNoteType),
    "dimension": [t.Id.Value for t in FilteredElementCollector(doc).OfClass(DimensionType) if t.StyleType == DimensionStyleType.Linear][:1],
    "curtain": first(WallType, lambda t: t.Kind == WallKind.Curtain),
    "railing": first(RailingType),
    "table": [f.Name for f in FilteredElementCollector(doc).OfClass(Family) if f.Name.startswith("RIFT table")][:1],
}
"""
)


async def query(client: RevitClient, script: str, inputs: dict[str, Any] | None = None) -> Any:
    try:
        out = await rq.run_query(
            client, rq.RunQueryInput(script=script, title="gestures", inputs=inputs or {})
        )
    except RiftError as exc:
        return {"error": exc.to_dict()}
    if not out.get("ok", True):
        return {"error": out.get("error")}
    return out["run"]["result"]


async def modify(
    client: RevitClient, script: str, title: str, doc: str, inputs: dict[str, Any] | None = None
) -> dict[str, Any]:
    try:
        out = await rm.run_modify(
            client,
            rm.RunModifyInput(
                script=script, expected_document=doc, title=title, inputs=inputs or {}, dry_run=True
            ),
        )
    except RiftError as exc:
        return {"error": exc.to_dict()}
    run = out.get("run") or {}
    return {
        "ok": out.get("ok"),
        "outcome": out.get("outcome"),
        "error": out.get("error"),
        "result": run.get("result"),
        "stdout": run.get("stdout"),
        "changes": {k: (out.get("changes") or {}).get(k) for k in ("added", "modified")},
    }


async def tool(client: RevitClient, tool_name: str, doc: str, **kwargs: Any) -> dict[str, Any]:
    try:
        out = await typed.call_typed(
            client, tool_name, True, {**kwargs, "expected_document": doc, "dry_run": True}
        )
    except RiftError as exc:
        return {"error": exc.to_dict()}
    run = out.get("run") or {}
    r = out.get("result") or {}
    return {
        "outcome": out.get("outcome"),
        "family": r.get("family"),
        "types": r.get("types"),
        "flex": r.get("flex"),
        "placed": r.get("placed"),
        "file": r.get("file"),
        "documents": run.get("documents"),
        "stdout": run.get("stdout"),
        "result": r if tool_name not in ("create_family", "edit_family") else None,
        "error": (run.get("error") or {}).get("message"),
        "changes": {k: (out.get("changes") or {}).get(k) for k in ("added", "modified")},
    }


async def op(client: RevitClient, name: str, **kwargs: Any) -> dict[str, Any]:
    try:
        return await ops.call_op(client, name, kwargs)
    except RiftError as exc:
        if exc.code == "CONFIRM_IN_CHAT":
            # Heimdall asks before closing (ADR-037 §3): the operator answers yes, as the user would in the chat.
            client.modes.confirm((exc.details or {})["token"])
            try:
                done = await ops.call_op(client, name, kwargs)
            except RiftError as again:
                return {"error": again.to_dict()}
            done["agreed"] = exc.message
            return done
        return {"error": exc.to_dict()}


def ok(x: dict[str, Any]) -> bool:
    return not x.get("error") and x.get("outcome") in ("rolled_back", "committed", None)


async def main() -> int:
    pid = int(os.environ["RIFT_PID"]) if os.environ.get("RIFT_PID") else None
    inst = resolve_target(live_instances(), pid=pid)
    client = RevitClient(inst, read_secret(inst), client_name="rift-family-gestures")
    client.modes = ModeState(mode=HEIMDALL, chosen_by="gestures")
    out: dict[str, Any] = {"pid": inst.pid}
    g: dict[str, bool] = {}
    stamp = time.strftime("%H%M%S")
    try:
        ctx = (await client.call("context", {}, timeout_s=60))["result"]
        doc = ctx["document"]
        if doc.get("class") != "sandbox":
            print(json.dumps({"error": "the active document is not a SANDBOX copy"}))
            return 2
        title = doc["title"]
        names = await query(client, TYPE_NAMES)
        out["names"] = names

        r = await tool(
            client,
            "create_family",
            title,
            template="Metric Generic Model face based",
            name="RIFT face " + stamp,
            body=FACE_BASED,
            place=False,
        )
        out["g2_face_based"] = r
        g["g2"] = ok(r) and bool(r.get("flex"))
        r = await tool(
            client,
            "create_family",
            title,
            template="Metric Lighting Fixture",
            name="RIFT light " + stamp,
            body=LIGHTING,
            place=True,
        )
        out["g3_lighting"] = r
        g["g3"] = ok(r) and bool(r.get("placed"))
        r = await tool(
            client,
            "create_family",
            title,
            template="Metric Detail Item",
            name="RIFT detail " + stamp,
            body=DETAIL_ITEM,
            place=True,
        )
        out["g7_detail_item"] = r
        g["g7"] = ok(r) and bool(r.get("placed"))
        r = await tool(
            client,
            "create_family",
            title,
            template="Metric Profile",
            name="RIFT profile " + stamp,
            body=PROFILE,
        )
        out["g8_profile"] = r
        g["g8"] = ok(r)

        nest_path = os.environ.get("RIFT_NEST")
        if nest_path and os.path.exists(nest_path):
            r = await tool(
                client,
                "create_family",
                title,
                template="Metric Furniture",
                name="RIFT nest " + stamp,
                body=NEST,
                nest_path=nest_path,
                place=True,
            )
            out["g11_nest"] = r
            g["g11"] = ok(r) and "nested" in (r.get("stdout") or "")
        table = (names.get("table") or [None])[0]
        folder = os.path.join(tempfile.gettempdir(), "rift-gestures-" + stamp)
        os.makedirs(folder, exist_ok=True)
        if table:
            r = await tool(client, "edit_family", title, family=table, save_to=folder, reload=False)
            out["g12_save_loaded_family"] = r
            g["g12"] = (
                ok(r)
                and (r.get("file") or {}).get("written") is False
                and (r.get("file") or {}).get("path", "").endswith(table + ".rfa")
            )

        for key, kind, params in (
            ("g16", "text", [{"parameter": "Text Size", "value": 3.5}]),
            ("g17", "dimension", []),
            ("g19", "curtain", []),
            ("g20", "railing", []),
        ):
            src = names.get(kind)
            if isinstance(src, list):
                src = (
                    src[0] if src else None
                )  # several dimension types share a name: by id (RIFT asks for it)
            if not src:
                out[key] = {"skipped": "no %s type in the document" % kind}
                continue
            r = await tool(
                client,
                "duplicate_family_type",
                title,
                type=src,
                new_name="RIFT %s %s" % (kind, stamp),
            )
            out[key + "_" + kind] = r
            g[key] = ok(r) and bool((r.get("result") or {}).get("id"))
        r = await modify(client, LINE_STYLE, "line style", title, {"name": "RIFT style " + stamp})
        out["g18_line_style"] = r
        g["g18"] = ok(r) and bool((r.get("result") or {}).get("style"))
        r = await modify(client, ELEMENTS, "walls floor door", title)
        out["g21_elements"] = r
        g["g21"] = ok(r) and len((r.get("result") or {}).get("walls") or []) == 4
        r = await modify(client, ANNOTATE, "dimension and tag", title)
        out["g22_annotate"] = r
        g["g22"] = (
            ok(r)
            and (r.get("result") or {}).get("value_mm") == 5000
            and isinstance((r.get("result") or {}).get("tag"), int)
        )
        r = await modify(client, VIEWS, "views", title, {"stamp": stamp})
        out["g23_views"] = r
        g["g23"] = ok(r) and bool((r.get("result") or {}).get("section"))
        r = await modify(client, LEGEND, "legend", title, {"stamp": stamp})
        out["g25_legend"] = r
        g["g25"] = ok(r) and bool(r.get("result"))

        other = os.environ.get("RIFT_OTHER")
        if other and os.path.exists(other):
            opened = await op(client, "open_document", path=other, background=True)
            out["g26_open_background"] = opened
            other_title = (
                ((opened.get("result") or {}).get("title")) if not opened.get("error") else None
            )
            if other_title:
                src = names.get("text")
                r = await tool(
                    client,
                    "duplicate_family_type",
                    other_title,
                    type=src,
                    new_name="RIFT other " + stamp,
                )
                out["g26_type_in_other"] = r
                g["g26"] = ok(r) and bool((r.get("result") or {}).get("id"))
                target = os.path.join(folder, "RIFT_SANDBOX_saved_" + stamp + ".rte")
                saved = await op(client, "save_document", document=other_title, save_as=target)
                out["g27_save_as"] = saved
                g["g27"] = not saved.get("error") and os.path.exists(target)
                closed = await op(
                    client, "close_document", document=os.path.splitext(os.path.basename(target))[0]
                )
                out["g27_close"] = closed
                g["g27_close"] = not closed.get("error")
    finally:
        client.release_lease_sync()
    out["gestures"] = g
    print(json.dumps(out, indent=1, ensure_ascii=True, default=str))
    return 0 if g and all(g.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
