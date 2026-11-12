# rift-tool: read
# Stairs with their levels, risers, treads, runs, landings and railings, paged (M8 modelling). inputs: level (base level
# id or name), include_runs=true, limit, offset
from Autodesk.Revit.DB.Architecture import Stairs, StairsRun

level_ref = arg("level")
only = level(level_ref) if level_ref else None
include_runs = bool(arg("include_runs", True))


def level_param(el, bip):
    p = el.get_Parameter(bip)
    if p is None:
        return None
    lid = p.AsElementId()
    return name_of(doc.GetElement(lid)) if lid is not None and iid(lid) > 0 else None


rows = []
for s in FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Stairs).WhereElementIsNotElementType():
    if not isinstance(s, Stairs):
        continue
    base_name = level_param(s, BuiltInParameter.STAIRS_BASE_LEVEL_PARAM)
    if only is not None and base_name != name_of(only):
        continue
    d = {"id": iid(s.Id), "type": name_of(doc.GetElement(s.GetTypeId())), "base_level": base_name,
         "top_level": level_param(s, BuiltInParameter.STAIRS_TOP_LEVEL_PARAM),
         "by_component": Stairs.IsByComponent(doc, s.Id)}
    if d["by_component"]:
        d.update({"height_mm": round(s.Height * MM, 1), "base_elevation_mm": round(s.BaseElevation * MM, 1),
                  "risers": s.ActualRisersNumber, "desired_risers": s.DesiredRisersNumber,
                  "treads": s.ActualTreadsNumber, "riser_height_mm": round(s.ActualRiserHeight * MM, 1),
                  "tread_depth_mm": round(s.ActualTreadDepth * MM, 1),
                  "multistory": iid(s.MultistoryStairsId) if iid(s.MultistoryStairsId) > 0 else None})
        landings = [iid(i) for i in s.GetStairsLandings()]
        d["landings"] = landings
        d["railings"] = [iid(i) for i in s.GetAssociatedRailings()]
        if include_runs:
            runs = []
            for rid in s.GetStairsRuns():
                r = doc.GetElement(rid)
                if not isinstance(r, StairsRun):
                    continue
                path = r.GetStairsPath()
                ends = [c for c in path] if path is not None else []
                runs.append({"id": iid(r.Id), "risers": r.ActualRisersNumber, "treads": r.ActualTreadsNumber,
                             "width_mm": round(r.ActualRunWidth * MM, 1),
                             "relative_base_mm": round(r.BaseElevation * MM, 1),
                             "relative_top_mm": round(r.TopElevation * MM, 1), "style": str(r.StairsRunStyle),
                             "path_start_mm": pt_mm(ends[0].GetEndPoint(0)) if ends else None,
                             "path_end_mm": pt_mm(ends[-1].GetEndPoint(1)) if ends else None})
            d["runs"] = runs
        else:
            d["runs"] = [iid(i) for i in s.GetStairsRuns()]
    rows.append(d)

result = page(rows, order="id", name="stairs")
