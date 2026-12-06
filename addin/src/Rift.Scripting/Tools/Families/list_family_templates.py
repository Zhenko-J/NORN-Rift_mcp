# rift-tool: read
# The family templates (.rft) installed with Revit, under its family template folder and every language subfolder.
# inputs: language (part of the subfolder name, e.g. 'French'), category (part of the template name, e.g. 'Furniture')
import rift_family as F

root = doc.Application.FamilyTemplatePath
items = F.templates(doc.Application, arg("language"), arg("category"))
result = {"folder": root, "count": len(items), "templates": items}
