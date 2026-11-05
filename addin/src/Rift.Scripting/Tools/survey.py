# rift-tool: read
# What a change would touch, grouped by relationship, before you make it (rvt-mcp's survey_change_impact). For each
# element: instances of a type, views using a view template, views and templates using a filter, the sheets a view is
# placed on, dependent elements, its group, elements hosted by it, elements using a material, tags and dimensions pointing
# to it, schedules listing it, elements joined to it. Each group says found | none | not_checked, with an exact count
# unless the time budget stopped it. inputs: element_ids [..], groups [..], max_per_group=100 (limit: former name), budget_s
CHEAP = ["instances_of_type", "views_using_template", "views_using_filter", "sheets", "dependents", "grouped"]
SCANS = ["hosted", "elements_using_material", "tagged_by", "dimensioned_by", "scheduled_in", "joined"]
ALL_GROUPS = CHEAP + SCANS
STEP = 500

ids_in = arg("element_ids", required=True)
legacy = inputs.get("limit") if inputs is not None else None  # former name of max_per_group (not a page size)
per_group = int(legacy if legacy is not None else (arg("max_per_group", 100) or 100))
if per_group < 0:
    raise ValueError("max_per_group must be 0 or more")
wanted = arg("groups") or ALL_GROUPS
unknown = [g for g in wanted if g not in ALL_GROUPS]
if unknown:
    raise ValueError("unknown group %s; groups: %s" % (", ".join(unknown), ", ".join(ALL_GROUPS)))
order = [g for g in ALL_GROUPS if g in wanted]
b = Budget(arg("budget_s", 20))

targets = []
seen_ids = set()
for i in ids_in:
    el = element(i)
    if iid(el.Id) not in seen_ids:
        seen_ids.add(iid(el.Id))
        targets.append(el)


def is_instance(el):
    return not isinstance(el, ElementType) and not isinstance(el, View) and not isinstance(el, Material) \
        and not isinstance(el, FilterElement)


def is_model(el):
    try:
        return is_instance(el) and el.Category is not None and str(el.Category.CategoryType) == "Model"
    except Exception:
        return False


APPLIES = {
    "instances_of_type": lambda el: isinstance(el, ElementType),
    "views_using_template": lambda el: isinstance(el, View) and el.IsTemplate,
    "views_using_filter": lambda el: isinstance(el, FilterElement),
    "sheets": lambda el: isinstance(el, View) and not el.IsTemplate and not isinstance(el, ViewSheet),
    "dependents": lambda el: True,
    "grouped": is_instance,
    "hosted": is_instance,
    "elements_using_material": lambda el: isinstance(el, Material),
    "tagged_by": is_instance,
    "dimensioned_by": is_instance,
    "scheduled_in": lambda el: is_instance(el) and el.Category is not None,
    "joined": is_model,
}

# state[target id][group] = {"count", "sample", "exact", "checked", "labels"}
state = {}
for el in targets:
    state[iid(el.Id)] = dict((g, {"count": 0, "sample": [], "exact": True, "checked": False})
                             for g in order if APPLIES[g](el))


def add(tid, g, value, label=None):
    s = state[tid][g]
    s["count"] += 1
    if len(s["sample"]) < per_group:
        s["sample"].append(value)
        if label is not None:
            s.setdefault("labels", []).append(label)


def done(g, tids=None):
    for tid in (tids if tids is not None else state.keys()):
        if g in state[tid]:
            state[tid][g]["checked"] = True


def cut(g, tids=None):
    """The budget stopped group g while it ran: what was counted is a lower bound."""
    for tid in (tids if tids is not None else state.keys()):
        if g in state[tid]:
            state[tid][g]["checked"] = state[tid][g]["count"] > 0
            state[tid][g]["exact"] = False


def concerned(g):
    return [tid for tid in state if g in state[tid]]


def scan(g, items, visit, label):
    """One pass over items for every target of group g, the budget checked every STEP items."""
    n = 0
    for x in items:
        n += 1
        if n % STEP == 0:
            if b.exhausted():
                cut(g)
                return
            report_progress(min(99, int(100.0 * order.index(g) / len(order))), "%s: %d %s read" % (g, n, label))
        try:
            visit(x)
        except Exception:
            pass
    done(g)


by_id = dict((iid(el.Id), el) for el in targets)
for gi, g in enumerate(order):
    tids = concerned(g)
    if not tids:
        continue
    if b.exhausted():
        break
    report_progress(int(100.0 * gi / len(order)), "survey: %s" % g)
    if g == "instances_of_type":
        for tid in tids:
            if b.exhausted():
                break
            t = by_id[tid]
            try:
                rule = ParameterFilterRuleFactory.CreateEqualsRule(ElementId(BuiltInParameter.ELEM_TYPE_PARAM), t.Id)
                found = FilteredElementCollector(doc).WhereElementIsNotElementType().WherePasses(ElementParameterFilter(rule)).ToElementIds()
                for x in found:
                    if iid(x) != tid:
                        add(tid, g, iid(x))
            except Exception:
                for x in FilteredElementCollector(doc).WhereElementIsNotElementType():
                    if iid(x.GetTypeId()) == tid:
                        add(tid, g, iid(x.Id))
            done(g, [tid])
    elif g == "views_using_template":
        want = set(tids)

        def visit(v):
            t = iid(v.ViewTemplateId)
            if t in want:
                add(t, g, iid(v.Id))
        scan(g, views(False), visit, "views")
    elif g == "views_using_filter":
        want = set(tids)

        def visit(v):
            for f in v.GetFilters():
                if iid(f) in want:
                    add(iid(f), g, iid(v.Id))
        scan(g, collect(View), visit, "views")
    elif g == "sheets":
        want = set(tids)

        def visit(vp):
            vid = iid(vp.ViewId) if isinstance(vp, Viewport) else iid(vp.ScheduleId)
            if vid in want:
                sh = doc.GetElement(vp.OwnerViewId if isinstance(vp, ScheduleSheetInstance) else vp.SheetId)
                if sh is not None:
                    add(vid, g, iid(sh.Id), getattr(sh, "SheetNumber", None))
        scan(g, list(collect(Viewport)) + list(collect(ScheduleSheetInstance)), visit, "viewports")
    elif g == "dependents":
        for tid in tids:
            if b.exhausted():
                break
            try:
                for x in by_id[tid].GetDependentElements(None):
                    if iid(x) != tid:
                        add(tid, g, iid(x))
            except Exception:
                pass
            done(g, [tid])
    elif g == "grouped":
        for tid in tids:
            el = by_id[tid]
            try:
                if iid(el.GroupId) > 0:
                    add(tid, g, iid(el.GroupId))
            except Exception:
                pass
            if isinstance(el, Group):
                try:
                    for x in el.GetMemberIds():
                        add(tid, g, iid(x))
                except Exception:
                    pass
            done(g, [tid])
    elif g == "hosted":
        want = set(tids)

        def visit(x):
            h = x.Host
            if h is not None and iid(h.Id) in want and iid(x.Id) != iid(h.Id):
                add(iid(h.Id), g, iid(x.Id))
        scan(g, collect(FamilyInstance), visit, "family instances")
    elif g == "elements_using_material":
        want = set(tids)

        def visit(x):
            for m in x.GetMaterialIds(False):
                if iid(m) in want:
                    add(iid(m), g, iid(x.Id))
        scan(g, FilteredElementCollector(doc).WhereElementIsNotElementType(), visit, "elements")
    elif g == "tagged_by":
        want = set(tids)

        def visit(t):
            hit = set()
            if isinstance(t, IndependentTag):
                try:
                    for x in t.GetTaggedLocalElementIds():
                        hit.add(iid(x))
                except Exception:
                    hit.add(iid(t.TaggedLocalElementId))
            elif isinstance(t, Architecture.RoomTag):
                hit.add(iid(t.TaggedLocalRoomId))
            elif isinstance(t, AreaTag):
                hit.add(iid(t.Area.Id))
            elif isinstance(t, Mechanical.SpaceTag):
                hit.add(iid(t.Space.Id))
            for h in hit & want:
                add(h, g, iid(t.Id))
        scan(g, list(collect(IndependentTag)) + list(collect(SpatialElementTag)), visit, "tags")
    elif g == "dimensioned_by":
        want = set(tids)

        def visit(dm):
            hit = set(iid(r.ElementId) for r in dm.References)
            for h in hit & want:
                add(h, g, iid(dm.Id))
        scan(g, collect(Dimension), visit, "dimensions")
    elif g == "scheduled_in":
        cats = {}
        for tid in tids:
            cats.setdefault(iid(by_id[tid].Category.Id), set()).add(tid)
        stopped = False
        for vs in collect(ViewSchedule):
            if b.exhausted():
                stopped = True
                break
            try:
                if vs.IsTemplate or vs.IsTitleblockRevisionSchedule or vs.IsInternalKeynoteSchedule:
                    continue
                cid = iid(vs.Definition.CategoryId)
                # a multi-category schedule (InvalidElementId) may list any target
                want = set().union(*cats.values()) if cid < 0 else cats.get(cid, set())
                if not want:
                    continue
                listed_ids = set(iid(x) for x in FilteredElementCollector(doc, vs.Id).ToElementIds())
                for tid in want & listed_ids:
                    add(tid, g, iid(vs.Id), vs.Name)
            except Exception:
                pass
        if stopped:
            cut(g)
        else:
            done(g)
    elif g == "joined":
        for tid in tids:
            if b.exhausted():
                break
            try:
                for x in JoinGeometryUtils.GetJoinedElements(doc, by_id[tid]):
                    add(tid, g, iid(x))
            except Exception:
                pass
            done(g, [tid])

out = []
not_checked = []
for el in targets:
    tid = iid(el.Id)
    d = summary(el)
    groups = {}
    touches = 0
    touches_exact = True
    for g in order:
        if g not in state[tid]:
            continue
        s = state[tid][g]
        if not s["checked"]:
            status = "not_checked"
            not_checked.append({"element_id": tid, "group": g})
            touches_exact = False
        else:
            status = "found" if s["count"] > 0 else "none"
        if not s["exact"]:
            touches_exact = False
        entry = {"status": status, "count": s["count"], "exact": s["exact"] and s["checked"], "sample": s["sample"]}
        if "labels" in s:
            entry["labels"] = s["labels"]
        groups[g] = entry
        touches += s["count"]
    d["groups"] = groups
    d["touches"] = touches
    d["touches_exact"] = touches_exact
    out.append(d)
st = b.state()
if not_checked or any(not e["exact"] for d in out for e in d["groups"].values() if e["status"] != "not_checked"):
    st["coverage"] = "partial"
result = {"targets": out, "coverage": st["coverage"], "stopped_by": st["stopped_by"], "elapsed_s": st["elapsed_s"],
          "groups_requested": order, "max_per_group": per_group, "not_checked": not_checked}
