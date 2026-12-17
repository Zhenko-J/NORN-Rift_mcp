// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using System.Threading;

using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

using Rift.Core.Json;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Revit.Dispatch;
using Rift.Scripting.Runs;
using Rift.Scripting.See;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain see: <c>capture.view</c>, a view, a sheet or a region of a view as a PNG returned in the answer
/// (base64), for the server's <c>capture_view</c> to hand to the assistant as an MCP image. Revit's image export writes
/// into a fresh temporary folder RIFT owns (<c>%TEMP%\rift-capture-&lt;guid&gt;</c>), the file is read back and the
/// folder deleted. The model does not change: a whole view is exported as it is (no transaction, like
/// <c>export_image</c>); a region sets the view's crop box inside a transaction that is always rolled back (the same
/// guarantee as the IFC and DWF exports of <see cref="ExportOp"/>). Sizes: <see cref="CaptureMath"/>.
/// </summary>
[DiscoveredToolHandler]
internal sealed class CaptureOp : IToolHandler
{
    public const string View = "capture.view";

    private static readonly string[] s_names = { View };

    /// <summary>Views whose crop box is a region of the model, seen flat.</summary>
    private static readonly HashSet<ViewType> s_regionTypes = new()
    {
        ViewType.FloorPlan, ViewType.CeilingPlan, ViewType.EngineeringPlan, ViewType.AreaPlan, ViewType.Section, ViewType.Elevation,
        ViewType.Detail, ViewType.ThreeD,
    };

    private readonly FileLog _log;

    public CaptureOp(RevitToolServices services)
    {
        ArgumentNullException.ThrowIfNull(services);
        _log = services.Log;
    }

    public string Prefix => "capture.";

    public IEnumerable<string> Names => s_names;

    /// <summary>A capture never keeps a change (a region's crop is rolled back).</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        ArgumentNullException.ThrowIfNull(request);
        if (!string.Equals(name, View, StringComparison.Ordinal))
        {
            throw new OperationException(ErrorCodes.BadRequest, "unknown capture tool " + Sanitizer.Sanitize(name, 64), refused: true);
        }
        UIApplication uiapp = RevitDispatcher.Current;
        DialogEvents.Ensure(uiapp, _log);
        Document doc = uiapp.ActiveUIDocument?.Document ?? throw new OperationException(ErrorCodes.NoDocument, "no active document", refused: true);
        RunQueryOp.CheckExpectedDocument(request, new RunTarget(new object(), new object(), null, doc, doc.Title, RevitRunHost.DocumentPath(doc), null));
        JsonObject inputs = request.Args?["inputs"] as JsonObject ?? new JsonObject();
        Autodesk.Revit.DB.View view = ResolveView(doc, inputs["view"]);
        int maxPx = CaptureMath.ClampMaxPx(inputs["max_px"] is JsonValue mp && mp.TryGetValue(out int px) ? px : null);
        bool byRegion = inputs["region_mm"] is JsonArray { Count: > 0 };
        bool byElements = inputs["elements"] is JsonArray { Count: > 0 };
        if (byRegion && byElements)
        {
            throw new OperationException(ErrorCodes.BadRequest, "pass region_mm or elements, not both", refused: true);
        }
        double? marginMm = inputs["margin_mm"] is JsonValue mv && mv.TryGetValue(out double m) ? m : null;

        if (view is ViewSchedule)
        {
            throw new OperationException(ErrorCodes.BadRequest, "a schedule cannot be captured as an image: read it with get_schedule_data, "
                + "or capture a sheet it is placed on", refused: true);
        }

        string folder = Path.Combine(Path.GetTempPath(), "rift-capture-" + Guid.NewGuid().ToString("N"));
        JsonObject? region = null;
        (double Width, double Height, string Annotations)? framed = null;
        try
        {
            Directory.CreateDirectory(folder);
            progress.Report((10, View));
            if (byRegion || byElements)
            {
                (XYZ min, XYZ max, JsonObject described) = byRegion
                    ? RegionBox(inputs["region_mm"]!.AsArray(), marginMm ?? 0)
                    : ElementsBox(doc, view, inputs["elements"]!.AsArray(), marginMm ?? 500);
                region = described;
                framed = ExportRegion(doc, view, min, max, folder, maxPx);
            }
            else
            {
                Export(doc, view, folder, maxPx, FitHorizontal(view));
            }
            string file = Directory.GetFiles(folder, "*.png").OrderByDescending(f => new FileInfo(f).Length).FirstOrDefault()
                ?? throw new OperationException(ErrorCodes.ExportFailed, "Revit wrote no image for this view (a schedule or an empty view?)");
            byte[] png = File.ReadAllBytes(file);
            (int width, int height) = CaptureMath.PngSize(png);
            bool downscaled = false;
            for (int attempt = 0; attempt < 4; attempt++)
            {
                double scale = CaptureMath.Scale(width, height, png.Length, maxPx, CaptureMath.MaxPngBytes);
                if (scale >= 0.999)
                {
                    break;
                }
                png = PngScaler.Scale(png, scale);
                (width, height) = CaptureMath.PngSize(png);
                downscaled = true;
            }
            if (png.Length > CaptureMath.MaxPngBytes)
            {
                throw new OperationException(ErrorCodes.ExportFailed, "the image stays above "
                    + (CaptureMath.MaxPngBytes / 1024).ToString(CultureInfo.InvariantCulture) + " KiB: pass a smaller max_px or a region");
            }
            if (region is not null && framed is { } f)
            {
                region["annotations"] = f.Annotations;
                if (CaptureMath.AspectMismatch(f.Width, f.Height, width, height) > CaptureMath.FramingTolerance)
                {
                    region["framing"] = "the image's proportions differ from the region's: something outside the region (an annotation "
                        + "the view keeps uncropped) widened the export, so the region is only part of the image";
                }
            }
            progress.Report((100, View));
            return new JsonObject
            {
                ["png_base64"] = Convert.ToBase64String(png),
                ["mime"] = "image/png",
                ["width"] = width,
                ["height"] = height,
                ["bytes"] = png.Length,
                ["max_px"] = maxPx,
                ["downscaled"] = downscaled,
                ["view"] = new JsonObject
                {
                    ["id"] = view.Id.Value,
                    ["name"] = Sanitizer.Sanitize(view.Name, 260),
                    ["type"] = view.ViewType.ToString(),
                },
                ["region"] = region,
                ["model_changed"] = false,
            };
        }
        catch (OperationException)
        {
            throw;
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or ArgumentException or InvalidOperationException
            or IOException or UnauthorizedAccessException or NotSupportedException)
        {
            _log.Write("capture.view failed: " + ex.GetType().Name + " " + ex.Message);
            throw new OperationException(ErrorCodes.ExportFailed, "capture failed: " + Sanitizer.Sanitize(ex.Message, 300));
        }
        finally
        {
            try
            {
                if (Directory.Exists(folder))
                {
                    Directory.Delete(folder, recursive: true);
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                _log.Write("capture.view: temporary folder not removed: " + ex.Message);
            }
        }
    }

    private static void Export(Document doc, Autodesk.Revit.DB.View view, string folder, int maxPx, bool horizontal)
    {
        var options = new ImageExportOptions
        {
            ExportRange = ExportRange.SetOfViews,
            FilePath = Path.Combine(folder, "capture"),
            HLRandWFViewsFileType = ImageFileType.PNG,
            ShadowViewsFileType = ImageFileType.PNG,
            ZoomType = ZoomFitType.FitToPage,
            PixelSize = maxPx,
            FitDirection = horizontal ? FitDirectionType.Horizontal : FitDirectionType.Vertical,
            ImageResolution = ImageResolution.DPI_150,
        };
        options.SetViewsAndSheets(new List<ElementId> { view.Id });
        doc.ExportImage(options);
    }

    /// <summary>
    /// Exports <paramref name="view"/> cropped to the model box (feet): the crop box, and a tight annotation crop, are set
    /// in a transaction that is always rolled back, after the export. Returns the region's width and height in the view's
    /// plane and how annotations were treated. When the image still does not keep the region's proportions (an annotation
    /// the crop does not hold widened it), the region is exported again with the view's annotation categories hidden.
    /// </summary>
    private static (double Width, double Height, string Annotations) ExportRegion(Document doc, Autodesk.Revit.DB.View view, XYZ min, XYZ max, string folder, int maxPx)
    {
        if (!s_regionTypes.Contains(view.ViewType) || view is View3D { IsPerspective: true })
        {
            throw new OperationException(ErrorCodes.BadRequest, "a region needs a plan, section, elevation, detail or orthographic 3D view (not "
                + view.ViewType + "); capture the whole view instead", refused: true);
        }
        if (doc.IsReadOnly || doc.IsModifiable)
        {
            throw new OperationException(ErrorCodes.BadRequest, "a region needs a short rolled-back transaction, which this document cannot open now; "
                + "capture the whole view instead", refused: true);
        }
        if (doc.IsWorkshared && WorksharingUtils.GetCheckoutStatus(doc, view.Id) == CheckoutStatus.OwnedByOtherUser)
        {
            throw new OperationException(ErrorCodes.BadRequest, "the view is borrowed by another user, so its crop cannot be set even for a moment; "
                + "capture the whole view instead", refused: true);
        }
        BoundingBoxXYZ crop = view.CropBox;
        Transform toModel = crop.Transform;
        Transform toView = toModel.Inverse;
        double minX = double.MaxValue, minY = double.MaxValue, maxX = double.MinValue, maxY = double.MinValue;
        foreach (XYZ corner in Corners(min, max))
        {
            XYZ p = toView.OfPoint(corner);
            minX = Math.Min(minX, p.X);
            minY = Math.Min(minY, p.Y);
            maxX = Math.Max(maxX, p.X);
            maxY = Math.Max(maxY, p.Y);
        }
        if (!CaptureMath.HasArea(minX, minY, maxX, maxY))
        {
            throw new OperationException(ErrorCodes.BadRequest, "the region is flat in this view (seen edge-on): give it some width and height in the view's plane", refused: true);
        }
        using var t = new Transaction(doc, "RIFT capture (rolled back)");
        t.Start();
        try
        {
            Parameter? scopeBox = view.get_Parameter(BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP);
            if (scopeBox is { IsReadOnly: false } && scopeBox.AsElementId() != ElementId.InvalidElementId)
            {
                scopeBox.Set(ElementId.InvalidElementId);
            }
            ViewCropRegionShapeManager? shape = CropShape(view);
            if (shape is not null && shape.ShapeSet)
            {
                // A non-rectangular crop would keep its own outline over the region's box.
                Quietly(shape.RemoveCropRegionShape);
            }
            view.CropBoxActive = true;
            view.CropBoxVisible = false;
            view.CropBox = new BoundingBoxXYZ
            {
                Transform = toModel,
                Min = new XYZ(minX, minY, crop.Min.Z),
                Max = new XYZ(maxX, maxY, crop.Max.Z),
            };
            bool annotationCrop = CropAnnotations(view, shape);
            doc.Regenerate();
            double width = maxX - minX, height = maxY - minY;
            bool horizontal = CaptureMath.FitHorizontal(width, height);
            Export(doc, view, folder, maxPx, horizontal);
            if (Framed(folder, width, height) is false)
            {
                // Still widened (an annotation the crop does not hold): export again with the annotation categories hidden.
                foreach (string png in Directory.GetFiles(folder, "*.png"))
                {
                    File.Delete(png);
                }
                HideAnnotations(doc, view);
                doc.Regenerate();
                Export(doc, view, folder, maxPx, horizontal);
                return (width, height, "hidden (an annotation outside the region still widened the image)");
            }
            return (width, height, annotationCrop ? "cropped to the region" : "as the view shows them");
        }
        finally
        {
            t.RollBack();
        }
    }

    /// <summary>Whether the image exported into <paramref name="folder"/> keeps the region's proportions; null when there is none.</summary>
    private static bool? Framed(string folder, double width, double height)
    {
        string? file = Directory.GetFiles(folder, "*.png").OrderByDescending(f => new FileInfo(f).Length).FirstOrDefault();
        if (file is null)
        {
            return null;
        }
        try
        {
            (int w, int h) = CaptureMath.PngSize(File.ReadAllBytes(file));
            return CaptureMath.AspectMismatch(width, height, w, h) <= CaptureMath.FramingTolerance;
        }
        catch (InvalidDataException)
        {
            return null;
        }
    }

    /// <summary>Hides the annotation categories of the view (inside the rolled-back transaction; its template let go first).</summary>
    private static void HideAnnotations(Document doc, Autodesk.Revit.DB.View view)
    {
        if (view.ViewTemplateId != ElementId.InvalidElementId)
        {
            Quietly(() => view.ViewTemplateId = ElementId.InvalidElementId);
        }
        foreach (Category c in doc.Settings.Categories)
        {
            if (c.CategoryType == CategoryType.Annotation && Safe(() => view.CanCategoryBeHidden(c.Id)))
            {
                Quietly(() => view.SetCategoryHidden(c.Id, true));
            }
        }
    }

    private static ViewCropRegionShapeManager? CropShape(Autodesk.Revit.DB.View view)
    {
        try
        {
            return view.GetCropRegionShapeManager();
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException or ArgumentException)
        {
            return null;
        }
    }

    /// <summary>
    /// Turns the view's annotation crop on, tight around the region (inside the rolled-back transaction): otherwise an
    /// annotation far from the region (north arrow, scale bar) widens the exported extents and the region becomes a small
    /// part of the image. Returns whether the annotation crop is on.
    /// </summary>
    private static bool CropAnnotations(Autodesk.Revit.DB.View view, ViewCropRegionShapeManager? shape)
    {
        Parameter? active = view.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE);
        if (active is null || active.StorageType != StorageType.Integer)
        {
            return false;
        }
        if (active.AsInteger() == 0)
        {
            if (active.IsReadOnly)
            {
                return false;
            }
            Quietly(() => active.Set(1));
        }
        if (shape is not null && Safe(() => shape.CanHaveAnnotationCrop))
        {
            double offset = CaptureMath.RegionAnnotationOffsetFeet;
            Quietly(() => shape.LeftAnnotationCropOffset = offset);
            Quietly(() => shape.RightAnnotationCropOffset = offset);
            Quietly(() => shape.TopAnnotationCropOffset = offset);
            Quietly(() => shape.BottomAnnotationCropOffset = offset);
        }
        return active.AsInteger() != 0;
    }

    /// <summary>A best-effort step of the rolled-back framing: Revit may refuse it for this view, the capture goes on.</summary>
    private static void Quietly(Action action)
    {
        try
        {
            action();
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException or ArgumentException)
        {
            // kept as it is: the receipt reports whether the annotation crop is on
        }
    }

    private static bool Safe(Func<bool> read)
    {
        try
        {
            return read();
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException or ArgumentException)
        {
            return false;
        }
    }

    private static IEnumerable<XYZ> Corners(XYZ a, XYZ b)
    {
        foreach (double x in new[] { a.X, b.X })
        {
            foreach (double y in new[] { a.Y, b.Y })
            {
                foreach (double z in new[] { a.Z, b.Z })
                {
                    yield return new XYZ(x, y, z);
                }
            }
        }
    }

    private static (XYZ Min, XYZ Max, JsonObject Described) RegionBox(JsonArray points, double marginMm)
    {
        var list = new List<IReadOnlyList<double>>();
        foreach (JsonNode? node in points)
        {
            if (node is not JsonArray coords)
            {
                throw new OperationException(ErrorCodes.BadRequest, "region_mm is a list of points [x, y] or [x, y, z] in mm", refused: true);
            }
            list.Add(coords.Select(c => c is JsonValue v && v.TryGetValue(out double d) ? d : double.NaN).ToArray());
        }
        if (list.Count < 2)
        {
            throw new OperationException(ErrorCodes.BadRequest, "region_mm needs two opposite corners", refused: true);
        }
        return Box(list, marginMm, new JsonObject { ["from"] = "region_mm" });
    }

    private static (XYZ Min, XYZ Max, JsonObject Described) ElementsBox(Document doc, Autodesk.Revit.DB.View view, JsonArray ids, double marginMm)
    {
        var points = new List<IReadOnlyList<double>>();
        var missing = new List<string>();
        int found = 0;
        foreach (JsonNode? node in ids.Take(500))
        {
            Element? el = node is JsonValue v && v.TryGetValue(out long id) ? doc.GetElement(new ElementId(id)) : null;
            BoundingBoxXYZ? bb = el is null ? null : el.get_BoundingBox(view) ?? el.get_BoundingBox(null);
            if (bb is null)
            {
                missing.Add(Sanitizer.Sanitize(node?.ToJsonString() ?? "null", 40));
                continue;
            }
            found++;
            foreach (XYZ corner in Corners(bb.Min, bb.Max))
            {
                XYZ p = bb.Transform.OfPoint(corner);
                points.Add(new[] { p.X * CaptureMath.MmPerFoot, p.Y * CaptureMath.MmPerFoot, p.Z * CaptureMath.MmPerFoot });
            }
        }
        if (found == 0)
        {
            throw new OperationException(ErrorCodes.BadRequest, "none of these element ids has a box in this view: " + string.Join(", ", missing.Take(10)), refused: true);
        }
        var described = new JsonObject { ["from"] = "elements", ["elements"] = found };
        if (missing.Count > 0)
        {
            described["not_found"] = new JsonArray(missing.Take(20).Select(s => (JsonNode?)JsonValue.Create(s)).ToArray());
        }
        return Box(points, marginMm, described);
    }

    private static (XYZ Min, XYZ Max, JsonObject Described) Box(List<IReadOnlyList<double>> pointsMm, double marginMm, JsonObject described)
    {
        (double[] min, double[] max) box;
        try
        {
            box = CaptureMath.Box(pointsMm, marginMm);
        }
        catch (ArgumentException ex)
        {
            throw new OperationException(ErrorCodes.BadRequest, ex.Message, refused: true);
        }
        described["min_mm"] = new JsonArray(box.min.Select(d => (JsonNode?)JsonValue.Create(Math.Round(d, 1))).ToArray());
        described["max_mm"] = new JsonArray(box.max.Select(d => (JsonNode?)JsonValue.Create(Math.Round(d, 1))).ToArray());
        described["margin_mm"] = marginMm;
        double f = CaptureMath.MmPerFoot;
        return (new XYZ(box.min[0] / f, box.min[1] / f, box.min[2] / f), new XYZ(box.max[0] / f, box.max[1] / f, box.max[2] / f), described);
    }

    /// <summary>The long side of the view's outline gets the pixel size (a tall sheet fits its height).</summary>
    private static bool FitHorizontal(Autodesk.Revit.DB.View view)
    {
        try
        {
            BoundingBoxUV outline = view.Outline;
            return CaptureMath.FitHorizontal(outline.Max.U - outline.Min.U, outline.Max.V - outline.Min.V);
        }
        catch (Exception ex) when (ex is Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
        {
            return true;
        }
    }

    private static Autodesk.Revit.DB.View ResolveView(Document doc, JsonNode? reference)
    {
        if (reference is null)
        {
            return doc.ActiveView ?? throw new OperationException(ErrorCodes.BadRequest, "no active view; pass view", refused: true);
        }
        if (reference is JsonValue v && v.TryGetValue(out long id))
        {
            return doc.GetElement(new ElementId(id)) is Autodesk.Revit.DB.View { IsTemplate: false } byId
                ? byId
                : throw new OperationException(ErrorCodes.BadRequest, "no view or sheet with id " + id.ToString(CultureInfo.InvariantCulture), refused: true);
        }
        string text = reference is JsonValue sv && sv.TryGetValue(out string? s) ? s : reference.ToJsonString();
        if (long.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out long parsed))
        {
            return ResolveView(doc, JsonValue.Create(parsed));
        }
        Autodesk.Revit.DB.View[] views = new FilteredElementCollector(doc).OfClass(typeof(Autodesk.Revit.DB.View)).Cast<Autodesk.Revit.DB.View>()
            .Where(x => !x.IsTemplate)
            .ToArray();
        Autodesk.Revit.DB.View[] named = views
            .Where(x => string.Equals(x.Name, text, StringComparison.Ordinal)
                || (x is ViewSheet sheet && string.Equals(sheet.SheetNumber, text, StringComparison.Ordinal)))
            .ToArray();
        if (named.Length == 1)
        {
            return named[0];
        }
        // The refusal says why, as a tool script does (ToolRefusal): the views whose name is close on a miss, the views
        // that tie otherwise, at most five, in the details (the message reaches the activity card: no model data in it).
        if (named.Length == 0)
        {
            IReadOnlyList<Autodesk.Revit.DB.View> close = ToolRefusal.Closest(views, x => x is ViewSheet s ? s.SheetNumber + " - " + s.Name : x.Name, text);
            throw new OperationException(ErrorCodes.BadRequest, "view or sheet '" + Sanitizer.Sanitize(text, 120) + "' not found"
                + (close.Count > 0 ? "; the details list " + close.Count.ToString(CultureInfo.InvariantCulture) + " close names with their ids (candidates)" : string.Empty),
                ToolRefusal.Details(ToolRefusal.NotFound, close.Select(Candidate)), refused: true);
        }
        throw new OperationException(ErrorCodes.BadRequest, "view '" + Sanitizer.Sanitize(text, 120) + "' is ambiguous (" + named.Length.ToString(CultureInfo.InvariantCulture)
            + " views share the name); pass its id (the details list them, five at most: candidates)",
            ToolRefusal.Details(ToolRefusal.Ambiguous, named.Select(Candidate)), refused: true);
    }

    private static (long Id, string? Name, string? Type) Candidate(Autodesk.Revit.DB.View view) => (view.Id.Value, view.Name, view.ViewType.ToString());
}
