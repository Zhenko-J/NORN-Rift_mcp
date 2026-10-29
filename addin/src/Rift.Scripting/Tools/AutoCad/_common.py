# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
# RIFT typed tools for AutoCAD (M6, ADR-038): prelude prepended to every AutoCAD tool script. The run's guard holds a
# top-level transaction on the active drawing (`db`); objects are read through it. Objects are referred to by handle
# (hexadecimal). Counts by layer cover model space and the paper spaces of the layouts, not the contents of block
# definitions. A tool reads its arguments from `inputs`, assigns its answer to `result`, and raises ValueError with a
# clear message when an argument does not resolve.
import fnmatch
from Autodesk.AutoCAD.DatabaseServices import *

READ = OpenMode.ForRead
WRITE = OpenMode.ForWrite


def tx():
    t = db.TransactionManager.TopTransaction
    if t is None:
        raise ValueError("no transaction is open on the drawing (RIFT runs every tool under one)")
    return t


def get(oid, mode=READ):
    return tx().GetObject(oid, mode, False)


def hexh(obj_or_id):
    return obj_or_id.Handle.ToString()


def by_handle(text):
    try:
        oid = h(str(text))
    except Exception:
        raise ValueError("not a handle: %r" % (text,))
    if oid.IsNull or oid.IsErased:
        raise ValueError("no object with handle %s in this drawing" % (text,))
    return oid


def dxf(obj):
    try:
        return obj.GetRXClass().DxfName or obj.GetType().Name
    except Exception:
        return obj.GetType().Name


def like(name, pattern):
    return not pattern or fnmatch.fnmatchcase((name or "").upper(), str(pattern).upper())


def layer_table():
    return get(db.LayerTableId)


def block_table():
    return get(db.BlockTableId)


def layout_name(btr):
    try:
        return get(btr.LayoutId).LayoutName
    except Exception:
        return btr.Name


def spaces(which="all"):
    """(space, layout name, block table record) for model space and every paper space."""
    out = []
    for oid in block_table():
        btr = get(oid)
        if not btr.IsLayout:
            continue
        is_model = btr.Name.upper() == BlockTableRecord.ModelSpace.upper()
        space = "model" if is_model else "paper"
        if which != "all" and which != space:
            continue
        out.append((space, "Model" if is_model else layout_name(btr), btr))
    return out


def entities(which="all"):
    """(space, layout, entity) for every entity of the spaces."""
    for space, layout, btr in spaces(which):
        for oid in btr:
            yield space, layout, get(oid)


def block_name(br):
    """The name of the block a reference shows (the dynamic block's own name, not *U…)."""
    try:
        rid = br.DynamicBlockTableRecord if br.IsDynamicBlock else br.BlockTableRecord
        return get(rid).Name
    except Exception:
        return br.Name


def attributes(br):
    values = {}
    try:
        for aid in br.AttributeCollection:
            a = get(aid)
            values[a.Tag] = a.TextString
    except Exception:
        pass
    return values


def extents(ent):
    try:
        e = ent.GeometricExtents
        return {"min": [round(e.MinPoint.X, 3), round(e.MinPoint.Y, 3)], "max": [round(e.MaxPoint.X, 3), round(e.MaxPoint.Y, 3)]}
    except Exception:
        return None


def color_of(c):
    try:
        if c.IsByLayer:
            return "ByLayer"
        if c.IsByBlock:
            return "ByBlock"
        if c.IsByAci:
            return int(c.ColorIndex)
        return [int(c.Red), int(c.Green), int(c.Blue)]
    except Exception:
        return None


def summary(space, layout, ent):
    return {"handle": hexh(ent), "class": dxf(ent), "layer": ent.Layer, "space": space, "layout": layout}


# ---- tool body ---------------------------------------------------------------------------------------------------
