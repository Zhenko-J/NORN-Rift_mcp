# rift-tool: write
# Duplicate a duct or piping system type, or set its abbreviation, line colour, material and calculation level
# (MEPSystemType; M8). With duplicate, the other arguments apply to the copy. inputs: system_type, operation
# (duplicate | set), new_name, abbreviation, line_color, material, calculation
from Autodesk.Revit.DB.Mechanical import MechanicalSystemType, SystemCalculationLevel
from Autodesk.Revit.DB.Plumbing import PipingSystemType

LEVELS = {"all": "All", "flow": "Flow", "volume": "Volume", "performance": "Performance", "none": "None"}


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


def state(t):
    m = safe(lambda: doc.GetElement(t.MaterialId))
    return {"id": iid(t.Id), "name": name_of(t), "classification": safe(lambda: str(t.SystemClassification)),
            "abbreviation": safe(lambda: t.Abbreviation), "line_color": rgb(safe(lambda: t.LineColor)),
            "material": name_of(m) if m is not None else None, "calculation": safe(lambda: str(t.CalculationLevel))}


types = list(collect(MechanicalSystemType)) + list(collect(PipingSystemType))
st = find_one(types, arg("system_type", required=True), "system type")
operation = arg("operation", required=True)
if operation not in ("duplicate", "set"):
    raise ValueError("operation must be duplicate or set")
new_name = clean_text(arg("new_name"), 255) if arg("new_name") else None
if operation == "duplicate":
    if not new_name:
        raise ValueError("duplicate needs new_name")
    if any(name_of(t) == new_name for t in types):
        raise ValueError("a system type named '%s' exists already" % new_name)
abbreviation = clean_text(arg("abbreviation"), 255) if arg("abbreviation") is not None else None
line_color = color(arg("line_color"))
material = find_one(collect(Material), arg("material"), "material") if arg("material") else None
calc = arg("calculation")
if calc is not None and calc not in LEVELS:
    raise ValueError("calculation must be one of %s" % ", ".join(sorted(LEVELS)))
if operation == "set" and abbreviation is None and line_color is None and material is None and calc is None:
    raise ValueError("set needs abbreviation, line_color, material or calculation")
before = state(st)
with tx("edit_mep_system_type"):
    target = st
    if operation == "duplicate":
        target = st.Duplicate(new_name)
    try:
        if abbreviation is not None:
            target.Abbreviation = abbreviation
        if line_color is not None:
            target.LineColor = line_color
        if material is not None:
            target.MaterialId = material.Id
        if calc is not None:
            target.CalculationLevel = getattr(SystemCalculationLevel, LEVELS[calc])
    except Exception as e:
        raise ValueError("Revit refused the change to system type '%s': %s" % (name_of(target), getattr(e, "Message", e)))
    after = state(target)
result = {"operation": operation, "source": before, "system_type": after, "created": operation == "duplicate"}
