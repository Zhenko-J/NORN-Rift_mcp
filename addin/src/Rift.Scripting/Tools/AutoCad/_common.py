# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
# RIFT typed tools for AutoCAD (M6, ADR-038): prelude prepended to every AutoCAD tool script. The run's guard holds a
# top-level transaction on the active drawing (`db`); objects are read through it. Objects are referred to by handle
# (hexadecimal). Counts by layer cover model space and the paper spaces of the layouts, not the contents of block
# definitions. A tool reads its arguments from `inputs`, assigns its answer to `result`, and raises ValueError with a
# clear message when an argument does not resolve.
# M8 (ADR-044): a write tool writes through the same transaction, the write guard's; it never opens, commits or aborts
# one. The guard commits it when the change is kept (one undo entry) and aborts it for a dry run. Lengths and points are
# in drawing units, angles in degrees.
import fnmatch
import math
import System
from Autodesk.AutoCAD.DatabaseServices import *
from Autodesk.AutoCAD.Geometry import Point3d, Point2d, Vector3d, Matrix3d, Line3d, Scale3d
from Autodesk.AutoCAD.Colors import Color, ColorMethod

READ = OpenMode.ForRead
WRITE = OpenMode.ForWrite


def tx():
    # ADR-044: the guard's own wrapper (rift_tx). TopTransaction would return a new wrapper on every call, and a wrapper
    # of an ended transaction must never reach AutoCAD's finalizer (ADR-039 evidence).
    try:
        t = rift_tx
    except NameError:
        t = None
    if t is None:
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


# ---- M8 (ADR-044): arguments, pages and writes ------------------------------------------------------------------


def bad_argument(message, argument=None):
    """A refusal that says its kind, as in the Revit prelude: a ValueError carrying `rift_refusal`, which the add-in
    copies into the details of SCRIPT_ERROR (kind bad_argument, with the argument when it is known)."""
    e = ValueError(message)
    e.rift_refusal = {"kind": "bad_argument"}
    if argument is not None:
        e.rift_refusal["argument"] = argument
    return e


def arg(key, default=None, required=False):
    v = inputs.get(key, default) if inputs is not None else default
    if required and (v is None or v == "" or v == []):
        raise bad_argument("argument '%s' is required" % key, key)
    return v


def page(items, key=None, order="handle", name="items"):
    """One page of a list, with the pagination fields of every RIFT list (ADR-042 §2)."""
    limit = max(1, min(int(arg("limit", 500) or 500), 5000))
    offset = int(arg("offset", 0) or 0)
    if offset < 0:
        raise bad_argument("offset must be 0 or more", "offset")
    items = list(items)
    if key is not None:
        items = sorted(items, key=key)
    rows = items[offset:offset + limit]
    more = offset + len(rows) < len(items)
    return {name: rows, "total": len(items), "offset": offset, "limit": limit, "returned": len(rows),
            "truncated": more, "next_offset": offset + len(rows) if more else None, "order": order}


def clean_text(value, limit=2000):
    """Text written into the drawing: control and format characters removed, length capped (ADR-042 §10)."""
    if value is None:
        return None
    out = []
    for ch in str(value):
        if ch in "\n\t":
            out.append(ch)
            continue
        kind = str(System.Char.GetUnicodeCategory(ch))
        if kind in ("Control", "Format", "PrivateUse", "Surrogate", "OtherNotAssigned"):
            continue
        out.append(ch)
    return "".join(out)[:limit]


def num(value, name, positive=False):
    try:
        v = float(value)
    except Exception:
        raise ValueError("%s must be a number" % name)
    if math.isnan(v) or math.isinf(v) or (positive and v <= 0):
        raise ValueError("%s must be a %snumber" % (name, "positive " if positive else ""))
    return v


def pt(value, name="point"):
    """[x, y] or [x, y, z] in drawing units -> Point3d."""
    try:
        coords = [float(c) for c in list(value)]
    except Exception:
        raise ValueError("%s must be [x, y] or [x, y, z] in drawing units" % name)
    if len(coords) == 2:
        coords.append(0.0)
    if len(coords) != 3 or any(math.isnan(c) or math.isinf(c) for c in coords):
        raise ValueError("%s must be [x, y] or [x, y, z] in drawing units" % name)
    return Point3d(coords[0], coords[1], coords[2])


def pts(values, name="points", minimum=2):
    try:
        values = list(values)
    except Exception:
        raise ValueError("%s must be a list of points" % name)
    if len(values) < minimum:
        raise ValueError("%s needs at least %d points" % (name, minimum))
    return [pt(v, "%s[%d]" % (name, i)) for i, v in enumerate(values)]


def xyz(p):
    return [round(p.X, 6), round(p.Y, 6), round(p.Z, 6)]


def radians(deg, name="angle"):
    return math.radians(num(deg, name))


def handles_arg(key="handles", maximum=5000):
    """The handles of an argument, each resolved to an ObjectId of this drawing (ValueError otherwise)."""
    values = arg(key, required=True)
    if isinstance(values, str):
        values = [values]
    values = list(values)
    if len(values) > maximum:
        raise ValueError("at most %d handles at a time" % maximum)
    out = []
    seen = set()
    for v in values:
        key_ = str(v).strip().upper()
        if key_ in seen:
            continue
        seen.add(key_)
        out.append(by_handle(key_))
    return out


def entity(oid, mode=READ):
    obj = get(oid, mode)
    if not isinstance(obj, Entity):
        raise ValueError("handle %s is not a drawing object (%s)" % (hexh(obj), dxf(obj)))
    return obj


def writable(oid):
    """An entity opened for write; ValueError when its layer is locked (AutoCAD would refuse)."""
    ent = entity(oid)
    rec = get(ent.LayerId)
    if rec.IsLocked:
        raise ValueError("handle %s is on the locked layer %s: unlock it first (acad_edit_layers)" % (hexh(ent), rec.Name))
    if not ent.IsWriteEnabled:
        ent.UpgradeOpen()
    return ent


def layer_rec(name, mode=READ):
    table = layer_table()
    if not name or not table.Has(str(name)):
        raise ValueError("no layer named %r (acad_list_layers gives them)" % (name,))
    return get(table[str(name)], mode)


def linetype_id(name):
    table = get(db.LinetypeTableId)
    if not name or not table.Has(str(name)):
        raise ValueError("no linetype named %r is loaded in the drawing (acad_list_styles kind linetypes)" % (name,))
    return table[str(name)]


def text_style_id(name):
    if not name:
        return db.Textstyle
    table = get(db.TextStyleTableId)
    if not table.Has(str(name)):
        raise ValueError("no text style named %r (acad_list_styles kind text_styles)" % (name,))
    return table[str(name)]


def dim_style_id(name):
    if not name:
        return db.Dimstyle
    table = get(db.DimStyleTableId)
    if not table.Has(str(name)):
        raise ValueError("no dimension style named %r (acad_list_styles kind dim_styles)" % (name,))
    return table[str(name)]


def color_from(value, name="color"):
    """An ACI index 0-256, "ByLayer", "ByBlock" or [r, g, b] -> Color."""
    if isinstance(value, str):
        v = value.strip().lower()
        if v == "bylayer":
            return Color.FromColorIndex(ColorMethod.ByLayer, System.Int16(256))
        if v == "byblock":
            return Color.FromColorIndex(ColorMethod.ByBlock, System.Int16(0))
        if v.isdigit():
            value = int(v)
        else:
            raise ValueError("%s must be an index 1-255, ByLayer, ByBlock or [r, g, b]" % name)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        i = int(value)
        if i == 256:
            return Color.FromColorIndex(ColorMethod.ByLayer, System.Int16(256))
        if i == 0:
            return Color.FromColorIndex(ColorMethod.ByBlock, System.Int16(0))
        if 1 <= i <= 255:
            return Color.FromColorIndex(ColorMethod.ByAci, System.Int16(i))
        raise ValueError("%s index must be 1-255 (0 ByBlock, 256 ByLayer)" % name)
    try:
        r, g, b = [int(c) for c in list(value)]
    except Exception:
        raise ValueError("%s must be an index 1-255, ByLayer, ByBlock or [r, g, b]" % name)
    if not all(0 <= c <= 255 for c in (r, g, b)):
        raise ValueError("%s: each of r, g, b is 0-255" % name)
    return Color.FromRgb(System.Byte(r), System.Byte(g), System.Byte(b))


LINEWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)


def lineweight_from(value, name="lineweight"):
    """"ByLayer", "ByBlock", "Default" or hundredths of a millimetre (25 = 0.25 mm) -> LineWeight."""
    if isinstance(value, str):
        v = value.strip().lower()
        if v == "bylayer":
            return LineWeight.ByLayer
        if v == "byblock":
            return LineWeight.ByBlock
        if v == "default":
            return LineWeight.ByLineWeightDefault
        try:
            value = int(v)
        except Exception:
            raise ValueError("%s must be ByLayer, ByBlock, Default or one of %s (hundredths of mm)" % (name, list(LINEWEIGHTS)))
    try:
        n = int(value)
    except Exception:
        raise ValueError("%s must be ByLayer, ByBlock, Default or one of %s (hundredths of mm)" % (name, list(LINEWEIGHTS)))
    if n not in LINEWEIGHTS:
        raise ValueError("%s must be one of %s (hundredths of mm)" % (name, list(LINEWEIGHTS)))
    return getattr(LineWeight, "LineWeight%03d" % n)


def space_record(space="model", layout=None, mode=WRITE):
    """The block table record to draw in: model space, or the paper space of a layout (by name)."""
    space = (space or "model").lower()
    if space == "model":
        return get(SymbolUtilityServices.GetBlockModelSpaceId(db), mode)
    if space != "paper":
        raise ValueError("space must be model or paper")
    if not layout:
        raise ValueError("space paper needs layout: the name of a layout (acad_list_layouts)")
    layouts = get(db.LayoutDictionaryId)
    if not layouts.Contains(str(layout)):
        raise ValueError("no layout named %r (acad_list_layouts gives them)" % (layout,))
    lay = get(layouts.GetAt(str(layout)))
    if lay.ModelType:
        raise ValueError("%r is model space: pass space model" % (layout,))
    return get(lay.BlockTableRecordId, mode)


def append(btr, ent, layer=None):
    """Adds a new entity to a space through the guard's transaction; returns its handle."""
    if layer:
        rec = layer_rec(layer)
        if rec.IsLocked:
            raise ValueError("layer %s is locked: unlock it first (acad_edit_layers)" % rec.Name)
        ent.Layer = rec.Name
    btr.AppendEntity(ent)
    tx().AddNewlyCreatedDBObject(ent, True)
    return hexh(ent)


def capped(handles, limit=200):
    """{count, handles, truncated}: what a write created or changed, the list capped."""
    handles = list(handles)
    return {"count": len(handles), "handles": handles[:limit], "truncated": len(handles) > limit}


# ---- tool body ---------------------------------------------------------------------------------------------------
