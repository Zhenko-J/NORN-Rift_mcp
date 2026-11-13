# rift-tool: write
# Layers: create them, rename them, or set their properties (colour, linetype, lineweight, on/off, frozen, locked,
# plottable, description). Every item is checked before anything changes; one undo entry when kept. Layer 0 cannot be
# renamed; the current layer cannot be frozen or turned off. Removing an unused layer is acad_purge.
# inputs: operation, items[{name, new_name?, color?, linetype?, lineweight?, on?, frozen?, locked?, plottable?, description?}]
operation = arg("operation", required=True)
if operation not in ("create", "rename", "set"):
    raise ValueError("operation must be create, rename or set")
items = list(arg("items", required=True))
if len(items) > 500:
    raise ValueError("at most 500 layers at a time")
table = layer_table()
current = db.Clayer
PROPS = ("color", "linetype", "lineweight", "on", "frozen", "locked", "plottable", "description")
plans = []
names = set()
for i, item in enumerate(items):
    name = str(item.get("name") or "").strip()
    if not name:
        raise ValueError("items[%d].name is required" % i)
    if name.upper() in names:
        raise ValueError("layer %s is named twice" % name)
    names.add(name.upper())
    plan = {"name": name}
    if operation == "rename":
        new = str(item.get("new_name") or "").strip()
        if not new:
            raise ValueError("items[%d].new_name is required to rename" % i)
        try:
            SymbolUtilityServices.ValidateSymbolName(new, False)
        except Exception:
            raise ValueError("%r is not a valid layer name" % new)
        if not table.Has(name):
            raise ValueError("no layer named %r" % name)
        if name == "0":
            raise ValueError("layer 0 cannot be renamed")
        if table.Has(new) and new.upper() != name.upper():
            raise ValueError("a layer named %r exists already" % new)
        plan["new_name"] = clean_text(new, 255)
    else:
        if operation == "create":
            try:
                SymbolUtilityServices.ValidateSymbolName(name, False)
            except Exception:
                raise ValueError("%r is not a valid layer name" % name)
            if table.Has(name):
                raise ValueError("a layer named %r exists already" % name)
        elif not table.Has(name):
            raise ValueError("no layer named %r" % name)
        if "color" in item and item["color"] is not None:
            plan["color"] = color_from(item["color"], "items[%d].color" % i)
        if item.get("linetype"):
            plan["linetype"] = linetype_id(item["linetype"])
        if "lineweight" in item and item["lineweight"] is not None:
            plan["lineweight"] = lineweight_from(item["lineweight"], "items[%d].lineweight" % i)
        for flag in ("on", "frozen", "locked", "plottable"):
            if flag in item and item[flag] is not None:
                plan[flag] = bool(item[flag])
        if item.get("description") is not None:
            plan["description"] = clean_text(item["description"], 255)
        if operation == "set" and not any(k in plan for k in PROPS):
            raise ValueError("items[%d] sets nothing: give at least one of %s" % (i, ", ".join(PROPS)))
        if operation == "set" and table[name] == current and (plan.get("frozen") or plan.get("on") is False):
            raise ValueError("layer %s is the current layer: it cannot be frozen or turned off" % name)
    plans.append(plan)

done = []
if operation == "create":
    table = get(db.LayerTableId, WRITE)
for plan in plans:
    if operation == "create":
        rec = LayerTableRecord()
        rec.Name = clean_text(plan["name"], 255)
        table.Add(rec)
        tx().AddNewlyCreatedDBObject(rec, True)
    else:
        rec = get(table[plan["name"]], WRITE)
    if operation == "rename":
        rec.Name = plan["new_name"]
    else:
        if "color" in plan:
            rec.Color = plan["color"]
        if "linetype" in plan:
            rec.LinetypeObjectId = plan["linetype"]
        if "lineweight" in plan:
            rec.LineWeight = plan["lineweight"]
        if "on" in plan:
            rec.IsOff = not plan["on"]
        if "frozen" in plan:
            rec.IsFrozen = plan["frozen"]
        if "locked" in plan:
            rec.IsLocked = plan["locked"]
        if "plottable" in plan:
            rec.IsPlottable = plan["plottable"]
        if "description" in plan:
            rec.Description = plan["description"]
    done.append({"name": rec.Name, "handle": hexh(rec)})
result = {"operation": operation, "layers": done, "count": len(done)}
