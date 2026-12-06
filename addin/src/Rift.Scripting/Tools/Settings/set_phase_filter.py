# rift-tool: write
# Create a phase filter or change what it shows for each phase status (M8, ADR-043). Revit's API cannot create a phase
# (Manage > Phases) and does not expose the phase graphic overrides; list_phases reads phases and filters.
# inputs: name, create=true, new=by_category|overridden|not_displayed, existing, demolished, temporary
SHOW = {"by_category": PhaseStatusPresentation.ShowByCategory, "overridden": PhaseStatusPresentation.ShowOverriden,
        "not_displayed": PhaseStatusPresentation.DontShow}
STATUS = (("new", ElementOnPhaseStatus.New), ("existing", ElementOnPhaseStatus.Existing),
          ("demolished", ElementOnPhaseStatus.Demolished), ("temporary", ElementOnPhaseStatus.Temporary))
name = clean_text(arg("name", required=True), 250).strip()
create = bool(arg("create", True))
wanted = {}
for key, status in STATUS:
    value = arg(key)
    if value is not None:
        if value not in SHOW:
            raise ValueError("%s is by_category, overridden or not_displayed, not %r" % (key, value))
        wanted[key] = (status, SHOW[value])
pf = None
for f in collect(PhaseFilter):
    if f.Name == name:
        pf = f
if pf is None and not create:
    raise ValueError("phase filter '%s' does not exist (pass create true)" % name)
if pf is not None and not wanted:
    raise ValueError("nothing to change: pass new, existing, demolished or temporary")
with tx("set_phase_filter"):
    created = pf is None
    if created:
        pf = PhaseFilter.Create(doc, name)
    for key, (status, show) in wanted.items():
        pf.SetPhaseStatusPresentation(status, show)
result = {"id": iid(pf.Id), "name": pf.Name, "created": created,
          "presentation": dict((k, str(pf.GetPhaseStatusPresentation(s))) for k, s in STATUS)}
