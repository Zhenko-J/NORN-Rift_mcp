# rift-tool: read
# Revit links, CAD links and CAD imports with their instances, state, path, workset and position (rvt-mcp's
# list_linked_models and list_linked_cad). inputs: kind=all|revit|cad, link (one type or instance: detail), limit, offset
kind = str(arg("kind", "all") or "all")
if kind not in ("all", "revit", "cad"):
    raise ValueError("kind must be all, revit or cad, not '%s'" % kind)
link_ref = arg("link")

rvt_types = list(collect(RevitLinkType))
rvt_instances = list(collect(RevitLinkInstance))
cad_types = list(collect(CADLinkType))
cad_instances = list(collect(ImportInstance))

only_type = None
if link_ref is not None and link_ref != "":
    candidates = rvt_types + cad_types + rvt_instances + cad_instances
    found = find_one(candidates, link_ref, "link")
    if isinstance(found, (RevitLinkInstance, ImportInstance)):
        only_type = iid(found.GetTypeId())
    else:
        only_type = iid(found.Id)
detail = only_type is not None


def status_of(t):
    try:
        return str(t.GetLinkedFileStatus())
    except Exception:
        pass
    try:
        if t.IsExternalFileReference():
            return str(t.GetExternalFileReference().GetLinkedFileStatus())
    except Exception:
        pass
    return None


def path_of(t):
    try:
        if not t.IsExternalFileReference():
            return None, None
        ref = t.GetExternalFileReference()
        try:
            text = ModelPathUtils.ConvertModelPathToUserVisiblePath(ref.GetAbsolutePath())
        except Exception:
            text = ModelPathUtils.ConvertModelPathToUserVisiblePath(ref.GetPath())
        return text, str(ref.PathType)
    except Exception:
        return None, None


def workset_name(el):
    if not doc.IsWorkshared:
        return None
    try:
        ws = doc.GetWorksetTable().GetWorkset(el.WorksetId)
        return ws.Name if ws is not None else None
    except Exception:
        return None


def position(inst):
    try:
        tr = inst.GetTotalTransform()
        return {"origin_mm": pt_mm(tr.Origin),
                "rotation_deg": round(math.degrees(math.atan2(tr.BasisX.Y, tr.BasisX.X)), 4)}
    except Exception:
        return {"origin_mm": None, "rotation_deg": None}


def revit_instance_row(inst):
    d = {"id": iid(inst.Id), "name": name_of(inst), "workset": workset_name(inst)}
    d.update(position(inst))
    ldoc = None
    try:
        ldoc = inst.GetLinkDocument()
    except Exception:
        pass
    d["loaded"] = ldoc is not None
    if detail and ldoc is not None:
        d["link_document"] = ldoc.Title
        try:
            d["link_location"] = ldoc.ActiveProjectLocation.Name
        except Exception:
            pass
        try:
            tr = inst.GetTransform()
            d["instance_origin_mm"] = pt_mm(tr.Origin)
        except Exception:
            pass
    return d


def cad_instance_row(inst):
    d = {"id": iid(inst.Id), "name": name_of(inst), "linked": bool(inst.IsLinked), "workset": workset_name(inst)}
    d.update(position(inst))
    try:
        d["view_specific"] = bool(inst.ViewSpecific)
        if inst.ViewSpecific:
            owner = doc.GetElement(inst.OwnerViewId)
            d["owner_view"] = {"id": iid(inst.OwnerViewId), "name": name_of(owner) if owner is not None else None}
    except Exception:
        pass
    return d


MAX_INSTANCES = 100
rows = []
if kind in ("all", "revit") or detail:
    for t in rvt_types:
        if only_type is not None and iid(t.Id) != only_type:
            continue
        mine = sorted([i for i in rvt_instances if iid(i.GetTypeId()) == iid(t.Id)], key=lambda i: iid(i.Id))
        path, path_type = path_of(t)
        d = {"id": iid(t.Id), "name": name_of(t), "kind": "revit", "linked": True, "status": status_of(t),
             "path": path, "path_type": path_type, "instance_count": len(mine),
             "instances": [revit_instance_row(i) for i in mine[:MAX_INSTANCES]],
             "instances_truncated": len(mine) > MAX_INSTANCES}
        try:
            d["attachment"] = str(t.AttachmentType)
        except Exception:
            pass
        try:
            d["nested"] = bool(t.IsNestedLink)
        except Exception:
            pass
        rows.append(d)
if kind in ("all", "cad") or detail:
    for t in cad_types:
        if only_type is not None and iid(t.Id) != only_type:
            continue
        mine = sorted([i for i in cad_instances if iid(i.GetTypeId()) == iid(t.Id)], key=lambda i: iid(i.Id))
        path, path_type = path_of(t)
        linked = path is not None or any(i.IsLinked for i in mine)
        d = {"id": iid(t.Id), "name": name_of(t), "kind": "cad", "linked": linked,
             "status": status_of(t) if linked else "Imported", "path": path, "path_type": path_type,
             "instance_count": len(mine), "instances": [cad_instance_row(i) for i in mine[:MAX_INSTANCES]],
             "instances_truncated": len(mine) > MAX_INSTANCES}
        rows.append(d)
result = page(rows, key=lambda r: (r["kind"], str(r["name"] or "").lower(), r["id"]), order="kind, name, id",
              name="links")
