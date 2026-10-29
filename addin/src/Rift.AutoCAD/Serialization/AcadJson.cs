// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Globalization;
using System.IO;
using System.Text.Json.Nodes;

using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.Colors;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

using Rift.Core.Json;

namespace Rift.AutoCAD.Serialization;

/// <summary>
/// AutoCAD objects a script may return, as JSON (ADR-015 for AutoCAD): an <see cref="ObjectId"/> or a <see cref="Handle"/> by
/// its handle (hexadecimal, stable across sessions, unlike the id), points and vectors as <c>[x, y, z]</c>, extents as
/// <c>{min, max}</c>, colours by method and index or RGB, an entity as {handle, class, layer}. Every string goes through
/// the sanitiser (ADR-020). Never throws: a value that cannot be read becomes null.
/// </summary>
internal static class AcadJson
{
    public static bool TryConvert(object value, out JsonNode? node)
    {
        switch (value)
        {
            case ObjectId id:
                node = id.IsNull ? null : Safe(() => JsonValue.Create(id.Handle.ToString(CultureInfo.InvariantCulture)));
                return true;
            case Handle h:
                node = JsonValue.Create(h.ToString(CultureInfo.InvariantCulture));
                return true;
            case Point3d p:
                node = new JsonArray(Finite(p.X), Finite(p.Y), Finite(p.Z));
                return true;
            case Vector3d v:
                node = new JsonArray(Finite(v.X), Finite(v.Y), Finite(v.Z));
                return true;
            case Point2d p2:
                node = new JsonArray(Finite(p2.X), Finite(p2.Y));
                return true;
            case Extents3d e:
                node = new JsonObject { ["min"] = new JsonArray(Finite(e.MinPoint.X), Finite(e.MinPoint.Y), Finite(e.MinPoint.Z)),
                                        ["max"] = new JsonArray(Finite(e.MaxPoint.X), Finite(e.MaxPoint.Y), Finite(e.MaxPoint.Z)) };
                return true;
            case Color c:
                node = Safe(() => c.IsByAci || c.IsByLayer || c.IsByBlock
                    ? new JsonObject { ["method"] = c.ColorMethod.ToString(), ["index"] = c.ColorIndex }
                    : new JsonObject { ["method"] = c.ColorMethod.ToString(), ["rgb"] = new JsonArray(c.Red, c.Green, c.Blue) });
                return true;
            case Entity ent:
                node = new JsonObject
                {
                    ["handle"] = Safe(() => JsonValue.Create(ent.Handle.ToString(CultureInfo.InvariantCulture))),
                    ["class"] = Safe(() => JsonValue.Create(ent.GetRXClass().DxfName)),
                    ["layer"] = Safe(() => JsonValue.Create(Sanitizer.Sanitize(ent.Layer))),
                };
                return true;
            case SymbolTableRecord rec:
                node = new JsonObject
                {
                    ["handle"] = Safe(() => JsonValue.Create(rec.Handle.ToString(CultureInfo.InvariantCulture))),
                    ["name"] = Safe(() => JsonValue.Create(Sanitizer.Sanitize(rec.Name))),
                };
                return true;
            case Document d:
                node = new JsonObject { ["title"] = Safe(() => JsonValue.Create(Sanitizer.Sanitize(Path.GetFileName(d.Name)))) };
                return true;
            case Database:
                node = new JsonObject { ["database"] = true };
                return true;
        }
        node = null;
        return false;
    }

    private static JsonNode? Finite(double d) => double.IsFinite(d) ? JsonValue.Create(d) : null;

    private static JsonNode? Safe(Func<JsonNode?> read)
    {
        try
        {
            return read();
        }
        catch (Autodesk.AutoCAD.Runtime.Exception)
        {
            return null;
        }
        catch (InvalidOperationException)
        {
            return null;
        }
    }
}
