# rift-tool: write
# Change a material's identity (built-in parameters, not the UI language's names) and graphics: shading colour,
# transparency, shininess, smoothness, surface and cut patterns with their colours, render appearance for shading.
# Only the keys given change; before/after returned (rvt-mcp's set_material_identity + set_material_appearance).
# inputs: material, identity {description, class, comments, manufacturer, model, cost, url, keywords, mark}, color,
# transparency, shininess, smoothness, surface_pattern / cut_pattern {foreground, background, foreground_color,
# background_color}, use_render_appearance
IDENTITY = {"description": ("ALL_MODEL_DESCRIPTION",), "comments": ("ALL_MODEL_INSTANCE_COMMENTS", "ALL_MODEL_TYPE_COMMENTS"),
            "manufacturer": ("ALL_MODEL_MANUFACTURER",), "model": ("ALL_MODEL_MODEL",), "cost": ("ALL_MODEL_COST",),
            "url": ("ALL_MODEL_URL",), "keywords": ("MATERIAL_KEYWORDS", "MATERIAL_PARAM_KEYWORDS"), "mark": ("ALL_MODEL_MARK",)}
# to check in Revit: the built-in parameters that carry a material's Comments and Keywords (first one found is used)
PATTERN_KEYS = ("foreground", "background", "foreground_color", "background_color")

m = find_one(collect(Material), arg("material", required=True), "material")


def bip_param(names):
    for n in names:
        bip = getattr(BuiltInParameter, n, None)
        if bip is None:
            continue
        p = m.get_Parameter(bip)
        if p is not None:
            return p
    return None


ops = []  # (key, read(), write())
identity = arg("identity")
if identity is not None:
    if not isinstance(identity, dict) or not identity:
        raise ValueError("identity is {description, class, comments, manufacturer, model, cost, url, keywords, mark}")
    for key in sorted(identity):
        value = identity[key]
        if key == "class":
            text = clean_text(value, 200) or ""
            ops.append(("identity.class", lambda: m.MaterialClass, (lambda t: lambda: setattr(m, "MaterialClass", t))(text)))
            continue
        if key not in IDENTITY:
            raise ValueError("identity key '%s' unknown (%s)" % (key, ", ".join(sorted(list(IDENTITY) + ["class"]))))
        p = bip_param(IDENTITY[key])
        if p is None:
            raise ValueError("material '%s' has no %s parameter" % (m.Name, key))
        if p.IsReadOnly:
            raise ValueError("the %s parameter of material '%s' is read-only" % (key, m.Name))
        if p.StorageType == StorageType.String:
            value = clean_text(value, 2000) or ""
        elif key == "cost":
            try:
                value = float(value)
            except Exception:
                raise ValueError("identity.cost must be a number")
        ops.append(("identity." + key, (lambda q: lambda: param_value(q).get("value"))(p),
                    (lambda q, v: lambda: set_param(q, v))(p, value)))

c = color(arg("color"))
if c is not None:
    ops.append(("color", lambda: rgb(m.Color), lambda: setattr(m, "Color", c)))
for key, prop, hi in (("transparency", "Transparency", 100), ("shininess", "Shininess", 128), ("smoothness", "Smoothness", 100)):
    if arg(key) is not None:
        val = int(arg(key))
        if val < 0 or val > hi:
            raise ValueError("%s must be between 0 and %d" % (key, hi))
        ops.append((key, (lambda pr: lambda: getattr(m, pr))(prop), (lambda pr, v: lambda: setattr(m, pr, v))(prop, val)))

patterns = list(collect(FillPatternElement))


def fill_pattern(ref, cut):
    if ref is None:
        return None
    if str(ref).lower() in ("none", "<none>", ""):
        return ElementId.InvalidElementId
    items = patterns
    if cut:
        items = [p for p in patterns if p.GetFillPattern().Target == FillPatternTarget.Drafting]
    return find_one(items, ref, "drafting fill pattern" if cut else "fill pattern").Id


for arg_key, prefix, cut in (("surface_pattern", "Surface", False), ("cut_pattern", "Cut", True)):
    spec = arg(arg_key)
    if spec is None:
        continue
    if not isinstance(spec, dict) or not spec:
        raise ValueError("%s is {foreground, background, foreground_color, background_color}" % arg_key)
    bad = [k for k in spec if k not in PATTERN_KEYS]
    if bad:
        raise ValueError("%s: unknown keys %s (%s)" % (arg_key, ", ".join(sorted(bad)), ", ".join(PATTERN_KEYS)))
    for layer in ("foreground", "background"):
        if layer in spec:
            pid = fill_pattern(spec[layer], cut)
            prop = "%s%sPatternId" % (prefix, layer.capitalize())
            ops.append(("%s.%s" % (arg_key, layer), (lambda pr: lambda: name_of(doc.GetElement(getattr(m, pr))) if iid(getattr(m, pr)) > 0 else None)(prop),
                        (lambda pr, v: lambda: setattr(m, pr, v))(prop, pid)))
        if layer + "_color" in spec:
            col = color(spec[layer + "_color"])
            prop = "%s%sPatternColor" % (prefix, layer.capitalize())
            ops.append(("%s.%s_color" % (arg_key, layer), (lambda pr: lambda: rgb(getattr(m, pr)))(prop),
                        (lambda pr, v: lambda: setattr(m, pr, v))(prop, col)))

if arg("use_render_appearance") is not None:
    flag = bool(arg("use_render_appearance"))
    ops.append(("use_render_appearance", lambda: bool(m.UseRenderAppearanceForShading),
                lambda: setattr(m, "UseRenderAppearanceForShading", flag)))
if not ops:
    raise ValueError("nothing to change: pass identity, color, transparency, shininess, smoothness, surface_pattern, "
                     "cut_pattern or use_render_appearance")

before = dict((key, read()) for key, read, _ in ops)
with tx("set_material_properties"):
    for key, _, write in ops:
        try:
            write()
        except Exception as e:
            if isinstance(e, ValueError):
                raise e
            raise ValueError("material '%s': Revit refused %s (%s)" % (m.Name, key, e))

changes = []
for key, read, _ in ops:
    changes.append({"property": key, "before": before[key], "after": read()})
result = {"id": iid(m.Id), "name": m.Name, "changes": changes}
