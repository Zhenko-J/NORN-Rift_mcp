# rift-tool: write
# Duplicate views: plain, with detailing, or as dependent views, several copies each, named from a pattern; legends and
# drafting views are duplicated too (Revit's API cannot create an empty legend: duplicate an existing one)
# (View.Duplicate) (M8, ADR-043). inputs: views, option=duplicate, copies=1, name_pattern="{name} - {n}"
MAX_TOTAL = 200
OPTIONS = {"duplicate": ViewDuplicateOption.Duplicate, "with_detailing": ViewDuplicateOption.WithDetailing,
           "as_dependent": ViewDuplicateOption.AsDependent}

sources = []
for r in arg("views", required=True):
    vv = view(r)
    if vv.IsTemplate:
        raise ValueError("'%s' is a view template: use duplicate_view_template" % vv.Name)
    if isinstance(vv, ViewSheet):
        raise ValueError("'%s' is a sheet: use duplicate_sheet" % vv.Name)
    sources.append(vv)
opt_name = str(arg("option", "duplicate") or "duplicate")
if opt_name not in OPTIONS:
    raise ValueError("option must be duplicate, with_detailing or as_dependent, not '%s'" % opt_name)
opt = OPTIONS[opt_name]
copies = int(arg("copies", 1) or 1)
if copies < 1 or copies * len(sources) > MAX_TOTAL:
    raise ValueError("copies x views must be between 1 and %d" % MAX_TOTAL)
pattern = clean_text(arg("name_pattern") or "{name} - {n}", 200)
if "{n}" not in pattern and copies * len(sources) > 1:
    raise ValueError("name_pattern needs {n} when several views are made (names are unique)")
for vv in sources:
    if not vv.CanViewBeDuplicated(opt):
        raise ValueError("view '%s' (%s) cannot be duplicated %s" % (vv.Name, vv.ViewType, opt_name.replace("_", " ")))
taken = set((str(o.ViewType), o.Name) for o in views(False))
plan = []
for vv in sources:
    n = 0
    for _ in range(copies):
        n += 1
        name = pattern.replace("{name}", vv.Name).replace("{n}", str(n))
        while (str(vv.ViewType), name) in taken:
            n += 1
            if n > 10000:
                raise ValueError("no free name for a copy of '%s'" % vv.Name)
            name = pattern.replace("{name}", vv.Name).replace("{n}", str(n))
        taken.add((str(vv.ViewType), name))
        plan.append((vv, name))

made = []
with tx("duplicate_views"):
    for vv, name in plan:
        try:
            new_id = vv.Duplicate(opt)
            nv = doc.GetElement(new_id)
            nv.Name = name
        except Exception as e:
            raise ValueError("Revit refused to duplicate view '%s' as '%s': %s" % (vv.Name, name, e))
        made.append((vv, nv))

result = {"option": opt_name, "created": listed([iid(nv.Id) for _, nv in made]),
          "views": [{"source": vv.Name, "id": iid(nv.Id), "name": nv.Name, "view_type": str(nv.ViewType)}
                    for vv, nv in made[:200]]}
