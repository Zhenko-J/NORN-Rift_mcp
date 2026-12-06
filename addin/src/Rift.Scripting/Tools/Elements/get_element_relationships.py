# rift-tool: read
# What an element is tied to: host and hosted elements, group, assembly, owner view, design option, nested families,
# joins, dependents, tags, dimensions, schedules, links, workset, phases (rvt-mcp's get_element_relationships).
# inputs: element_ids, relations (default: all), limit=100 (ids kept per relation; also the page of elements)
RELATIONS = ("host", "hosted", "group", "assembly", "owner_view", "design_option", "nested", "joined", "dependents",
             "tags", "dimensions", "schedules", "links", "workset", "phase")
wanted = arg("relations") or list(RELATIONS)
for r in wanted:
    if r not in RELATIONS:
        raise ValueError("relation '%s' unknown (%s)" % (r, ", ".join(RELATIONS)))
cap = max(1, min(int(arg("limit", 100) or 100), 5000))
targets = [element(i) for i in arg("element_ids", required=True)]


def ids_entry(ids):
    ids = sorted(set(ids))
    return {"count": len(ids), "ids": ids[:cap], "truncated": len(ids) > cap}


def ref(el):
    if el is None:
        return None
    return {"id": iid(el.Id), "name": name_of(el), "category": cat_name(el)}


_index = {}


def hosted_index():
    """host id -> ids of family instances it hosts."""
    if "hosted" not in _index:
        idx = {}
        for fi in collect(FamilyInstance):
            try:
                h = fi.Host
            except Exception:
                h = None
            if h is not None:
                idx.setdefault(iid(h.Id), []).append(iid(fi.Id))
        _index["hosted"] = idx
    return _index["hosted"]


def tag_index():
    """tagged element id -> tag ids (element tags, room, area and space tags)."""
    if "tags" not in _index:
        idx = {}
        for t in collect(IndependentTag):
            try:
                for lid in t.GetTaggedLocalElementIds():
                    idx.setdefault(iid(lid), []).append(iid(t.Id))
            except Exception:
                pass
        for t in collect(SpatialElementTag):
            target = None
            for attr in ("Room", "Area", "Space"):
                try:
                    target = getattr(t, attr)
                except Exception:
                    target = None
                if target is not None:
                    break
            if target is not None:
                idx.setdefault(iid(target.Id), []).append(iid(t.Id))
        _index["tags"] = idx
    return _index["tags"]


def dimension_index():
    if "dims" not in _index:
        idx = {}
        for d in collect(Dimension):
            try:
                for r in d.References:
                    idx.setdefault(iid(r.ElementId), set()).add(iid(d.Id))
            except Exception:
                pass
        _index["dims"] = idx
    return _index["dims"]


def schedules_of(el):
    out = []
    cid = iid(el.Category.Id) if el.Category is not None else None
    for vs in collect(ViewSchedule):
        try:
            if vs.IsTemplate or vs.IsTitleblockRevisionSchedule:
                continue
            sc = iid(vs.Definition.CategoryId)
            if sc > 0 and sc != cid:
                continue
            if any(iid(x) == iid(el.Id) for x in FilteredElementCollector(doc, vs.Id).WhereElementIsNotElementType().ToElementIds()):
                out.append(iid(vs.Id))
        except Exception:
            pass
    return out


def relations_of(el):
    rel = {}
    eid = iid(el.Id)
    if "host" in wanted:
        h = None
        try:
            h = el.Host
        except Exception:
            h = None
        rel["host"] = ref(h)
    if "hosted" in wanted:
        ids = list(hosted_index().get(eid, []))
        if isinstance(el, HostObject):
            try:
                ids += [iid(x) for x in el.FindInserts(True, False, True, True)]
            except Exception:
                pass
        rel["hosted"] = ids_entry(ids)
    if "group" in wanted:
        g = doc.GetElement(el.GroupId) if iid(el.GroupId) > 0 else None
        d = {"group": ref(g), "group_type": name_of(g.GroupType) if g is not None else None}
        if isinstance(el, Group):
            d["members"] = ids_entry([iid(x) for x in el.GetMemberIds()])
        rel["group"] = d
    if "assembly" in wanted:
        a = doc.GetElement(el.AssemblyInstanceId) if iid(el.AssemblyInstanceId) > 0 else None
        d = {"assembly": ref(a)}
        if isinstance(el, AssemblyInstance):
            d["members"] = ids_entry([iid(x) for x in el.GetMemberIds()])
        rel["assembly"] = d
    if "owner_view" in wanted:
        ov = doc.GetElement(el.OwnerViewId) if iid(el.OwnerViewId) > 0 else None
        rel["owner_view"] = {"id": iid(ov.Id), "name": ov.Name, "view_type": str(ov.ViewType)} if ov is not None else None
    if "design_option" in wanted:
        try:
            do = el.DesignOption
        except Exception:
            do = None
        rel["design_option"] = {"id": iid(do.Id), "name": do.Name, "primary": bool(do.IsPrimary)} if do is not None else None
    if "nested" in wanted:
        d = {"parent": None, "children": ids_entry([])}
        if isinstance(el, FamilyInstance):
            try:
                d["parent"] = ref(el.SuperComponent)
            except Exception:
                pass
            try:
                d["children"] = ids_entry([iid(x) for x in el.GetSubComponentIds()])
            except Exception:
                pass
        rel["nested"] = d
    if "joined" in wanted:
        ids = []
        try:
            ids += [iid(x) for x in JoinGeometryUtils.GetJoinedElements(doc, el)]
        except Exception:
            pass
        ends = []
        if isinstance(el, Wall):
            try:
                lc = el.Location
                for end in (0, 1):
                    for other in lc.get_ElementsAtJoin(end):
                        if iid(other.Id) != eid:
                            ends.append(iid(other.Id))
            except Exception:
                pass
        rel["joined"] = {"geometry": ids_entry(ids), "wall_ends": ids_entry(ends)}
    if "dependents" in wanted:
        try:
            deps = [doc.GetElement(x) for x in el.GetDependentElements(None) if iid(x) != eid]
        except Exception:
            deps = []
        by_cat = {}
        for d in deps:
            if d is not None:
                k = cat_name(d) or d.GetType().Name
                by_cat[k] = by_cat.get(k, 0) + 1
        e = ids_entry([iid(d.Id) for d in deps if d is not None])
        e["by_category"] = by_cat
        rel["dependents"] = e
    if "tags" in wanted:
        rel["tags"] = ids_entry(tag_index().get(eid, []))
    if "dimensions" in wanted:
        rel["dimensions"] = ids_entry(list(dimension_index().get(eid, set())))
    if "schedules" in wanted:
        rel["schedules"] = ids_entry(schedules_of(el))
    if "links" in wanted:
        d = None
        if isinstance(el, RevitLinkInstance):
            lt = doc.GetElement(el.GetTypeId())
            ld = el.GetLinkDocument()
            d = {"kind": "revit_link", "type": ref(lt), "loaded": ld is not None, "title": ld.Title if ld is not None else None}
        elif isinstance(el, RevitLinkType):
            d = {"kind": "revit_link_type", "instances": ids_entry([iid(x.Id) for x in collect(RevitLinkInstance) if iid(x.GetTypeId()) == eid])}
        elif isinstance(el, ImportInstance):
            d = {"kind": "cad", "linked": bool(el.IsLinked), "type": ref(doc.GetElement(el.GetTypeId()))}
        rel["links"] = d
    if "workset" in wanted:
        if doc.IsWorkshared:
            try:
                ws = doc.GetWorksetTable().GetWorkset(el.WorksetId)
                p = el.get_Parameter(BuiltInParameter.ELEM_PARTITION_PARAM)
                rel["workset"] = {"id": p.AsInteger() if p is not None else None, "name": ws.Name, "kind": str(ws.Kind)}
            except Exception:
                rel["workset"] = None
        else:
            rel["workset"] = {"note": "the document is not workshared"}
    if "phase" in wanted:
        d = None
        try:
            if el.HasPhases():
                cp = doc.GetElement(el.CreatedPhaseId) if iid(el.CreatedPhaseId) > 0 else None
                dp = doc.GetElement(el.DemolishedPhaseId) if iid(el.DemolishedPhaseId) > 0 else None
                d = {"created": ref(cp), "demolished": ref(dp)}
        except Exception:
            d = None
        rel["phase"] = d
    return rel


out = []
for k, el in enumerate(targets):
    report_progress(int(100 * k / max(1, len(targets))), "relations of %d" % iid(el.Id))
    d = summary(el)
    d["relations"] = relations_of(el)
    out.append(d)
result = page(out, key=lambda d: d["id"], order="id", name="elements")
result.update({"relations": list(wanted), "ids_per_relation": cap})
