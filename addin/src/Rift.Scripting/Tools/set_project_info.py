# rift-tool: write
# Set the Project Information fields and other Project Information parameters, with before and after (rvt-mcp's
# set_project_info). inputs: fields {name, number, client, address, status, issue_date, author, building_name,
# organization_name, organization_description}, parameters [{parameter, value}]
fields = arg("fields") or {}
extra = arg("parameters") or []
if not isinstance(fields, dict):
    raise ValueError("fields is an object {name, number, client, ...}")
if not isinstance(extra, list):
    raise ValueError("parameters is a list [{parameter, value}]")

# ProjectInfo properties (they write the built-in PROJECT_* parameters, not a homonym found by LookupParameter).
FIELDS = {"name": "Name", "number": "Number", "client": "ClientName", "address": "Address", "status": "Status",
          "issue_date": "IssueDate", "author": "Author", "building_name": "BuildingName",
          "organization_name": "OrganizationName", "organization_description": "OrganizationDescription"}

pi = doc.ProjectInformation
if pi is None or doc.IsFamilyDocument:
    raise ValueError("this document has no Project Information (a family document?): open a project")

field_plans = []
for key in sorted(fields):
    if key not in FIELDS:
        raise ValueError("unknown field '%s' (known: %s); other parameters go in 'parameters'" % (key, ", ".join(sorted(FIELDS))))
    value = fields[key]
    text = "" if value is None else clean_text(value, 2000)
    field_plans.append((key, FIELDS[key], getattr(pi, FIELDS[key]), text))

param_plans = []
for item in extra:
    if not isinstance(item, dict) or not item.get("parameter"):
        raise ValueError("each parameters item is {parameter, value}, not %r" % (item,))
    p = find_param(pi, item["parameter"])
    if p.IsReadOnly:
        raise ValueError("parameter '%s' of Project Information is read-only" % p.Definition.Name)
    value = item.get("value")
    if isinstance(value, str):
        value = clean_text(value, 2000)
    param_plans.append((str(item["parameter"]), p, param_value(p), value))

if not field_plans and not param_plans:
    raise ValueError("nothing to change: pass fields or parameters")

with tx("set_project_info"):
    for key, prop, before, text in field_plans:
        setattr(pi, prop, text)
    for ref, p, before, value in param_plans:
        set_param(p, value)

changes = []
for key, prop, before, text in field_plans:
    changes.append({"field": key, "before": before, "after": getattr(pi, prop)})
for ref, p, before, value in param_plans:
    now = param_value(p)
    changes.append({"parameter": p.Definition.Name, "before": before.get("value"), "after": now.get("value"),
                    "display_after": now.get("display")})
result = {"id": iid(pi.Id), "changes": changes, "changed": sum(1 for c in changes if c["before"] != c["after"])}
