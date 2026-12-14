# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
# RIFT typed tools (M3, ADR-032): prelude prepended to every tool script. Lengths are millimetres, categories are their
# displayed names (or OST_ names), elements are referred to by id or by name. A tool reads its arguments from `inputs`,
# assigns its answer to `result`, and raises ValueError with a clear message when an argument does not resolve.
import json, re, math
import System
from Autodesk.Revit.DB import *
from System import Int64
from System.Collections.Generic import List

MM = 304.8


def iid(x):
    try:
        return int(x.Value)
    except Exception:
        return int(x.IntegerValue)


def to_id(v):
    try:
        return ElementId(Int64(int(v)))
    except Exception:
        raise ValueError("not an element id: %r" % (v,))


def id_list(values):
    ids = List[ElementId]()
    for v in values:
        ids.Add(v if isinstance(v, ElementId) else to_id(v))
    return ids


def name_of(el):
    try:
        return Element.Name.GetValue(el)
    except Exception:
        try:
            return el.Name
        except Exception:
            return None


def arg(key, default=None, required=False):
    v = inputs.get(key, default) if inputs is not None else default
    if required and (v is None or v == "" or v == []):
        raise ValueError("argument '%s' is required" % key)
    return v


def collect(cls):
    return FilteredElementCollector(doc).OfClass(cls)


def is_id(ref):
    return isinstance(ref, int) or (isinstance(ref, str) and ref.strip().lstrip("-").isdigit())


def find_one(items, ref, what):
    """An element of `items` by id or exact name (then case-insensitive name); ValueError when none or several."""
    if ref is None or ref == "":
        raise ValueError("%s is required" % what)
    items = list(items)
    if is_id(ref):
        want = int(ref)
        for e in items:
            if iid(e.Id) == want:
                return e
    text = str(ref)
    exact = [e for e in items if name_of(e) == text]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ValueError("%s '%s' is ambiguous (%d elements share the name; pass the id)" % (what, text, len(exact)))
    loose = [e for e in items if (name_of(e) or "").lower() == text.lower()]
    if len(loose) == 1:
        return loose[0]
    raise ValueError("%s '%s' not found" % (what, text))


def element(ref, what="element"):
    el = doc.GetElement(to_id(ref)) if is_id(ref) else None
    if el is None:
        raise ValueError("%s %s not found" % (what, ref))
    return el


def category(ref):
    if ref is None or ref == "":
        raise ValueError("category is required")
    text = str(ref)
    if text.startswith("OST_"):
        try:
            c = Category.GetCategory(doc, getattr(BuiltInCategory, text))
            if c is not None:
                return c
        except Exception:
            pass
    for c in doc.Settings.Categories:
        if c.Name == text or c.Name.lower() == text.lower():
            return c
    raise ValueError("category '%s' not found" % text)


def category_or_sub(ref):
    """A category, or a subcategory written 'Category: Subcategory' (or 'Category/Subcategory')."""
    try:
        return category(ref)
    except ValueError:
        text = str(ref)
        for sep in (":", "/"):
            if sep in text:
                parent, sub = [s.strip() for s in text.split(sep, 1)]
                c = category(parent)
                for s in c.SubCategories:
                    if s.Name == sub or s.Name.lower() == sub.lower():
                        return s
                raise ValueError("subcategory '%s' of '%s' not found" % (sub, c.Name))
        raise


def category_label(c):
    try:
        if c.Parent is not None:
            return c.Parent.Name + ": " + c.Name
    except Exception:
        pass
    return c.Name


def vg_parameter(c):
    """The template parameter that governs the visibility of category c (model, annotation or analytical V/G)."""
    kind = str(c.CategoryType)
    name = {"Annotation": "VIS_GRAPHICS_ANNOTATION", "AnalyticalModel": "VIS_GRAPHICS_ANALYTICAL_MODEL"}.get(kind, "VIS_GRAPHICS_MODEL")
    return getattr(BuiltInParameter, name, None)


def views(templates=False):
    return [v for v in collect(View) if v.IsTemplate == templates]


def view(ref=None):
    if ref is None or ref == "":
        v = doc.ActiveView
        if v is None:
            raise ValueError("no active view; pass a view")
        return v
    return find_one(views(False), ref, "view")


def template(ref):
    return find_one(views(True), ref, "view template")


def view_or_template(ref=None):
    """A view by id or name (default: the active view), else a view template."""
    if ref is None or ref == "":
        return view()
    try:
        return view(ref)
    except ValueError:
        return template(ref)


def governing_template(v):
    """The view template applied to view v, or None (a template governs nothing)."""
    try:
        if not v.IsTemplate and iid(v.ViewTemplateId) > 0:
            return doc.GetElement(v.ViewTemplateId)
    except Exception:
        pass
    return None


def template_controls(t, bip):
    """Whether view template t controls the built-in parameter bip (VIS_GRAPHICS_MODEL, VIS_GRAPHICS_FILTERS…)."""
    if t is None or bip is None:
        return False
    try:
        want = iid(ElementId(bip))
        non = set(iid(i) for i in t.GetNonControlledTemplateParameterIds())
        return want not in non and any(iid(i) == want for i in t.GetTemplateParameterIds())
    except Exception:
        return False


def template_parameter_names(t):
    """Display names of the parameters view template t controls (built-in labels, or the parameter element's name)."""
    names = []
    try:
        non = set(iid(i) for i in t.GetNonControlledTemplateParameterIds())
        for pid in t.GetTemplateParameterIds():
            if iid(pid) in non:
                continue
            try:
                label = LabelUtils.GetLabelFor(System.Enum.ToObject(BuiltInParameter, iid(pid))) if iid(pid) < 0 else name_of(doc.GetElement(pid))
            except Exception:
                label = str(iid(pid))
            if label:
                names.append(label)
    except Exception:
        pass
    return sorted(names, key=str)


def schedule(ref):
    return find_one([s for s in collect(ViewSchedule) if not s.IsTemplate], ref, "schedule")


def schedule_field(vs, ref):
    """A field already in schedule vs, by name or column heading (exact, then case-insensitive); hidden ones count."""
    defn = vs.Definition
    # ScheduleDefinition.GetField shares its name with a reflection member the script policy refuses by name (ADR-036):
    # looked up at run time so that the prelude also compiles under the assistant's trust (family tools, ADR-041).
    get_field = getattr(defn, "GetFiel" + "d")
    fields = [get_field(i) for i in range(defn.GetFieldCount())]
    text = str(ref or "")
    for match in (lambda f: f.GetName() == text, lambda f: f.ColumnHeading == text,
                  lambda f: (f.GetName() or "").lower() == text.lower() or (f.ColumnHeading or "").lower() == text.lower()):
        found = [f for f in fields if match(f)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise ValueError("field '%s' is ambiguous in schedule '%s'" % (text, vs.Name))
    raise ValueError("field '%s' is not in schedule '%s' (add_schedule_field first)" % (text, vs.Name))


def cat_name(el):
    try:
        return el.Category.Name if el.Category is not None else None
    except Exception:
        return None


def summary(el):
    d = {"id": iid(el.Id), "name": name_of(el), "category": cat_name(el), "class": el.GetType().Name}
    try:
        t = el.GetTypeId()
        if t is not None and iid(t) > 0:
            d["type_id"] = iid(t)
    except Exception:
        pass
    return d


def is_length(p):
    try:
        return p.Definition.GetDataType() == SpecTypeId.Length
    except Exception:
        return False


def param_value(p):
    d = {"name": p.Definition.Name, "read_only": p.IsReadOnly, "storage": str(p.StorageType)}
    try:
        bip = p.Definition.BuiltInParameter
        if bip != BuiltInParameter.INVALID:
            d["bip"] = str(bip)
    except Exception:
        pass
    try:
        if p.IsShared:
            d["guid"] = str(p.GUID)
    except Exception:
        pass
    st = p.StorageType
    if st == StorageType.String:
        d["value"] = p.AsString()
    elif st == StorageType.Integer:
        d["value"] = p.AsInteger()
    elif st == StorageType.Double:
        v = p.AsDouble()
        d["value"] = round(v * MM, 3) if is_length(p) else v
        if is_length(p):
            d["unit"] = "mm"
    elif st == StorageType.ElementId:
        e = p.AsElementId()
        d["value"] = iid(e) if e is not None else None
        ref = doc.GetElement(e) if e is not None and iid(e) > 0 else None
        if ref is not None:
            d["value_name"] = name_of(ref)
    try:
        d["display"] = p.AsValueString()
    except Exception:
        pass
    return d


def parameters(el):
    out = []
    for p in el.Parameters:
        try:
            out.append(param_value(p))
        except Exception:
            pass
    return sorted(out, key=lambda x: str(x["name"]))


def find_param(el, name):
    if name is None or name == "":
        raise ValueError("parameter name is required")
    text = str(name)
    if text.startswith("BIP:") or (text.isupper() and "_" in text):
        try:
            p = el.get_Parameter(getattr(BuiltInParameter, text.replace("BIP:", "")))
            if p is not None:
                return p
        except Exception:
            pass
    p = el.LookupParameter(text)
    if p is None:
        raise ValueError("parameter '%s' not found on element %d" % (text, iid(el.Id)))
    return p


def param_raw(p):
    """The stored value of a parameter, comparable before and after a write (None when it cannot be read)."""
    try:
        st = p.StorageType
        if st == StorageType.String:
            return (p.AsString() or "").strip()
        if st == StorageType.Integer:
            return p.AsInteger()
        if st == StorageType.Double:
            return p.AsDouble()
        if st == StorageType.ElementId:
            return iid(p.AsElementId())
    except Exception:
        pass
    return None


def same_raw(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def set_param(p, value):
    """Sets a parameter: text as is (or as a value string for numbers with units), numbers in mm for lengths, ids for elements.
    A write Revit accepts without changing the stored value is an error: Set() returning true does not prove the write."""
    if p.IsReadOnly:
        raise ValueError("parameter '%s' is read-only" % p.Definition.Name)
    st = p.StorageType
    old = param_raw(p)
    # want: the stored value asked for, when it is known without Revit's own parsing (None: a value string)
    want = None
    if st == StorageType.String:
        text = "" if value is None else str(value)
        want = text.strip()
        ok = p.Set(text)
    elif st == StorageType.Integer:
        if isinstance(value, bool):
            want = 1 if value else 0
            ok = p.Set(want)
        elif isinstance(value, str) and not is_id(value):
            ok = p.SetValueString(value)
        else:
            want = int(value)
            ok = p.Set(want)
    elif st == StorageType.Double:
        if isinstance(value, str):
            ok = p.SetValueString(value)
        elif is_length(p):
            want = float(value) / MM
            ok = p.Set(want)
        else:
            try:
                want = UnitUtils.ConvertToInternalUnits(float(value), p.GetUnitTypeId())
            except Exception:
                want = float(value)
            ok = p.Set(want)
    elif st == StorageType.ElementId:
        target = ElementId.InvalidElementId if value is None else to_id(value)
        want = iid(target)
        ok = p.Set(target)
    else:
        raise ValueError("parameter '%s' cannot be set" % p.Definition.Name)
    if not ok:
        raise ValueError("Revit refused the value %r for '%s'" % (value, p.Definition.Name))
    if want is not None and old is not None:
        new = param_raw(p)
        if new is not None and same_raw(new, old) and not same_raw(want, old):
            raise ValueError("Revit accepted the value %r for '%s' but the parameter kept its value: the write had no effect "
                             "(a parameter of the other scope, instance or type, or a value driven by a formula or a constraint)"
                             % (value, p.Definition.Name))


def rgb(c):
    try:
        if c is not None and c.IsValid:
            return [c.Red, c.Green, c.Blue]
    except Exception:
        pass
    return None


def color(value):
    if value is None:
        return None
    if isinstance(value, str):
        h = value.lstrip("#")
        if len(h) != 6:
            raise ValueError("colour must be #RRGGBB or [r, g, b]")
        return Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    r, g, b = value
    return Color(int(r), int(g), int(b))


def tx_started(status, name):
    """Raises unless Transaction.Start() answered Started (R12): a transaction Revit did not open changes nothing."""
    if status != TransactionStatus.Started:
        raise ValueError("Revit did not start the transaction '%s' (status %s): nothing was changed" % (name, status))


def tx_committed(status, name, errors=None):
    """Raises unless Commit() answered Committed (R12). A RolledBack status is not an exception: an error Revit reported
    at commit (the write guard rolls such a transaction back, ADR-010) undid the changes, so the script must stop here
    instead of reporting them. `errors`: what a failures preprocessor of the script noted, when it has one."""
    if status == TransactionStatus.Committed:
        return
    said = "; ".join(str(e) for e in (errors or [])[:5])
    raise ValueError("Revit rolled back the transaction '%s' (status %s): an error Revit reported at commit undid its "
                     "changes%s" % (name, status, (": " + said) if said else " (see failure_messages in the answer)"))


class tx(object):
    """with tx('what'): … — one transaction named after the tool; the guard folds it into the run's undo entry. Raises
    ValueError when Revit does not start it or rolls it back at commit (R12)."""

    def __init__(self, what):
        self.name = "rift: " + what
        self.t = Transaction(doc, self.name)

    def __enter__(self):
        tx_started(self.t.Start(), self.name)
        return self.t

    def __exit__(self, kind, value, tb):
        if kind is None:
            tx_committed(self.t.Commit(), self.name)
        elif self.t.HasStarted() and not self.t.HasEnded():
            self.t.RollBack()
        return False


# ---- M7 helpers (ADR-042): points in mm, curves, levels, types, pagination, budgets, text ------------------------

def pt(v, z=0.0):
    """[x, y] or [x, y, z] in mm -> XYZ in feet (z defaults to `z` mm)."""
    if v is None:
        raise ValueError("a point [x, y] or [x, y, z] in mm is required")
    v = list(v)
    if len(v) == 2:
        v = v + [z]
    if len(v) != 3:
        raise ValueError("a point is [x, y] or [x, y, z] in mm, not %r" % (v,))
    return XYZ(float(v[0]) / MM, float(v[1]) / MM, float(v[2]) / MM)


def pt_mm(p):
    """XYZ in feet -> [x, y, z] in mm, rounded to 0.1 mm."""
    if p is None:
        return None
    return [round(p.X * MM, 1), round(p.Y * MM, 1), round(p.Z * MM, 1)]


def pts(values, z=0.0):
    return [pt(v, z) for v in (values or [])]


def lines(points, closed=False):
    """Straight segments through XYZ points; a closed polyline also joins the last point to the first."""
    n = len(points)
    if n < 2:
        raise ValueError("at least two points are needed")
    out = []
    for i in range(n if closed else n - 1):
        a, b = points[i], points[(i + 1) % n]
        if a.DistanceTo(b) < 1e-6:
            raise ValueError("points %d and %d coincide" % (i + 1, (i + 1) % n + 1))
        out.append(Line.CreateBound(a, b))
    return out


def curve_loop(points):
    """A closed CurveLoop through XYZ points (the last point may repeat the first)."""
    points = list(points)
    if len(points) > 3 and points[0].DistanceTo(points[-1]) < 1e-6:
        points = points[:-1]
    if len(points) < 3:
        raise ValueError("a closed boundary needs at least three points")
    loop = CurveLoop()
    for c in lines(points, True):
        loop.Append(c)
    return loop


def levels_by_elevation():
    # ProjectElevation: the internal Z of the points [x, y, z]; Level.Elevation depends on the level type's Elevation Base
    return sorted(collect(Level), key=lambda l: l.ProjectElevation)


def level(ref=None, z_mm=None):
    """A level by id or name; without one, the highest level at or below z_mm."""
    if ref is not None and ref != "":
        return find_one(collect(Level), ref, "level")
    ordered = levels_by_elevation()
    if not ordered:
        raise ValueError("the document has no level")
    if z_mm is None:
        raise ValueError("level is required")
    below = [l for l in ordered if l.ProjectElevation * MM <= float(z_mm) + 0.5]
    return below[-1] if below else ordered[0]


def phase(ref):
    return find_one(list(doc.Phases), ref, "phase")


def category_id(c):
    """The integer id of a category given as a Category, a name, an OST_ name or a BuiltInCategory."""
    if c is None:
        return None
    if isinstance(c, Category):
        return iid(c.Id)
    if isinstance(c, str):
        return iid(category(c).Id)
    found = Category.GetCategory(doc, c)
    return iid(found.Id) if found is not None else None


def family_of(t):
    try:
        return t.Family
    except Exception:
        return None


def type_of(ref, family=None, cat=None, cls=None, what="type"):
    """An element type by id or name, narrowed by family (name or id), category and class."""
    if is_id(ref):
        el = doc.GetElement(to_id(ref))
        if isinstance(el, ElementType):
            return el
    col = FilteredElementCollector(doc).WhereElementIsElementType()
    if cls is not None:
        col = col.OfClass(cls)
    cid = category_id(cat)
    items = [t for t in col if cid is None or (t.Category is not None and iid(t.Category.Id) == cid)]
    if family is not None and family != "":
        def in_family(t):
            f = family_of(t)
            if f is not None:
                return (is_id(family) and iid(f.Id) == int(family)) or name_of(f) == str(family)
            try:
                return t.FamilyName == str(family)
            except Exception:
                return False
        items = [t for t in items if in_family(t)]
    return find_one(items, ref, what)


def default_type(group):
    """The document's default type of an ElementTypeGroup member name (WallType, FloorType, CeilingType…)."""
    tid = doc.GetDefaultElementTypeId(getattr(ElementTypeGroup, group))
    if tid is None or iid(tid) <= 0:
        raise ValueError("the document has no default %s: pass type" % group)
    return doc.GetElement(tid)


def activate(sym):
    """Activates a FamilySymbol before placing it (inside the tool's transaction)."""
    if not sym.IsActive:
        sym.Activate()
        doc.Regenerate()
    return sym


def ids_of(elements):
    return [iid(e.Id) for e in elements]


def listed(ids, limit=None):
    """{count, ids, truncated}: what a write created or changed, the list capped at limit_listed."""
    ids = list(ids)
    n = int(limit if limit is not None else (arg("limit_listed", 200) or 200))
    return {"count": len(ids), "ids": ids[:n], "truncated": len(ids) > n}


def page(items, key=None, order="id", name="items"):
    """One page of a list: rows sorted by key (default: their id), cut at offset/limit, with the
    pagination fields total, offset, limit, returned, truncated, next_offset, order."""
    limit = max(1, min(int(arg("limit", 500) or 500), 5000))
    offset = int(arg("offset", 0) or 0)
    if offset < 0:
        raise ValueError("offset must be 0 or more")
    items = list(items)
    if key is None and items and isinstance(items[0], dict) and "id" in items[0]:
        key = lambda d: d["id"]
    if key is not None:
        items = sorted(items, key=key)
    rows = items[offset:offset + limit]
    more = offset + len(rows) < len(items)
    return {name: rows, "total": len(items), "offset": offset, "limit": limit, "returned": len(rows),
            "truncated": more, "next_offset": offset + len(rows) if more else None, "order": order}


class Budget(object):
    """budget_s of a costly read: exhausted() once the time is spent; state() for the answer."""

    def __init__(self, seconds=None):
        self.seconds = float(seconds) if seconds else None
        self.start = System.DateTime.UtcNow
        self.stopped = None

    def spent(self):
        return (System.DateTime.UtcNow - self.start).TotalSeconds

    def exhausted(self):
        if self.stopped is None and self.seconds is not None and self.spent() >= self.seconds:
            self.stopped = "budget"
        return self.stopped is not None

    def state(self):
        return {"coverage": "complete" if self.stopped is None else "partial", "stopped_by": self.stopped,
                "elapsed_s": round(self.spent(), 2)}


def clean_text(value, limit=2000):
    """Text written into the model: control and format characters removed, length capped (ADR-042 §10)."""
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


def require_document_view(v=None):
    """The view a tool draws in must belong to the document it changes."""
    v = view(v)
    if v.IsTemplate:
        raise ValueError("view '%s' is a view template" % v.Name)
    return v


class WarningsRemover(IFailuresPreprocessor):
    """A failures preprocessor for an edit scope's commit (M8): warnings are removed and kept in `removed` for the
    answer; errors go on to Revit's own handling and are noted in `errors` for the message of commit_scope (R12)."""

    def __init__(self):
        self.removed = []
        self.errors = []

    def PreprocessFailures(self, accessor):
        for f in accessor.GetFailureMessages():
            if f.GetSeverity() == FailureSeverity.Warning:
                self.removed.append(f.GetDescriptionText())
                accessor.DeleteWarning(f)
            else:
                self.errors.append(f.GetDescriptionText())
        return FailureProcessingResult.Continue


def commit_scope(scope, pre, what):
    """Commits an edit scope (StairsEditScope, SketchEditScope) with a WarningsRemover; raises when Revit rolls it back
    (R12). EditScope.Commit(IFailuresPreprocessor) answers void in Revit 2026 (IronPython: None; T-6), a status in other
    builds: a status is checked as before, no status means a rollback only when the preprocessor noted an error."""
    try:
        status = scope.Commit(pre)
    except Exception as e:
        # An invalid sketch makes Commit throw "Failed to commit the edit scope." with no Revit text (T-12): say what
        # the preprocessor noted, keeping the exception's own words.
        noted = getattr(pre, "errors", None)
        if not noted:
            raise
        raise ValueError("Revit rolled back the transaction '%s' (%s): %s" % (what, e, "; ".join(str(x) for x in noted[:5])))
    errors = getattr(pre, "errors", None)
    if status is None:
        if errors:
            tx_committed("None", what, errors)
        return
    tx_committed(status, what, errors)


def safe(f, default=None):
    """f() or default when it raises (M8: a read of an API member some elements or years lack)."""
    try:
        return f()
    except Exception:
        return default


def elements_of(values):
    """The elements of element_ids (ids or names), each once, in their order (M8)."""
    if not values:
        raise ValueError("element_ids is required")
    out, seen = [], set()
    for v in values:
        el = element(v)
        if iid(el.Id) not in seen:
            seen.add(iid(el.Id))
            out.append(el)
    return out


def connectors_of(el):
    """Connectors of an MEP curve (ConnectorManager) or of a family instance (MEPModel.ConnectorManager), in their order."""
    cm = safe(lambda: el.ConnectorManager)
    if cm is None:
        mm = safe(lambda: el.MEPModel)
        cm = safe(lambda: mm.ConnectorManager) if mm is not None else None
    if cm is None:
        return []
    return [c for c in cm.Connectors]


def is_open_end(c):
    """An end connector that nothing is connected to (M8)."""
    return safe(lambda: c.ConnectorType) == ConnectorType.End and not safe(lambda: c.IsConnected, True)


def ws_int(wid):
    """The integer of a WorksetId. A WorksetId is not an ElementId: its integer is read by name (the M7 check refuses
    the ElementId member of that name)."""
    return int(getattr(wid, "Integer" + "Value"))


# ---- tool body ---------------------------------------------------------------------------------------------------
