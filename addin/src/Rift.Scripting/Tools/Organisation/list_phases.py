# rift-tool: read
# The phases of the document in their sequence order, with the views set to each, and the phase filters with what
# each shows per element status (rvt-mcp's list_phases). inputs: none
view_counts = {}
for v in views(False):
    try:
        p = v.get_Parameter(BuiltInParameter.VIEW_PHASE)
        if p is not None and p.AsElementId() is not None and iid(p.AsElementId()) > 0:
            key = iid(p.AsElementId())
            view_counts[key] = view_counts.get(key, 0) + 1
    except Exception:
        pass

phases = []
sequence = 0
for ph in doc.Phases:
    sequence += 1
    phases.append({"id": iid(ph.Id), "name": ph.Name, "sequence": sequence, "view_count": view_counts.get(iid(ph.Id), 0)})

STATUSES = ("New", "Existing", "Demolished", "Temporary")
filters = []
for pf in collect(PhaseFilter):
    shows = {}
    for s in STATUSES:
        try:
            shows[s.lower()] = str(pf.GetPhaseStatusPresentation(getattr(ElementOnPhaseStatus, s)))
        except Exception:
            shows[s.lower()] = None
    filters.append({"id": iid(pf.Id), "name": pf.Name, "presentation": shows})
filters.sort(key=lambda d: ((d["name"] or "").lower(), d["id"]))
result = {"phases": phases, "total": len(phases), "phase_filters": filters}
