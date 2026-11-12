# rift-tool: read
# The properties of objects given by handle: class, layer, colour, linetype, lineweight, extents, the space and layout
# they are drawn in, and the geometry of their class (points, radius, angles in degrees, text, attributes, measurement).
# inputs: handles
found = []
missing = []
for value in list(arg("handles", required=True))[:500]:
    try:
        oid = by_handle(str(value).strip().upper())
    except ValueError:
        missing.append(str(value))
        continue
    obj = get(oid)
    row = {"handle": hexh(obj), "class": dxf(obj)}
    if isinstance(obj, Entity):
        row["layer"] = obj.Layer
        row["color"] = color_of(obj.Color)
        row["linetype"] = obj.Linetype
        row["lineweight"] = str(obj.LineWeight)
        row["extents"] = extents(obj)
        try:
            owner = get(obj.BlockId)
            row["space"] = ("model" if owner.Name.upper() == BlockTableRecord.ModelSpace.upper() else "paper") if owner.IsLayout else "block"
            row["layout"] = ("Model" if row["space"] == "model" else layout_name(owner)) if owner.IsLayout else owner.Name
        except Exception:
            pass
    if isinstance(obj, Line):
        row.update({"start": xyz(obj.StartPoint), "end": xyz(obj.EndPoint), "length": round(obj.Length, 6),
                    "angle": round(math.degrees(obj.Angle), 6)})
    elif isinstance(obj, Arc):
        row.update({"center": xyz(obj.Center), "radius": round(obj.Radius, 6), "start_angle": round(math.degrees(obj.StartAngle), 6),
                    "end_angle": round(math.degrees(obj.EndAngle), 6), "length": round(obj.Length, 6)})
    elif isinstance(obj, Circle):
        row.update({"center": xyz(obj.Center), "radius": round(obj.Radius, 6)})
    elif isinstance(obj, Polyline):
        row.update({"closed": obj.Closed, "elevation": round(obj.Elevation, 6), "length": round(obj.Length, 6),
                    "vertices": [[round(obj.GetPoint2dAt(i).X, 6), round(obj.GetPoint2dAt(i).Y, 6), round(obj.GetBulgeAt(i), 6)]
                                 for i in range(min(obj.NumberOfVertices, 1000))],
                    "vertex_count": obj.NumberOfVertices})
    elif isinstance(obj, DBText):
        row.update({"position": xyz(obj.Position), "text": obj.TextString, "height": round(obj.Height, 6),
                    "rotation": round(math.degrees(obj.Rotation), 6), "style": obj.TextStyleName})
    elif isinstance(obj, MText):
        row.update({"location": xyz(obj.Location), "text": obj.Text, "contents": obj.Contents, "height": round(obj.TextHeight, 6),
                    "width": round(obj.Width, 6), "rotation": round(math.degrees(obj.Rotation), 6), "style": obj.TextStyleName})
    elif isinstance(obj, BlockReference):
        row.update({"block": block_name(obj), "position": xyz(obj.Position), "rotation": round(math.degrees(obj.Rotation), 6),
                    "scale": [round(obj.ScaleFactors.X, 6), round(obj.ScaleFactors.Y, 6), round(obj.ScaleFactors.Z, 6)],
                    "attributes": attributes(obj)})
    elif isinstance(obj, Dimension):
        row.update({"measurement": round(obj.Measurement, 6), "text_override": obj.DimensionText, "style": obj.DimensionStyleName})
    elif isinstance(obj, Hatch):
        try:
            area = round(obj.Area, 6)
        except Exception:
            area = None
        row.update({"pattern": obj.PatternName, "area": area, "loops": obj.NumberOfLoops, "associative": obj.Associative})
    elif isinstance(obj, LayerTableRecord):
        row.update({"name": obj.Name, "frozen": obj.IsFrozen, "locked": obj.IsLocked, "on": not obj.IsOff})
    elif isinstance(obj, SymbolTableRecord):
        row["name"] = obj.Name
    found.append(row)
result = {"objects": found, "missing": missing}
