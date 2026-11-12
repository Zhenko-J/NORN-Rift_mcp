# rift-tool: write
# Layouts: create one (it takes the drawing's default page setup), rename one, or add a viewport to one — a rectangle
# centred on a paper point with a width and a height in paper units, showing the model around view_center (model
# coordinates, plan view) at scale (paper units per model unit, e.g. 0.01 for 1:100 in mm). The active layout does not
# change. Removing a layout is not offered. One undo entry when kept.
# inputs: operation, name, new_name, layout, center, width, height, view_center, scale, layer
operation = arg("operation", required=True)
if operation not in ("create", "rename", "add_viewport"):
    raise ValueError("operation must be create, rename or add_viewport")
name = str(arg("name") or "").strip()
new_name = arg("new_name")
layout = arg("layout")
center = arg("center")
width = arg("width")
height = arg("height")
view_center = arg("view_center")
scale = arg("scale", 1.0)
layer = arg("layer")
manager = LayoutManager.Current
if operation in ("create", "rename"):
    if not name:
        raise ValueError("name is required to create or rename a layout")
    new = clean_text(new_name or "", 255).strip() if operation == "rename" else clean_text(name, 255)
    if operation == "rename" and not new:
        raise ValueError("new_name is required to rename")
    try:
        SymbolUtilityServices.ValidateSymbolName(new, False)
    except Exception:
        raise ValueError("%r is not a valid layout name" % new)
    if new.upper() == "MODEL" or (operation == "rename" and name.upper() == "MODEL"):
        raise ValueError("the Model layout cannot be created or renamed")
    if operation == "rename" and not manager.LayoutExists(name):
        raise ValueError("no layout named %r (acad_list_layouts gives them)" % name)
    if manager.LayoutExists(new) and new.upper() != name.upper():
        raise ValueError("a layout named %r exists already" % new)
    if operation == "create":
        lid = manager.CreateLayout(new)
        result = {"operation": operation, "layout": new, "handle": hexh(lid)}
    else:
        manager.RenameLayout(name, new)
        result = {"operation": operation, "layout": new, "was": name}
else:
    if not layout or center is None or width is None or height is None:
        raise ValueError("add_viewport needs layout, center, width and height")
    layout = str(layout)
    center = pt(center, "center")
    width = num(width, "width", True)
    height = num(height, "height", True)
    view = pt(view_center or [0, 0], "view_center")
    scale = num(scale, "scale", True)
    paper = space_record("paper", layout)
    vp = Viewport()
    vp.CenterPoint = center
    vp.Width = width
    vp.Height = height
    handle = append(paper, vp, layer)
    vp.ViewCenter = Point2d(view.X, view.Y)
    vp.CustomScale = scale
    vp.On = True
    result = {"operation": operation, "layout": layout, "handle": handle, "scale": scale,
              "shows": {"center": [view.X, view.Y], "width": width / scale, "height": height / scale}}
