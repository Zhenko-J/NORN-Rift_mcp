# rift-tool: write
# Colour fills: show a scheme in views for a category (or none), edit a scheme's entries (colour, fill pattern,
# visibility, caption, matched by value) or add entries, or place a colour fill legend in a view
# (View.SetColorFillSchemeId, ColorFillScheme.UpdateEntry/AddEntry, ColorFillLegend.Create) (M8, ADR-043).
# inputs: operation (set_scheme, set_entries, place_legend), views, category, scheme, entries, add_missing=false, at_mm
OPS = ("set_scheme", "set_entries", "place_legend")
MAX_ENTRIES = 1000

op = str(arg("operation", required=True))
if op not in OPS:
    raise ValueError("operation must be %s, not '%s'" % (", ".join(OPS), op))
schemes = list(collect(ColorFillScheme))


def scheme_of(ref, cat=None):
    items = [s for s in schemes if cat is None or iid(s.CategoryId) == iid(cat.Id)]
    return find_one(items, ref, "colour fill scheme")


def entry_value(e):
    st = e.StorageType
    if st == StorageType.String:
        return e.GetStringValue()
    if st == StorageType.Integer:
        return e.GetIntegerValue()
    if st == StorageType.Double:
        return e.GetDoubleValue()
    if st == StorageType.ElementId:
        return iid(e.GetElementIdValue())
    return None


def same(a, b):
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except Exception:
            return False
    return str(a) == str(b)


pattern_cache = {}


def pattern(ref):
    if "drafting" not in pattern_cache:
        pattern_cache["drafting"] = [p for p in collect(FillPatternElement)
                                     if p.GetFillPattern().Target == FillPatternTarget.Drafting]
    return find_one(pattern_cache["drafting"], ref, "drafting fill pattern")


plan = []
scheme = None
cat = category(arg("category")) if arg("category") else None
targets = []
if op == "set_scheme":
    if cat is None:
        raise ValueError("set_scheme needs category (Rooms, Areas, Spaces, Ducts, Pipes...)")
    sref = arg("scheme", required=True)
    scheme = None if sref == "none" else scheme_of(sref, cat)
    for r in arg("views", required=True):
        vv = view(r)
        if vv.IsTemplate:
            raise ValueError("'%s' is a view template" % vv.Name)
        if not any(iid(c) == iid(cat.Id) for c in vv.SupportedColorFillCategoryIds()):
            raise ValueError("view '%s' cannot show a colour fill for %s" % (vv.Name, cat.Name))
        if scheme is not None and not vv.CanApplyColorFillScheme(cat.Id, scheme.Id):
            raise ValueError("scheme '%s' cannot be applied to view '%s' (another area scheme, or the template controls it)"
                             % (name_of(scheme), vv.Name))
        targets.append(vv)
elif op == "set_entries":
    scheme = scheme_of(arg("scheme", required=True), cat)
    if scheme.IsByRange:
        raise ValueError("scheme '%s' is by range: edit range entries in Revit" % name_of(scheme))
    wanted = arg("entries", required=True)
    if len(wanted) > MAX_ENTRIES:
        raise ValueError("at most %d entries in one call" % MAX_ENTRIES)
    add_missing = bool(arg("add_missing", False))
    current = list(scheme.GetEntries())
    for w in wanted:
        if not isinstance(w, dict) or "value" not in w:
            raise ValueError("each entry is {value, color, fill_pattern, visible, caption}, not %r" % (w,))
        unknown = [k for k in w if k not in ("value", "color", "fill_pattern", "visible", "caption")]
        if unknown:
            raise ValueError("entry %r: unknown keys %s" % (w.get("value"), unknown))
        found = [e for e in current if same(entry_value(e), w["value"])]
        if found:
            e = found[0]
            new = False
        elif add_missing:
            if scheme.StorageType not in (StorageType.String, StorageType.Integer, StorageType.Double):
                raise ValueError("entries of scheme '%s' are element ids: Revit adds them from the model" % name_of(scheme))
            e = ColorFillSchemeEntry(scheme.StorageType)
            if scheme.StorageType == StorageType.String:
                e.SetStringValue(clean_text(w["value"], 500))
            elif scheme.StorageType == StorageType.Integer:
                e.SetIntegerValue(int(w["value"]))
            else:
                e.SetDoubleValue(float(w["value"]))
            new = True
        else:
            raise ValueError("value %r is not an entry of scheme '%s' (add_missing true to add it)" % (w["value"], name_of(scheme)))
        if w.get("color") is not None:
            e.Color = color(w["color"])
        if w.get("fill_pattern") is not None:
            e.FillPatternId = pattern(w["fill_pattern"]).Id
        if w.get("visible") is not None:
            e.IsVisible = bool(w["visible"])
        if w.get("caption") is not None:
            e.Caption = clean_text(w["caption"], 500)
        if not new and not scheme.CanUpdateEntry(e):
            raise ValueError("Revit cannot update the entry %r of scheme '%s'" % (w["value"], name_of(scheme)))
        plan.append((e, new, w["value"]))
else:
    if cat is None:
        raise ValueError("place_legend needs category")
    refs = arg("views", required=True)
    if len(refs) != 1:
        raise ValueError("place_legend places one legend in one view")
    vv = require_document_view(refs[0])
    sid = vv.GetColorFillSchemeId(cat.Id)
    if sid is None or iid(sid) <= 0:
        raise ValueError("view '%s' shows no colour scheme for %s: set_scheme first" % (vv.Name, cat.Name))
    at = arg("at_mm", required=True)
    at = list(at)
    origin = XYZ(float(at[0]) / MM, float(at[1]) / MM, 0.0) if abs(vv.ViewDirection.Z) > 0.999 else \
        vv.Origin.Add(vv.RightDirection.Multiply(float(at[0]) / MM)).Add(vv.UpDirection.Multiply(float(at[1]) / MM))
    targets.append(vv)

before = None
if op == "set_scheme":
    before = [{"view": vv.Name, "scheme_id": iid(vv.GetColorFillSchemeId(cat.Id))} for vv in targets]
legend = None
with tx("edit_color_fill"):
    try:
        if op == "set_scheme":
            for vv in targets:
                vv.SetColorFillSchemeId(cat.Id, scheme.Id if scheme is not None else ElementId.InvalidElementId)
        elif op == "set_entries":
            for e, new, _ in plan:
                if new:
                    scheme.AddEntry(e)
                else:
                    scheme.UpdateEntry(e)
        else:
            legend = ColorFillLegend.Create(doc, targets[0].Id, cat.Id, origin)
    except Exception as ex:
        raise ValueError("Revit refused %s: %s" % (op, ex))
    doc.Regenerate()

out = {"operation": op}
if op == "set_scheme":
    out["scheme"] = name_of(scheme) if scheme is not None else None
    out["category"] = cat.Name
    out["views"] = [{"view": b["view"], "before_scheme_id": b["scheme_id"],
                     "after_scheme_id": iid(vv.GetColorFillSchemeId(cat.Id))} for b, vv in zip(before, targets)]
elif op == "set_entries":
    out["scheme"] = name_of(scheme)
    out["updated"] = [str(val) for _, new, val in plan if not new][:500]
    out["added"] = [str(val) for _, new, val in plan if new][:500]
else:
    out["legend_id"] = iid(legend.Id)
    out["view"] = targets[0].Name
result = out
