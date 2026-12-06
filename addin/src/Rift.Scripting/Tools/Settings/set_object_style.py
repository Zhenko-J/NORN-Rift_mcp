# rift-tool: write
# Object Styles (M8, ADR-043): line weights (projection and cut), colour, line patterns and material of categories and
# subcategories, and new subcategories. Only the keys given change.
# inputs: items [{category ("Walls", "OST_Walls" or "Doors: Frame/Mullion"), create_subcategory (name, under that
# category), projection_weight, cut_weight (1-16), color, projection_pattern, cut_pattern (name or "Solid"), material}]
items = arg("items", required=True)


def pattern_id(ref):
    if str(ref).lower() == "solid":
        return LinePatternElement.GetSolidPatternId()
    return find_one(collect(LinePatternElement), ref, "line pattern").Id


plans = []
for item in items:
    if not isinstance(item, dict) or not item.get("category"):
        raise ValueError("each item is {category, ...}, not %r" % (item,))
    c = category_or_sub(item["category"])
    sub = clean_text(item.get("create_subcategory"), 250).strip() if item.get("create_subcategory") else None
    if sub:
        if c.Parent is not None:
            raise ValueError("a subcategory is created under a category, not under '%s'" % category_label(c))
        if not c.CanAddSubcategory:
            raise ValueError("category '%s' cannot have a new subcategory" % c.Name)
        if any(s.Name == sub for s in c.SubCategories):
            raise ValueError("'%s' already has a subcategory '%s'" % (c.Name, sub))
    for k in ("projection_weight", "cut_weight"):
        if item.get(k) is not None and not (1 <= int(item[k]) <= 16):
            raise ValueError("%s is a line weight number from 1 to 16" % k)
    plan = {"category": c, "sub": sub, "projection_weight": item.get("projection_weight"),
            "cut_weight": item.get("cut_weight"), "color": color(item.get("color")),
            "projection_pattern": pattern_id(item["projection_pattern"]) if item.get("projection_pattern") else None,
            "cut_pattern": pattern_id(item["cut_pattern"]) if item.get("cut_pattern") else None,
            "material": find_one(collect(Material), item["material"], "material") if item.get("material") else None}
    if plan["cut_weight"] is not None and not c.IsCuttable and not sub:
        raise ValueError("category '%s' is not cut: it has no cut line weight" % category_label(c))
    plans.append(plan)

done = []
with tx("set_object_style"):
    for p in plans:
        c = p["category"]
        if p["sub"]:
            c = doc.Settings.Categories.NewSubcategory(c, p["sub"])
        if p["projection_weight"] is not None:
            c.SetLineWeight(int(p["projection_weight"]), GraphicsStyleType.Projection)
        if p["cut_weight"] is not None:
            c.SetLineWeight(int(p["cut_weight"]), GraphicsStyleType.Cut)
        if p["color"] is not None:
            c.LineColor = p["color"]
        if p["projection_pattern"] is not None:
            c.SetLinePatternId(p["projection_pattern"], GraphicsStyleType.Projection)
        if p["cut_pattern"] is not None:
            c.SetLinePatternId(p["cut_pattern"], GraphicsStyleType.Cut)
        if p["material"] is not None:
            c.Material = p["material"]
        done.append({"id": iid(c.Id), "style": category_label(c), "created": bool(p["sub"]),
                     "projection_weight": c.GetLineWeight(GraphicsStyleType.Projection),
                     "cut_weight": c.GetLineWeight(GraphicsStyleType.Cut), "color": rgb(c.LineColor),
                     "material": c.Material.Name if c.Material is not None else None})
result = {"styles": done}
