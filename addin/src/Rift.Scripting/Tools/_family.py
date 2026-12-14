# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
# rift_family (ADR-041): RIFT's family-authoring helpers, installed in the engine as the module `rift_family` and used by
# the family tools and by assistant scripts (`import rift_family as F`). Every function takes the family document first;
# lengths are millimetres; references planes are named like a modeller names them (Left, Right, Front, Back, Bottom, Top).
# The guard, not this module, enforces what a run may save or close: save_as() refuses before Revit would, with a sentence.
import math

try:
    from Autodesk.Revit.DB import *
    from Autodesk.Revit.DB import Structure as _Structure
except ImportError:  # the engine of the tests has no Revit API: only the pure helpers work there
    pass

MM = 304.8
#: Set by the engine for each modify run (FamilyRunContext): DryRun, Writes, FileExists(path), Templates(root).
_ctx = None

#: ELEM_REFERENCE_NAME values: what a reference plane means to Revit (strong references, the family origin).
REFERENCE = {
    "left": 0, "center_x": 1, "right": 2, "front": 3, "center_y": 4, "back": 5, "bottom": 6, "center_z": 7, "top": 8,
    "none": 12, "strong": 13, "weak": 14,   # read back in Revit 2026.3 (Is Reference): 12 Not a Reference, 13 Strong, 14 Weak (T-14)
}
_NAME_TO_REFERENCE = {
    "left": "left", "right": "right", "front": "front", "back": "back", "bottom": "bottom", "top": "top",
    "center (left/right)": "center_x", "center (front/back)": "center_y", "center (elevation)": "center_z",
}
_AXIS = {"x": "x", "y": "y", "z": "z", "lr": "x", "fb": "y", "ud": "z"}


# ---- pure helpers ---------------------------------------------------------------------------------------------------

def ft(mm):
    """Millimetres to Revit's internal feet."""
    return float(mm) / MM


def mm(feet):
    return float(feet) * MM


def _xyz(p):
    if isinstance(p, XYZ):
        return p
    p = list(p) + [0, 0, 0]
    return XYZ(ft(p[0]), ft(p[1]), ft(p[2]))


def _check_path(path, extension):
    path = str(path).strip().strip('"')
    if not path.lower().endswith(extension):
        raise ValueError("path must end with %s: %s" % (extension, path))
    if not (len(path) > 3 and path[1:3] == ":\\") and not path.startswith("\\\\"):
        raise ValueError("path must be absolute: %s" % path)
    return path


def may_write(path):
    """Whether this run may save a document it owns to `path` (args.writes / save_to), and whether it is a dry run."""
    if _ctx is None:
        return False, True
    return bool(_ctx.Writes.Allows(path)), bool(_ctx.DryRun)


def file_exists(path):
    return bool(_ctx.FileExists(path)) if _ctx is not None else False


def _files():
    """The run's staging (ADR-050): Stage(target, overwrite), Scratch(file_name), Record(path); None outside a modify run."""
    return getattr(_ctx, "Files", None) if _ctx is not None else None


def _title(fdoc):
    """The family name a document loads under: its title without .rfa (Windows may or may not show the extension)."""
    t = fdoc.Title
    return t[:-4] if t.lower().endswith(".rfa") else t


# ---- templates and documents ----------------------------------------------------------------------------------------

def templates(app, language=None, category=None):
    """The family templates (.rft) installed with Revit: [{name, path, folder}]."""
    root = app.FamilyTemplatePath
    if not root or _ctx is None:
        return []
    out = []
    for path in _ctx.Templates(root):
        parts = path.replace("/", "\\").split("\\")
        name = parts[-1][:-4]
        folder = "\\".join(parts[len(root.rstrip("\\").split("\\")):-1])
        if language and language.lower() not in folder.lower():
            continue
        if category and category.lower() not in name.lower():
            continue
        out.append({"name": name, "path": path, "folder": folder})
    return sorted(out, key=lambda t: (t["folder"], t["name"]))


def template_path(app, ref):
    """The path of a template given by name (without .rft) or by absolute path."""
    ref = str(ref).strip().strip('"')
    if len(ref) > 3 and (ref[1:3] == ":\\" or ref.startswith("\\\\")):
        _check_path(ref, ".rft")
        if not file_exists(ref):
            raise ValueError("no family template at %s" % ref)
        return ref
    stem = ref[:-4] if ref.lower().endswith(".rft") else ref
    hits = [t for t in templates(app) if t["name"].lower() == stem.lower()]
    if len(hits) == 1:
        return hits[0]["path"]
    if not hits:
        names = sorted(set(t["name"] for t in templates(app)))
        raise ValueError("no family template named '%s'; installed: %s" % (ref, ", ".join(names[:80]) or "none"))
    raise ValueError("several templates are named '%s'; pass a path: %s" % (ref, ", ".join(h["path"] for h in hits[:10])))


def new_family(app, template_ref):
    """A new family document from a template. The run owns it: the guard closes it without saving."""
    path = template_path(app, template_ref)
    fdoc = app.NewFamilyDocument(path)
    if fdoc is None:
        raise ValueError("Revit could not create a family from %s" % path)
    return fdoc


def open_family(project, family_or_path):
    """A family of the project opened for editing (EditFamily), or a .rfa opened from disk. Owned by the run."""
    if isinstance(family_or_path, str) and (family_or_path[1:3] == ":\\" or family_or_path.startswith("\\\\")):
        path = _check_path(family_or_path, ".rfa")
        if not file_exists(path):
            raise ValueError("no family file at %s" % path)
        fdoc = project.Application.OpenDocumentFile(path)
        if fdoc is None or not fdoc.IsFamilyDocument:
            raise ValueError("%s is not a family file" % path)
        return fdoc
    family = family_or_path
    if isinstance(family, str):
        hits = [f for f in FilteredElementCollector(project).OfClass(Family) if f.Name == family]
        if len(hits) != 1:
            raise ValueError("%s: %s" % ("no family named" if not hits else "several families named", family))
        family = hits[0]
    if family.IsInPlace:
        raise ValueError("'%s' is an in-place family: Revit's API cannot edit it; build a loadable family instead" % family.Name)
    if not family.IsEditable:
        raise ValueError("'%s' cannot be edited (a system family has types only, not a family document)" % family.Name)
    return project.EditFamily(family)


def _started(status, name):
    if status != TransactionStatus.Started:
        raise ValueError("Revit did not start the transaction '%s' in the family (status %s): nothing was changed" % (name, status))


def _committed(status, name):
    # R12: a RolledBack status is not an exception. Saving or loading the family after it would ship an empty family.
    if status != TransactionStatus.Committed:
        raise ValueError("Revit rolled back the transaction '%s' in the family (status %s): an error Revit reported at "
                         "commit undid its changes (see failure_messages in the answer); the family was not built as "
                         "asked" % (name, status))


class family_tx(object):
    """with family_tx(fdoc, 'what'): one transaction in the family document, rolled back on error. Raises ValueError
    when Revit does not start it or rolls it back at commit (R12)."""

    def __init__(self, fdoc, what):
        self.name = "rift: " + what
        self.t = Transaction(fdoc, self.name)

    def __enter__(self):
        _started(self.t.Start(), self.name)
        return self.t

    def __exit__(self, kind, value, tb):
        if kind is None:
            _committed(self.t.Commit(), self.name)
        elif self.t.HasStarted() and not self.t.HasEnded():
            self.t.RollBack()
        return False


# ---- views, levels and reference planes -----------------------------------------------------------------------------

def _views(fdoc):
    return [v for v in FilteredElementCollector(fdoc).OfClass(View) if not v.IsTemplate and v.ViewType != ViewType.ProjectBrowser
            and v.ViewType != ViewType.SystemBrowser and v.ViewType != ViewType.Undefined and v.ViewType != ViewType.Internal]


def view_plan(fdoc):
    """The plan view of a 3D family (Ref. Level), or the single drawing view of a 2D family (annotation, tag, title block, detail)."""
    for v in _views(fdoc):
        if v.ViewType == ViewType.FloorPlan:
            return v
    for v in _views(fdoc):
        if v.ViewType in (ViewType.CeilingPlan, ViewType.DraftingView, ViewType.Detail, ViewType.EngineeringPlan, ViewType.AreaPlan):
            return v
    # Annotation, tag, title block and detail families draw in one view of type DrawingSheet (Revit 2026).
    rest = [v for v in _views(fdoc) if v.ViewType not in (ViewType.ThreeD, ViewType.Elevation, ViewType.Section, ViewType.Legend, ViewType.Schedule)]
    if rest:
        return rest[0]
    raise ValueError("the family has no plan view (views: %s)" % ", ".join("%s:%s" % (v.Name, v.ViewType) for v in _views(fdoc)))


def view_elevation(fdoc, side="front"):
    """The elevation looking along Y (front/back) or X (left/right)."""
    want = "y" if side in ("front", "back") else "x"
    best = None
    for v in _views(fdoc):
        if v.ViewType != ViewType.Elevation:
            continue
        d = v.ViewDirection
        if want == "y" and abs(d.Y) > 0.9:
            if best is None or (side == "front" and d.Y < 0) or (side == "back" and d.Y > 0):
                best = v
        if want == "x" and abs(d.X) > 0.9:
            if best is None or (side == "left" and d.X < 0) or (side == "right" and d.X > 0):
                best = v
    if best is None:
        raise ValueError("the family has no %s elevation (2D families have none: use the plan view)" % side)
    return best


def view_for(fdoc, axis):
    """Where a reference plane perpendicular to `axis` is drawn and dimensioned: plan for x/y, front elevation for z."""
    return view_elevation(fdoc, "front") if _AXIS[axis] == "z" else view_plan(fdoc)


def ref_level(fdoc):
    levels = list(FilteredElementCollector(fdoc).OfClass(Level))
    if not levels:
        raise ValueError("the family has no reference level (a 2D family?)")
    return levels[0]


def planes(fdoc):
    return list(FilteredElementCollector(fdoc).OfClass(ReferencePlane))


def _plane_role(rp):
    p = rp.get_Parameter(BuiltInParameter.ELEM_REFERENCE_NAME)
    return p.AsInteger() if p is not None else 14


def plane(fdoc, ref):
    """A reference plane by name, by role ('left', 'center_x', 'top'…) or the object itself."""
    if isinstance(ref, ReferencePlane):
        return ref
    key = str(ref).strip().lower()
    for rp in planes(fdoc):
        if rp.Name.lower() == key:
            return rp
    role = REFERENCE.get(_NAME_TO_REFERENCE.get(key, key))
    if role is not None and role < 12:
        for rp in planes(fdoc):
            if _plane_role(rp) == role:
                return rp
    raise ValueError("no reference plane '%s' (planes: %s)" % (ref, ", ".join(rp.Name for rp in planes(fdoc)) or "none"))


def center(fdoc, axis):
    """The template's centre plane perpendicular to `axis` ('x': Center (Left/Right), 'y': Center (Front/Back))."""
    role = {"x": 1, "y": 4}[_AXIS[axis]]
    for rp in planes(fdoc):
        if _plane_role(rp) == role:
            return rp
    raise ValueError("the template has no centre plane for axis %s" % axis)


def plane_offset(rp):
    """Signed position of a reference plane along its normal, in mm."""
    pl = rp.GetPlane()
    n = pl.Normal
    axis = "x" if abs(n.X) > 0.9 else "y" if abs(n.Y) > 0.9 else "z"
    o = pl.Origin
    return mm({"x": o.X, "y": o.Y, "z": o.Z}[axis])


def plane_axis(rp):
    n = rp.Normal
    return "x" if abs(n.X) > 0.9 else "y" if abs(n.Y) > 0.9 else "z"


def ref_plane(fdoc, name, offset_mm, axis, reference=None, length_mm=3000):
    """A reference plane perpendicular to `axis` ('x', 'y' or 'z') at `offset_mm` from the origin, named, with its role
    ('left', 'right', 'front', 'back', 'bottom', 'top', 'strong', 'weak', 'none'; default: strong)."""
    axis = _AXIS[axis]
    o, L = ft(offset_mm), ft(length_mm)
    if axis == "x":
        a, b, c = XYZ(o, -L, 0), XYZ(o, L, 0), XYZ(o, 0, L)
    elif axis == "y":
        a, b, c = XYZ(-L, o, 0), XYZ(L, o, 0), XYZ(0, o, L)
    else:
        a, b, c = XYZ(-L, 0, o), XYZ(L, 0, o), XYZ(0, L, o)
    rp = fdoc.FamilyCreate.NewReferencePlane2(a, b, c, view_for(fdoc, axis))
    rp.Name = name
    role = REFERENCE.get(str(reference or _NAME_TO_REFERENCE.get(name.lower(), "strong")).lower(), REFERENCE["strong"])
    p = rp.get_Parameter(BuiltInParameter.ELEM_REFERENCE_NAME)
    if p is not None and not p.IsReadOnly:
        p.Set(role)
    return rp


def sketch_plane(fdoc, on):
    """A sketch plane on a reference plane (name, role or object) or on the reference level ('ref_level')."""
    if isinstance(on, SketchPlane):
        return on
    if isinstance(on, str) and on.lower() in ("ref_level", "level", "ref. level"):
        return SketchPlane.Create(fdoc, ref_level(fdoc).Id)
    rp = plane(fdoc, on)
    return SketchPlane.Create(fdoc, rp.Id)


# ---- parameters, formulas and types ---------------------------------------------------------------------------------

_SPECS = {
    "length": "Length", "number": "Number", "integer": "Int.Integer", "yesno": "Boolean.YesNo", "text": "String.Text",
    "material": "Reference.Material", "angle": "Angle", "area": "Area", "volume": "Volume", "url": "String.Url",
    "currency": "Currency",
}
_GROUPS = {
    "length": "Geometry", "number": "Data", "integer": "Data", "yesno": "Visibility", "text": "Text",
    "material": "Materials", "angle": "Geometry", "area": "Geometry", "volume": "Geometry", "url": "IdentityData",
    "currency": "Data",
}


def _forge(root, dotted):
    node = root
    for part in dotted.split("."):
        node = getattr(node, part)
    return node


def _spec(kind):
    kind = str(kind).lower()
    if kind not in _SPECS:
        raise ValueError("kind '%s' unknown (use %s)" % (kind, ", ".join(sorted(_SPECS))))
    return _forge(SpecTypeId, _SPECS[kind])


def _group(name, kind):
    key = name or _GROUPS.get(str(kind).lower(), "General")
    try:
        return getattr(GroupTypeId, key)
    except AttributeError:
        raise ValueError("parameter group '%s' unknown (Geometry, Dimensions, Materials, Constraints, IdentityData, "
                         "Visibility, Text, General, Construction, Data, Graphics)" % key)


def _is_length(fp):
    try:
        return fp.Definition.GetDataType() == SpecTypeId.Length
    except Exception:
        return False


def _ensure_type(fdoc, name="Default"):
    fm = fdoc.FamilyManager
    if fm.Types.Size == 0 or fm.CurrentType is None:
        t = fm.NewType(name)
        fm.CurrentType = t
    return fm.CurrentType


def find_param(fdoc, name):
    fp = fdoc.FamilyManager.get_Parameter(name)
    if fp is None:
        raise ValueError("no family parameter '%s' (parameters: %s)" % (name, ", ".join(p.Definition.Name for p in fdoc.FamilyManager.Parameters)))
    return fp


def _set_value(fdoc, fp, value):
    fm = fdoc.FamilyManager
    st = fp.StorageType
    if st == StorageType.Double:
        fm.Set(fp, ft(value) if _is_length(fp) else float(value))
    elif st == StorageType.Integer:
        fm.Set(fp, 1 if value is True else 0 if value is False else int(value))
    elif st == StorageType.String:
        fm.Set(fp, str(value))
    elif st == StorageType.ElementId:
        fm.Set(fp, value if isinstance(value, ElementId) else material(fdoc, value).Id)
    else:
        raise ValueError("parameter '%s' cannot be set" % fp.Definition.Name)


def param(fdoc, name, kind="length", instance=False, group=None, formula=None, value=None):
    """A family parameter (type by default). kind: length, number, integer, yesno, text, material, angle, area, volume.
    `value` (mm for lengths) is set on the current type; `formula` wins over value."""
    fm = fdoc.FamilyManager
    fp = fm.get_Parameter(name)
    if fp is None:
        fp = fm.AddParameter(name, _group(group, kind), _spec(kind), bool(instance))
    _ensure_type(fdoc)
    if formula:
        fm.SetFormula(fp, str(formula))
    elif value is not None:
        _set_value(fdoc, fp, value)
    return fp


def shared_param(fdoc, name, instance=False, group=None):
    """A shared parameter from Revit's current shared parameter file, added to the family (needed to tag or schedule it)."""
    app = fdoc.Application
    df = app.OpenSharedParameterFile() if app.SharedParametersFilename else None
    if df is None:
        raise ValueError("no shared parameter file is set in Revit (Manage > Shared Parameters)")
    for g in df.Groups:
        for d in g.Definitions:
            if d.Name == name:
                fm = fdoc.FamilyManager
                existing = fm.get_Parameter(name)
                if existing is not None:
                    return existing
                kind = "length" if d.GetDataType() == SpecTypeId.Length else "text"
                return fm.AddParameter(d, _group(group, kind), bool(instance))
    raise ValueError("no shared parameter '%s' in the shared parameter file" % name)


def formula(fdoc, name, text):
    fdoc.FamilyManager.SetFormula(find_param(fdoc, name), str(text))


def set_type(fdoc, name, values=None):
    """Creates the type when missing, makes it current and sets its values (mm for lengths)."""
    fm = fdoc.FamilyManager
    t = None
    for existing in fm.Types:
        if existing.Name == name:
            t = existing
    if t is None:
        t = fm.NewType(name)
    fm.CurrentType = t
    for key, value in (values or {}).items():
        _set_value(fdoc, find_param(fdoc, key), value)
    return t


def types(fdoc):
    return [t.Name for t in fdoc.FamilyManager.Types]


def parameters(fdoc):
    """[{name, kind, instance, formula, value}] of the current type (lengths in mm)."""
    fm = fdoc.FamilyManager
    out = []
    for fp in fm.Parameters:
        d = {"name": fp.Definition.Name, "instance": bool(fp.IsInstance), "formula": fp.Formula, "shared": bool(fp.IsShared)}
        try:
            d["kind"] = fp.Definition.GetDataType().TypeId.split(":")[-1].split("-")[0]
        except Exception:
            d["kind"] = str(fp.StorageType)
        t = fm.CurrentType
        if t is not None and t.HasValue(fp):
            st = fp.StorageType
            if st == StorageType.Double:
                v = t.AsDouble(fp)
                d["value"] = round(mm(v), 3) if _is_length(fp) else v
            elif st == StorageType.Integer:
                d["value"] = t.AsInteger(fp)
            elif st == StorageType.String:
                d["value"] = t.AsString(fp)
            elif st == StorageType.ElementId:
                i = t.AsElementId(fp)
                el = fdoc.GetElement(i) if i is not None else None
                d["value"] = el.Name if el is not None else None
        out.append(d)
    return out


# ---- dimensions and constraints -------------------------------------------------------------------------------------

def label_dim(fdoc, plane_a, plane_b, param_name=None, view=None, offset_mm=500):
    """A dimension between two parallel reference planes, labelled with a family parameter (it then drives them)."""
    a, b = plane(fdoc, plane_a), plane(fdoc, plane_b)
    axis = plane_axis(a)
    if plane_axis(b) != axis:
        raise ValueError("the two planes must be parallel")
    fdoc.Regenerate()   # a plane created in this transaction has no geometric reference before a regeneration
    v = view or view_for(fdoc, axis)
    oa, ob = ft(plane_offset(a)), ft(plane_offset(b))
    off = ft(offset_mm)
    if axis == "x":
        line = Line.CreateBound(XYZ(oa, off, 0), XYZ(ob, off, 0))
    elif axis == "y":
        line = Line.CreateBound(XYZ(off, oa, 0), XYZ(off, ob, 0))
    else:
        line = Line.CreateBound(XYZ(off, 0, oa), XYZ(off, 0, ob))
    refs = ReferenceArray()
    refs.Append(a.GetReference())
    refs.Append(b.GetReference())
    dim = fdoc.FamilyCreate.NewDimension(v, line, refs)
    if param_name:
        dim.FamilyLabel = find_param(fdoc, param_name)
    return dim


def equal_dim(fdoc, plane_names, view=None, offset_mm=500):
    """An EQ dimension across three or more parallel planes (keeps the middle ones centred)."""
    ps = [plane(fdoc, n) for n in plane_names]
    axis = plane_axis(ps[0])
    fdoc.Regenerate()
    v = view or view_for(fdoc, axis)
    offs = [ft(plane_offset(p)) for p in ps]
    off = ft(offset_mm)
    if axis == "x":
        line = Line.CreateBound(XYZ(min(offs), off, 0), XYZ(max(offs), off, 0))
    elif axis == "y":
        line = Line.CreateBound(XYZ(off, min(offs), 0), XYZ(off, max(offs), 0))
    else:
        line = Line.CreateBound(XYZ(off, 0, min(offs)), XYZ(off, 0, max(offs)))
    refs = ReferenceArray()
    for p in ps:
        refs.Append(p.GetReference())
    dim = fdoc.FamilyCreate.NewDimension(v, line, refs)
    dim.AreSegmentsEqual = True
    return dim


def _faces(element):
    opt = Options()
    opt.ComputeReferences = True
    opt.IncludeNonVisibleObjects = True
    out = []
    geo = element.get_Geometry(opt)
    if geo is None:
        return out
    for g in geo:
        solids = [g] if isinstance(g, Solid) else []
        if isinstance(g, GeometryInstance):
            solids = [s for s in g.GetInstanceGeometry() if isinstance(s, Solid)]
        for s in solids:
            for f in s.Faces:
                if isinstance(f, PlanarFace) and f.Reference is not None:
                    out.append(f)
    return out


def align(fdoc, element, plane_ref, view=None):
    """Locks the face of `element` lying on a reference plane to that plane (NewAlignment)."""
    rp = plane(fdoc, plane_ref)
    fdoc.Regenerate()
    pl = rp.GetPlane()
    n, o = pl.Normal, pl.Origin
    tol = ft(0.5)
    for f in _faces(element):
        if abs(abs(f.FaceNormal.DotProduct(n)) - 1.0) < 1e-6 and abs((f.Origin - o).DotProduct(n)) < tol:
            v = view or view_for(fdoc, plane_axis(rp))
            return fdoc.FamilyCreate.NewAlignment(v, rp.GetReference(), f.Reference)
    raise ValueError("no face of the element lies on plane '%s'" % rp.Name)


# ---- solids and voids -----------------------------------------------------------------------------------------------

def _loop(points, z=0.0, plane_xyz=None):
    pts = []
    for p in points:
        if plane_xyz is not None:
            pts.append(plane_xyz(p))
        else:
            q = list(p) + [None]
            pts.append(XYZ(ft(q[0]), ft(q[1]), ft(q[2]) if q[2] is not None else z))
    arr = CurveArray()
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        if a.DistanceTo(b) < 1e-9:
            continue
        arr.Append(Line.CreateBound(a, b))
    return arr


def _loops(profile, z=0.0, plane_xyz=None):
    arr = CurveArrArray()
    first = profile[0]
    loops = profile if first and not isinstance(first[0], (int, float)) else [profile]
    for loop in loops:
        arr.Append(_loop(loop, z, plane_xyz))
    return arr


def _finish(fdoc, element, material_ref=None, subcategory_ref=None, material_param=None):
    if subcategory_ref:
        set_subcategory(fdoc, element, subcategory_ref)
    if material_param:
        associate(fdoc, element, BuiltInParameter.MATERIAL_ID_PARAM, material_param)
    elif material_ref:
        p = element.get_Parameter(BuiltInParameter.MATERIAL_ID_PARAM)
        if p is not None:
            p.Set(material(fdoc, material_ref).Id)
    return element


def extrusion(fdoc, profile_mm, depth_mm, on="ref_level", solid=True, material=None, subcategory=None, material_param=None):
    """An extrusion of a closed profile ([(x, y), …] in mm, or several loops) drawn on a plane, `depth_mm` along its
    normal. `on`: 'ref_level', a reference plane name or a SketchPlane."""
    sp = sketch_plane(fdoc, on)
    pl = sp.GetPlane()

    def to_plane(p):
        q = list(p) + [0]
        return pl.Origin + pl.XVec * ft(q[0]) + pl.YVec * ft(q[1])

    ex = fdoc.FamilyCreate.NewExtrusion(bool(solid), _loops(profile_mm, plane_xyz=to_plane), sp, ft(depth_mm))
    return _finish(fdoc, ex, material, subcategory, material_param)


def box(fdoc, left, right, front, back, bottom, top, solid=True, material=None, subcategory=None, material_param=None, lock=True):
    """A box whose six faces lie on six reference planes (names, roles or objects; bottom may be 'ref_level') and are
    locked to them: the planes, and the parameters that drive them, then drive the box."""
    L, R, F, B = plane(fdoc, left), plane(fdoc, right), plane(fdoc, front), plane(fdoc, back)
    T = plane(fdoc, top)
    x0, x1 = sorted((plane_offset(L), plane_offset(R)))
    y0, y1 = sorted((plane_offset(F), plane_offset(B)))
    if isinstance(bottom, str) and bottom.lower() in ("ref_level", "level", "ref. level"):
        z0 = mm(ref_level(fdoc).Elevation)
        sp = sketch_plane(fdoc, "ref_level")
        bottom_plane = None
    else:
        bottom_plane = plane(fdoc, bottom)
        z0 = plane_offset(bottom_plane)
        sp = sketch_plane(fdoc, bottom_plane)
    z1 = plane_offset(T)
    height = z1 - z0
    if height <= 0:
        raise ValueError("top must be above bottom")
    loops = _loops([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z=ft(z0))
    ex = fdoc.FamilyCreate.NewExtrusion(bool(solid), loops, sp, ft(height))
    _finish(fdoc, ex, material, subcategory, material_param)
    if lock:
        fdoc.Regenerate()
        for rp in (L, R, F, B, T):
            align(fdoc, ex, rp)
        if bottom_plane is not None:
            align(fdoc, ex, bottom_plane)
    return ex


def revolution(fdoc, profile_mm, axis_mm, on="center_y", start_deg=0, end_deg=360, solid=True, material=None, subcategory=None, material_param=None):
    """A revolution of a profile around an axis ((x1, y1), (x2, y2) in the sketch plane's coordinates)."""
    sp = sketch_plane(fdoc, on)
    pl = sp.GetPlane()

    def to_plane(p):
        q = list(p) + [0]
        return pl.Origin + pl.XVec * ft(q[0]) + pl.YVec * ft(q[1])

    axis = Line.CreateBound(to_plane(axis_mm[0]), to_plane(axis_mm[1]))
    rv = fdoc.FamilyCreate.NewRevolution(bool(solid), _loops(profile_mm, plane_xyz=to_plane), sp, axis, math.radians(start_deg), math.radians(end_deg))
    return _finish(fdoc, rv, material, subcategory, material_param)


def sweep(fdoc, path_mm, profile_mm, on="ref_level", solid=True, material=None, subcategory=None, material_param=None):
    """A sweep: a profile ([(u, v), …] mm, in the plane perpendicular to the path at its start) along an open path
    ([(x, y, z), …] mm) drawn on a plane."""
    sp = sketch_plane(fdoc, on)
    path = CurveArray()
    pts = [_xyz(p) for p in path_mm]
    for i in range(len(pts) - 1):
        path.Append(Line.CreateBound(pts[i], pts[i + 1]))
    prof = CurveArrArray()
    loop = CurveArray()
    pp = [XYZ(ft(p[0]), ft(p[1]), 0) for p in profile_mm]
    for i in range(len(pp)):
        a, b = pp[i], pp[(i + 1) % len(pp)]
        if a.DistanceTo(b) > 1e-9:
            loop.Append(Line.CreateBound(a, b))
    prof.Append(loop)
    profile = fdoc.Application.Create.NewCurveLoopsProfile(prof)
    sw = fdoc.FamilyCreate.NewSweep(bool(solid), path, sp, profile, 0, ProfilePlaneLocation.Start)
    return _finish(fdoc, sw, material, subcategory, material_param)


def blend(fdoc, base_mm, top_mm, height_mm, on="ref_level", solid=True, material=None, subcategory=None, material_param=None):
    """A blend between a base profile and a top profile (same number of vertices is best), `height_mm` apart."""
    sp = sketch_plane(fdoc, on)
    pl = sp.GetPlane()

    def to_plane(p):
        q = list(p) + [0]
        return pl.Origin + pl.XVec * ft(q[0]) + pl.YVec * ft(q[1])

    def to_top(p):
        # NewBlend answers "Unexpected internal error: code 1" when both profiles lie on the sketch plane (T-15):
        # the top profile is drawn at the blend height above it.
        return to_plane(p) + pl.Normal * ft(height_mm)

    bl = fdoc.FamilyCreate.NewBlend(bool(solid), _loop(top_mm, plane_xyz=to_top), _loop(base_mm, plane_xyz=to_plane), sp)
    p = bl.get_Parameter(BuiltInParameter.BLEND_END_PARAM)
    if p is not None:
        p.Set(ft(height_mm))
    return _finish(fdoc, bl, material, subcategory, material_param)


def cut(fdoc, solid_element, void_element):
    """Makes a void cut a solid when Revit did not do it by itself."""
    if not SolidSolidCutUtils.CanElementCutElement(void_element, solid_element):
        raise ValueError("this void cannot cut that solid")
    SolidSolidCutUtils.AddCutBetweenSolids(fdoc, solid_element, void_element)


def bbox_mm(element):
    """The bounding box of an element in mm: {min: [x, y, z], max: [x, y, z], size: [dx, dy, dz]}."""
    bb = element.get_BoundingBox(None)
    if bb is None:
        return None
    lo, hi = bb.Min, bb.Max
    size = [round(mm(hi.X - lo.X), 2), round(mm(hi.Y - lo.Y), 2), round(mm(hi.Z - lo.Z), 2)]
    return {"min": [round(mm(lo.X), 2), round(mm(lo.Y), 2), round(mm(lo.Z), 2)],
            "max": [round(mm(hi.X), 2), round(mm(hi.Y), 2), round(mm(hi.Z), 2)], "size": size}


# ---- materials, subcategories, visibility, family settings ----------------------------------------------------------

def material(fdoc, ref):
    """A material of the family document by name (created when missing) or by id."""
    if isinstance(ref, ElementId):
        return fdoc.GetElement(ref)
    if isinstance(ref, Material):
        return ref
    for m in FilteredElementCollector(fdoc).OfClass(Material):
        if m.Name.lower() == str(ref).lower():
            return m
    return fdoc.GetElement(Material.Create(fdoc, str(ref)))


def associate(fdoc, element, element_param, family_param_name):
    """Links an element parameter (a BuiltInParameter or a name) to a family parameter."""
    p = element.get_Parameter(element_param) if isinstance(element_param, BuiltInParameter) else element.LookupParameter(str(element_param))
    if p is None:
        raise ValueError("the element has no parameter %s" % element_param)
    fdoc.FamilyManager.AssociateElementParameterToFamilyParameter(p, find_param(fdoc, family_param_name))


def family_category(fdoc, ref=None):
    """Reads (ref None) or sets the family category (name or OST_ name)."""
    if ref is None:
        c = fdoc.OwnerFamily.FamilyCategory
        return c.Name if c is not None else None
    cats = fdoc.Settings.Categories
    key = str(ref)
    cat = None
    if key.startswith("OST_"):
        cat = cats.get_Item(getattr(BuiltInCategory, key))
    else:
        for c in cats:
            if c.Name.lower() == key.lower():
                cat = c
    if cat is None:
        raise ValueError("no category '%s'" % ref)
    fdoc.OwnerFamily.FamilyCategory = cat
    return cat.Name


def subcategory(fdoc, name, line_weight=None, color=None, material_ref=None):
    """A subcategory of the family category (created when missing), with optional projection line weight, colour and material."""
    parent = fdoc.OwnerFamily.FamilyCategory
    sub = None
    for c in parent.SubCategories:
        if c.Name.lower() == name.lower():
            sub = c
    if sub is None:
        sub = fdoc.Settings.Categories.NewSubcategory(parent, name)
    if line_weight is not None:
        sub.SetLineWeight(int(line_weight), GraphicsStyleType.Projection)
    if color is not None:
        r, g, b = color
        sub.LineColor = Color(int(r), int(g), int(b))
    if material_ref is not None:
        sub.Material = material(fdoc, material_ref)
    return sub


def set_subcategory(fdoc, element, ref):
    sub = subcategory(fdoc, ref) if isinstance(ref, str) else ref
    p = element.get_Parameter(BuiltInParameter.FAMILY_ELEM_SUBCATEGORY)
    if p is None:
        raise ValueError("this element has no subcategory")
    p.Set(sub.Id)


def _view_specific(element):
    """Symbolic lines (and other view-specific family elements) take FamilyElementVisibilityType.ViewSpecific."""
    if isinstance(element, SymbolicCurve):
        return True
    try:
        return bool(element.ViewSpecific)
    except Exception:
        return False


def visibility(fdoc, element, plan=True, front_back=True, left_right=True, coarse=True, medium=True, fine=True, when_cut=True,
               only_when_cut=False):
    """Where a family element shows (Revit's Visibility Settings dialog), set with FamilyElementVisibility and the
    element's SetVisibility (solids, voids' forms, model and symbolic lines, model text, imports).
    A model element (solid, model line): plan (Plan/RCP), front_back, left_right, the detail levels, and `when_cut`
    = "When cut in Plan/RCP (if category permits)" (IsShownInPlanRCPCut: shown when the cut plane of a plan passes
    through the instance; meaningful only for categories cut in the family). A view-specific element (symbolic line):
    the detail levels, and `only_when_cut` = "Only when instance is cut" (IsShownOnlyWhenCut); plan, front_back,
    left_right and when_cut do not apply to it. Returns what was set."""
    if not hasattr(element, "SetVisibility"):
        raise ValueError("this element has no visibility settings (solids, forms, model and symbolic lines, model text "
                         "and imports have them)")
    view_specific = _view_specific(element)
    kind = FamilyElementVisibilityType.ViewSpecific if view_specific else FamilyElementVisibilityType.Model
    s = FamilyElementVisibility(kind)
    s.IsShownInCoarse = bool(coarse)
    s.IsShownInMedium = bool(medium)
    s.IsShownInFine = bool(fine)
    out = {"type": "view_specific" if view_specific else "model", "coarse": bool(coarse), "medium": bool(medium), "fine": bool(fine)}
    if view_specific:
        s.IsShownOnlyWhenCut = bool(only_when_cut)
        out["only_when_cut"] = bool(only_when_cut)
    else:
        s.IsShownInTopBottom = bool(plan)
        s.IsShownInFrontBack = bool(front_back)
        s.IsShownInLeftRight = bool(left_right)
        s.IsShownInPlanRCPCut = bool(when_cut)
        out.update({"plan": bool(plan), "front_back": bool(front_back), "left_right": bool(left_right), "when_cut": bool(when_cut)})
    element.SetVisibility(s)
    return out


def family_settings(fdoc, work_plane_based=None, always_vertical=None, shared=None, room_calculation_point=None, cut_with_voids=None):
    """Family-level switches: work plane based, always vertical, shared, room calculation point, can be cut with voids."""
    fam = fdoc.OwnerFamily
    for bip, value in ((BuiltInParameter.FAMILY_WORK_PLANE_BASED, work_plane_based), (BuiltInParameter.FAMILY_ALWAYS_VERTICAL, always_vertical),
                       (BuiltInParameter.FAMILY_SHARED, shared), (BuiltInParameter.ROOM_CALCULATION_POINT, room_calculation_point),
                       (BuiltInParameter.FAMILY_ALLOW_CUT_WITH_VOIDS, cut_with_voids)):
        if value is None:
            continue
        p = fam.get_Parameter(bip)
        if p is not None and not p.IsReadOnly:
            p.Set(1 if value else 0)


# ---- 2D: symbolic, model and detail lines, regions, text, labels ----------------------------------------------------

def _polyline(points_mm, closed=False):
    pts = [_xyz(p) for p in points_mm]
    pairs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    if closed and len(pts) > 2:
        pairs.append((pts[-1], pts[0]))
    return [Line.CreateBound(a, b) for a, b in pairs if a.DistanceTo(b) > 1e-9]


def symbolic_lines(fdoc, points_mm, closed=False, view=None, subcategory_ref=None):
    """Symbolic lines in the plan view (what a 3D family shows in plan at coarse detail)."""
    v = view or view_plan(fdoc)
    sp = SketchPlane.Create(fdoc, Plane.CreateByNormalAndOrigin(v.ViewDirection, v.Origin))
    out = [fdoc.FamilyCreate.NewSymbolicCurve(c, sp) for c in _polyline(points_mm, closed)]
    for c in out:
        if subcategory_ref:
            set_subcategory(fdoc, c, subcategory_ref)
    return out


def model_lines(fdoc, points_mm, closed=False, on="ref_level"):
    sp = sketch_plane(fdoc, on)
    return [fdoc.FamilyCreate.NewModelCurve(c, sp) for c in _polyline(points_mm, closed)]


def detail_lines(fdoc, points_mm, closed=False, view=None, line_style=None):
    """Detail lines of a 2D family (annotation, tag, title block, detail item, profile)."""
    v = view or view_plan(fdoc)
    out = [fdoc.FamilyCreate.NewDetailCurve(v, c) for c in _polyline(points_mm, closed)]
    if line_style:
        styles = dict((gs.Name, gs) for gs in FilteredElementCollector(fdoc).OfClass(GraphicsStyle))
        if line_style not in styles:
            raise ValueError("no line style '%s' (styles: %s)" % (line_style, ", ".join(sorted(styles))))
        for c in out:
            c.LineStyle = styles[line_style]
    return out


def filled_region(fdoc, loop_mm, region_type=None, view=None):
    v = view or view_plan(fdoc)
    types_ = list(FilteredElementCollector(fdoc).OfClass(FilledRegionType))
    if not types_:
        raise ValueError("the family has no filled region type")
    t = types_[0]
    if region_type:
        hits = [x for x in types_ if x.Name.lower() == str(region_type).lower()]
        if not hits:
            raise ValueError("no filled region type '%s'" % region_type)
        t = hits[0]
    from System.Collections.Generic import List as _List
    loop = CurveLoop()
    for c in _polyline(loop_mm, closed=True):
        loop.Append(c)
    loops = _List[CurveLoop]()
    loops.Add(loop)
    return FilledRegion.Create(fdoc, t.Id, v.Id, loops)


def text(fdoc, content, at_mm, text_type=None, view=None):
    v = view or view_plan(fdoc)
    tid = None
    for t in FilteredElementCollector(fdoc).OfClass(TextNoteType):
        if tid is None or (text_type and t.Name.lower() == str(text_type).lower()):
            tid = t.Id
            if text_type and t.Name.lower() == str(text_type).lower():
                break
    if tid is None:
        raise ValueError("the family has no text type")
    return TextNote.Create(fdoc, v.Id, _xyz(at_mm), str(content), tid)


def labels(fdoc, view=None):
    """The labels of a 2D family (TextElement with a Label parameter; a TextNote is not one), with what they show."""
    v = view or view_plan(fdoc)
    out = []
    for e in FilteredElementCollector(fdoc).OwnedByView(v.Id).OfClass(TextElement):
        if isinstance(e, TextNote):
            continue
        p = e.LookupParameter("Label")
        if p is None:
            continue
        sample = e.LookupParameter("Sample Text")
        out.append({"id": e.Id.Value, "shows": p.AsValueString(), "sample": sample.AsString() if sample is not None else None,
                    "type": e.Name if hasattr(e, "Name") else None})
    return out


def label(fdoc, at_mm, source=None, index=0, sample=None, view=None):
    """A label (a text that shows a parameter) in a tag or title block. Revit's API neither creates a label nor reads
    or sets the parameter it shows: the label is copied from `source` (an open family document, e.g.
    F.open_family(project, 'Door Tag')), chosen by `index` among F.labels(source) or by its `sample` text, and moved
    to `at_mm`. It keeps showing what it showed in the source family (a parameter of the same name in the new family).
    Without a source: a clear refusal."""
    if source is None:
        raise ValueError("Revit's API cannot create a label from nothing: pass source=F.open_family(project, '<a tag or "
                         "title block of the library>') holding the label to copy, or add the label in Revit once the "
                         "family is loaded")
    v = view or view_plan(fdoc)
    have = labels(source)
    if sample is not None:
        hits = [l for l in have if (l["sample"] or "").strip().lower() == str(sample).strip().lower()]
    else:
        hits = have[index:index + 1]
    if not hits:
        raise ValueError("the source family holds no such label (it holds %d: %s); what a label shows cannot be read "
                         "or changed by program" % (len(have), ", ".join(repr((l["sample"] or "").strip()) for l in have) or "none"))
    from System.Collections.Generic import List as _List
    ids = _List[ElementId]()
    ids.Add(ElementId(hits[0]["id"]))
    try:
        copied = ElementTransformUtils.CopyElements(view_plan(source), ids, v, Transform.Identity, CopyPasteOptions())
    except Exception as e:
        raise ValueError("Revit refused to copy the label (%s): a label copies only between families of the same category "
                         "(door tag to door tag, title block to title block); source: %s, this family: %s"
                         % (str(e).splitlines()[0], family_category(source), family_category(fdoc)))
    el = fdoc.GetElement(copied[0])
    target = _xyz(at_mm)
    origin = el.Coord if hasattr(el, "Coord") else None
    if origin is not None:
        ElementTransformUtils.MoveElement(fdoc, el.Id, target - origin)
    return el


# ---- nested families, flexing, saving, loading, placing -------------------------------------------------------------

def _LoadOptions(overwrite, overwrite_parameters):
    """IFamilyLoadOptions built when needed (the Revit API is absent from the engine of the tests)."""
    class Options(IFamilyLoadOptions):
        def OnFamilyFound(self, familyInUse, overwriteParameterValues):
            overwriteParameterValues.Value = bool(overwrite_parameters)
            return bool(overwrite)

        def OnSharedFamilyFound(self, sharedFamily, familyInUse, source, overwriteParameterValues):
            source.Value = FamilySource.Family
            overwriteParameterValues.Value = bool(overwrite_parameters)
            return bool(overwrite)

    return Options()


def nest(fdoc, path, type_name=None, at_mm=(0, 0, 0), on="ref_level", shared=None):
    """Loads a .rfa into the family and places one instance of it (a nested family)."""
    path = _check_path(path, ".rfa")
    if not file_exists(path):
        raise ValueError("no family file at %s" % path)
    loaded, fam = fdoc.LoadFamily(path, _LoadOptions(True, False))
    if fam is None:
        stem = path.split("\\")[-1][:-4]
        fams = [f for f in FilteredElementCollector(fdoc).OfClass(Family) if f.Name == stem]
        if not fams:
            raise ValueError("Revit did not load %s" % path)
        fam = fams[0]
    symbols = [fdoc.GetElement(i) for i in fam.GetFamilySymbolIds()]
    sym = symbols[0]
    if type_name:
        hits = [s for s in symbols if s.Name == type_name]
        if not hits:
            raise ValueError("no type '%s' in %s" % (type_name, fam.Name))
        sym = hits[0]
    if not sym.IsActive:
        sym.Activate()
    sp = sketch_plane(fdoc, on)
    if fam.FamilyCategory is not None and fam.FamilyCategory.CategoryType == CategoryType.Annotation:
        inst = fdoc.FamilyCreate.NewFamilyInstance(_xyz(at_mm), sym, view_plan(fdoc))
    else:
        inst = fdoc.FamilyCreate.NewFamilyInstance(_xyz(at_mm), sym, _Structure.StructuralType.NonStructural)
    if shared is not None:
        p = fam.get_Parameter(BuiltInParameter.FAMILY_SHARED)
        if p is not None and not p.IsReadOnly:
            p.Set(1 if shared else 0)
    return inst


def _first_line(e):
    s = str(e)
    return s.splitlines()[0] if s else "an error with no message"


def _flex_errors(accessor, errors):
    """The failures preprocessor of one flex transaction (R18): the errors Revit reports at commit (unsatisfied
    constraints, a dimension that cannot take a value) are noted, then the transaction is rolled back silently
    (failures cleared after the rollback, so neither the user nor the write guard has to handle them). Warnings are
    deleted here: the flex is rolled back anyway, so they must not reach the guard and the answer's failures."""
    for f in accessor.GetFailureMessages():
        if f.GetSeverity() == FailureSeverity.Warning:
            accessor.DeleteWarning(f)
        else:
            errors.append(f.GetDescriptionText() or "an error Revit did not describe")
    if not errors:
        return FailureProcessingResult.Continue
    options = accessor.GetFailureHandlingOptions()
    options.SetClearAfterRollback(True)
    accessor.SetFailureHandlingOptions(options)
    return FailureProcessingResult.ProceedWithRollBack


def _FlexFailures():
    """IFailuresPreprocessor built when needed (the Revit API is absent from the engine of the tests)."""
    class FlexFailures(IFailuresPreprocessor):
        def __init__(self):
            self.errors = []

        def PreprocessFailures(self, accessor):
            return _flex_errors(accessor, self.errors)

    return FlexFailures()


def flex(fdoc):
    """Applies every type in turn, each in its own transaction committed under a failures preprocessor, inside a
    transaction group that is always rolled back: the flex keeps nothing. {type: 'ok' | [messages]}: the messages are
    the errors Revit reports when it commits the type (R18: unsatisfied constraints show at commit, not at
    Regenerate()). Called outside any open transaction of the family. A family that fails here is not loaded."""
    if fdoc.IsModifiable:
        raise ValueError("F.flex opens and rolls back its own transactions: call it outside a transaction of the family "
                         "(create_family and edit_family flex after the body)")
    fm = fdoc.FamilyManager
    out = {}
    group = TransactionGroup(fdoc, "rift: flex")
    if group.Start() != TransactionStatus.Started:
        raise ValueError("Revit did not start the flex of the family")
    try:
        for t in list(fm.Types):
            name = t.Name
            pre = _FlexFailures()
            tr = Transaction(fdoc, "rift: flex " + name)
            options = tr.GetFailureHandlingOptions()
            options.SetFailuresPreprocessor(pre)
            tr.SetFailureHandlingOptions(options)
            if tr.Start() != TransactionStatus.Started:
                out[name] = ["Revit did not start the transaction to apply this type"]
                continue
            try:
                fm.CurrentType = t
                fdoc.Regenerate()
            except Exception as e:
                if tr.HasStarted() and not tr.HasEnded():
                    tr.RollBack()
                out[name] = pre.errors[:10] + [_first_line(e)]
                continue
            status = tr.Commit()
            if pre.errors:
                out[name] = pre.errors[:10]
            elif status != TransactionStatus.Committed:
                out[name] = ["Revit rolled back this type (status %s)" % status]
            else:
                out[name] = "ok"
    finally:
        if group.HasStarted() and not group.HasEnded():
            group.RollBack()
    return out


def save_as(fdoc, path, overwrite=False):
    """Saves the family document for `path`: only a path the request declared (save_to / writes). ADR-050: the document
    is saved to a staging file of the run, and the guard moves it to `path` only if the run is kept; a failure, a Revit
    failure, a Discard or a dry run leaves `path` as it was. During a dry run nothing is saved and the file is announced
    to the receipt (`files`, with whether it exists). Returns {path, existed, written, staged|dry_run}; the run's `files`
    says whether the file was really written."""
    path = _check_path(path, ".rfa" if fdoc.IsFamilyDocument else ".rvt")
    allowed, dry = may_write(path)
    existed = file_exists(path)
    if not allowed:
        raise ValueError("this run may not write %s: pass it in save_to (family tools) or writes (run_modify)" % path)
    if existed and not overwrite:
        raise ValueError("%s exists: pass overwrite=True to replace it" % path)
    files = _files()
    if dry:
        if files is not None:
            existed = bool(files.Record(path))
        return {"path": path, "existed": existed, "written": False, "dry_run": True}
    if files is None:
        raise ValueError("this run cannot save a file (no write guard): save in run_modify or a family tool")
    staged = files.Stage(path, bool(overwrite))
    opts = SaveAsOptions()
    # The staging file is in the run's own folder: a second save to the same target replaces it. Whether the target
    # itself may be replaced was decided above and by Stage.
    opts.OverwriteExistingFile = True
    opts.Compact = True
    if str(fdoc.PathName).lower() == str(staged).lower():
        # A second save to the same target: the document already lives at the staging path, and Revit takes a SaveAs to
        # its own path for a Save, which the guard blocks (T-16). Leave through a temporary file of the run first.
        fdoc.SaveAs(files.Scratch(str(staged).replace("/", "\\").split("\\")[-1]), opts)
    fdoc.SaveAs(staged, opts)
    return {"path": path, "existed": existed, "written": False, "staged": True}


def _family_ids(project):
    return dict((f.Id.Value, f.Name) for f in FilteredElementCollector(project).OfClass(Family))


def load(fdoc, project, overwrite=False, overwrite_parameters=False, name=None):
    """Loads the family document into the project under `name` (default: the document's title); reloads over an
    existing family of that name only with overwrite=True. A document whose title is not `name` ("Family1" for a new
    family) is first saved to a temporary file of the run named `name`.rfa, so Revit loads it under that name and never
    over another family. Refused after the fact (the run then keeps nothing) when Revit loaded over a family of another
    name, or when a reload returned nothing. Returns the Family of the project."""
    name = str(name).strip() if name else _title(fdoc)
    if not name:
        raise ValueError("a family needs a name to be loaded")
    if _title(fdoc) != name:
        files = _files()
        if files is None:
            raise ValueError("the family document is titled '%s', not '%s': only a modify run can rename it before loading" % (_title(fdoc), name))
        opts = SaveAsOptions()
        opts.OverwriteExistingFile = False
        fdoc.SaveAs(files.Scratch(name + ".rfa"), opts)
        if _title(fdoc) != name:
            raise ValueError("the family document could not be renamed '%s' before loading (title: '%s')" % (name, _title(fdoc)))
    before = _family_ids(project)
    if name in before.values() and not overwrite:
        raise ValueError("a family named '%s' is already in the project: pass overwrite=True to reload it" % name)
    fam = fdoc.LoadFamily(project, _LoadOptions(overwrite, overwrite_parameters))
    if fam is None or not fam.IsValidObject:
        if name in before.values():
            raise ValueError("Revit did not reload '%s': the family in the project was not replaced" % name)
        hits = [f for f in FilteredElementCollector(project).OfClass(Family) if f.Name == name and f.Id.Value not in before]
        if not hits:
            raise ValueError("Revit did not load '%s' into the project" % name)
        fam = hits[0]
    was = before.get(fam.Id.Value)
    if was is not None and was != name:
        raise ValueError("Revit loaded '%s' over the family '%s' of the project: nothing is kept" % (name, was))
    return fam


def symbol(project, family, type_name=None):
    """A type (FamilySymbol) of a loaded family, activated."""
    if isinstance(family, str):
        hits = [f for f in FilteredElementCollector(project).OfClass(Family) if f.Name == family]
        if len(hits) != 1:
            raise ValueError("%s '%s'" % ("no family named" if not hits else "several families named", family))
        family = hits[0]
    symbols = [project.GetElement(i) for i in family.GetFamilySymbolIds()]
    if not symbols:
        raise ValueError("'%s' has no type" % family.Name)
    sym = symbols[0]
    if type_name:
        hits = [s for s in symbols if s.Name == type_name]
        if not hits:
            raise ValueError("no type '%s' in '%s' (types: %s)" % (type_name, family.Name, ", ".join(s.Name for s in symbols)))
        sym = hits[0]
    if not sym.IsActive:
        sym.Activate()
        project.Regenerate()
    return sym


def place(project, family, type_name=None, level=None, at_mm=(0, 0, 0), view=None, host=None):
    """Places one instance in the project: on a level (model families), in a view (annotation symbols, detail items),
    or on a host (face/wall based families)."""
    sym = symbol(project, family, type_name)
    cat = sym.Family.FamilyCategory
    pt = _xyz(at_mm)
    if cat is not None and cat.Id.Value == int(BuiltInCategory.OST_TitleBlocks):
        # A title block lives on a sheet: placing one is creating a sheet with it.
        return ViewSheet.Create(project, sym.Id)
    if cat is not None and (cat.CategoryType == CategoryType.Annotation or cat.Id.Value == int(BuiltInCategory.OST_DetailComponents)):
        v = view if view is not None else project.ActiveView
        return project.Create.NewFamilyInstance(pt, sym, v)
    if host is not None:
        return project.Create.NewFamilyInstance(pt, sym, host, _Structure.StructuralType.NonStructural)
    lv = None
    if level is not None:
        if isinstance(level, Level):
            lv = level
        else:
            hits = [l for l in FilteredElementCollector(project).OfClass(Level) if l.Name == str(level)]
            if not hits:
                raise ValueError("no level '%s'" % level)
            lv = hits[0]
    else:
        levels = sorted(FilteredElementCollector(project).OfClass(Level), key=lambda l: l.Elevation)
        lv = levels[0] if levels else None
    if lv is None:
        return project.Create.NewFamilyInstance(pt, sym, _Structure.StructuralType.NonStructural)
    return project.Create.NewFamilyInstance(pt, sym, lv, _Structure.StructuralType.NonStructural)


def tag(project, element, tag_family, view=None, at_mm=None, type_name=None, leader=False):
    """Tags an element with a loaded tag family, in a view."""
    sym = symbol(project, tag_family, type_name)
    v = view if view is not None else project.ActiveView
    pt = _xyz(at_mm) if at_mm is not None else (element.Location.Point if hasattr(element.Location, "Point") else XYZ.Zero)
    return IndependentTag.Create(project, sym.Id, v.Id, Reference(element), bool(leader), TagOrientation.Horizontal, pt)
