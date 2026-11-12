# rift-tool: write
# Create the panel schedule view of an electrical panel (PanelScheduleView.CreateInstanceView), from a panel schedule
# template or Revit's default one (M8; get_panel_schedule reads it). inputs: panel, template, name
from Autodesk.Revit.DB.Electrical import PanelScheduleTemplate, PanelScheduleView


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


panels = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_ElectricalEquipment).WhereElementIsNotElementType()
panel = find_one(panels, arg("panel", required=True), "electrical panel")
template = find_one(collect(PanelScheduleTemplate), arg("template"), "panel schedule template") if arg("template") else None
name = clean_text(arg("name"), 255) if arg("name") else None
if name is not None:
    taken = [v for v in collect(PanelScheduleView) if v.Name == name]
    if taken:
        raise ValueError("a panel schedule named '%s' exists already (id %d)" % (name, iid(taken[0].Id)))
existing = [iid(v.Id) for v in collect(PanelScheduleView)
            if not safe(lambda: v.IsTemplate, False) and safe(lambda: iid(v.GetPanel())) == iid(panel.Id)]
warnings = []
if existing:
    warnings.append("panel '%s' already has panel schedule view(s) %s" % (name_of(panel), existing))
with tx("create_panel_schedule"):
    try:
        if template is not None:
            psv = PanelScheduleView.CreateInstanceView(doc, template.Id, panel.Id)
        else:
            psv = PanelScheduleView.CreateInstanceView(doc, panel.Id)
    except Exception as e:
        raise ValueError("Revit could not create the panel schedule of '%s': %s (a template must match the panel's "
                         "type: branch panel, switchboard or data panel)" % (name_of(panel), getattr(e, "Message", e)))
    if psv is None:
        raise ValueError("Revit created no panel schedule for '%s'" % name_of(panel))
    if name is not None:
        psv.Name = name
    view_name = psv.Name
    shown = safe(lambda: iid(psv.GetPanel()))
result = {"id": iid(psv.Id), "name": view_name, "panel": {"id": iid(panel.Id), "name": name_of(panel)},
          "panel_shown": shown, "template": {"id": iid(template.Id), "name": name_of(template)} if template else None,
          "warnings": warnings}
