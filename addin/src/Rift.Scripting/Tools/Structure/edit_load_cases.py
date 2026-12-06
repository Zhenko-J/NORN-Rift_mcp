# rift-tool: write
# Create a load nature (LoadNature.Create), a load case of a nature and category (LoadCase.Create), or a load
# combination of factored cases (LoadCombination.Create + SetComponents; M8). inputs: operation, name, nature,
# category=dead, factors [{case, factor}], combination_type=combination, state=ultimate
from Autodesk.Revit.DB.Structure import (LoadNature, LoadCase, LoadCaseCategory, LoadCombination, LoadCombinationType,
                                         LoadCombinationState, LoadComponent)

CATEGORIES = {"dead": "Dead", "live": "Live", "wind": "Wind", "snow": "Snow", "roof_live": "RoofLive",
              "accidental": "Accidental", "temperature": "Temperature", "seismic": "Seismic"}
STATES = {"ultimate": "Ultimate", "serviceability": "Serviceability", "accidental": "Accidental", "special": "Special"}

operation = arg("operation", required=True)
if operation not in ("create_nature", "create_case", "create_combination"):
    raise ValueError("operation must be create_nature, create_case or create_combination")
name = clean_text(arg("name", required=True), 255)
cls = {"create_nature": LoadNature, "create_case": LoadCase, "create_combination": LoadCombination}[operation]
if any(name_of(e) == name for e in collect(cls)):
    raise ValueError("a %s named '%s' exists already" % (operation.replace("create_", "load "), name))
nature = None
category = None
components = []
if operation == "create_case":
    nature = find_one(collect(LoadNature), arg("nature", required=True), "load nature")
    cat = str(arg("category", "dead") or "dead")
    if cat not in CATEGORIES:
        raise ValueError("category must be one of %s" % ", ".join(sorted(CATEGORIES)))
    category = getattr(LoadCaseCategory, CATEGORIES[cat])
if operation == "create_combination":
    pool = list(collect(LoadCase)) + list(collect(LoadCombination))
    for n, f in enumerate(arg("factors", required=True)):
        get = getattr(f, "get", None)
        if get is None or get("case") is None or get("factor") is None:
            raise ValueError("factors[%d] must be {case, factor}" % n)
        components.append((find_one(pool, get("case"), "load case or combination"), float(get("factor"))))
    ctype = {"combination": LoadCombinationType.Combination, "envelope": LoadCombinationType.Envelope}.get(
        str(arg("combination_type", "combination") or "combination"))
    if ctype is None:
        raise ValueError("combination_type must be combination or envelope")
    st = str(arg("state", "ultimate") or "ultimate")
    if st not in STATES:
        raise ValueError("state must be one of %s" % ", ".join(sorted(STATES)))
    # Accidental and Special are not in Revit 2025's LoadCombinationState: refused by name there.
    state = getattr(LoadCombinationState, STATES[st], None)
    if state is None:
        raise ValueError("state %s is not available in this Revit version" % st)
with tx("edit_load_cases"):
    try:
        if operation == "create_nature":
            made = LoadNature.Create(doc, name)
        elif operation == "create_case":
            made = LoadCase.Create(doc, name, nature.Id, category)
        else:
            made = LoadCombination.Create(doc, name, ctype, state)
            parts = List[LoadComponent]()
            for el, factor in components:
                parts.Add(LoadComponent(el.Id, factor))
            made.SetComponents(parts)
    except Exception as e:
        raise ValueError("Revit refused %s '%s': %s" % (operation, name, getattr(e, "Message", e)))
    doc.Regenerate()
    read_back = []
    if operation == "create_combination":
        read_back = [{"case": name_of(doc.GetElement(c.LoadCaseOrCombinationId)), "factor": c.Factor}
                     for c in made.GetComponents()]
result = {"id": iid(made.Id), "operation": operation, "name": name_of(made),
          "nature": name_of(nature) if nature is not None else None, "factors": read_back}
