# rift-tool: write
# Moves, rotates, scales, copies or mirrors objects given by handle, in the plane of the drawing (drawing units, angles
# in degrees counter-clockwise). move and copy take a vector; rotate a base point and an angle; scale a base point and
# a factor; mirror a line of two points and keeps the originals unless erase_source is true. Objects on locked layers
# are refused. One undo entry when kept; copies and mirrored objects are listed by handle.
# inputs: operation, handles, vector, base_point, angle, factor, line, erase_source
from Autodesk.AutoCAD.Geometry import Plane
operation = arg("operation", required=True)
if operation not in ("move", "copy", "rotate", "scale", "mirror"):
    raise ValueError("operation must be move, copy, rotate, scale or mirror")
ids = handles_arg("handles")
if operation in ("move", "copy"):
    v = pt(arg("vector", required=True), "vector")
    matrix = Matrix3d.Displacement(Vector3d(v.X, v.Y, v.Z))
elif operation == "rotate":
    matrix = Matrix3d.Rotation(radians(arg("angle", required=True)), Vector3d.ZAxis, pt(arg("base_point", required=True), "base_point"))
elif operation == "scale":
    matrix = Matrix3d.Scaling(num(arg("factor", required=True), "factor", True), pt(arg("base_point", required=True), "base_point"))
else:
    a, b = pts(arg("line", required=True), "line", 2)[:2]
    d = a.GetVectorTo(b)
    if d.Length == 0:
        raise ValueError("line needs two different points")
    matrix = Matrix3d.Mirroring(Plane(a, Vector3d(d.Y, -d.X, 0.0)))
erase_source = bool(arg("erase_source", False))
targets = [writable(oid) for oid in ids]

changed = []
created = []
for ent in targets:
    if operation in ("copy", "mirror") and not (operation == "mirror" and erase_source):
        twin = ent.GetTransformedCopy(matrix)
        owner = get(ent.BlockId, WRITE)
        owner.AppendEntity(twin)
        tx().AddNewlyCreatedDBObject(twin, True)
        created.append(hexh(twin))
    else:
        ent.TransformBy(matrix)
        changed.append(hexh(ent))
result = {"operation": operation, "changed": capped(changed), "created": capped(created)}
