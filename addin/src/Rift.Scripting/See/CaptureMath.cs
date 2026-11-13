// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace Rift.Scripting.See;

/// <summary>
/// ADR-043, domain see: the sizes of <c>capture_view</c>, without Revit. An image travels base64-encoded in one pipe frame
/// (1 MiB, <c>ProtocolVersion.MaxBodyBytes</c>), so a PNG is kept under <see cref="MaxPngBytes"/> (640 KiB, about 855 KiB
/// once encoded, with room for the envelope); its long side defaults to <see cref="DefaultMaxPx"/> (1568 px, the size a
/// vision model reads without downscaling it) and never exceeds <see cref="HardMaxPx"/>.
/// </summary>
public static class CaptureMath
{
    public const int DefaultMaxPx = 1568;
    public const int MinPx = 256;
    public const int HardMaxPx = 2048;
    public const int MaxPngBytes = 640 * 1024;

    /// <summary>Millimetres per foot (Revit's internal length unit).</summary>
    public const double MmPerFoot = 304.8;

    private static readonly byte[] s_signature = { 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A };

    /// <summary>The long side asked for, within <see cref="MinPx"/>..<see cref="HardMaxPx"/>; the default when not given.</summary>
    public static int ClampMaxPx(int? requested) => requested is int px ? Math.Clamp(px, MinPx, HardMaxPx) : DefaultMaxPx;

    /// <summary>Whether the export should fit the width (true) or the height: the long side gets the pixel size.</summary>
    public static bool FitHorizontal(double width, double height) => !(height > width);

    /// <summary>Width and height of a PNG, from its IHDR chunk. Throws <see cref="InvalidDataException"/> for anything else.</summary>
    public static (int Width, int Height) PngSize(ReadOnlySpan<byte> png)
    {
        if (png.Length < 24 || !png[..8].SequenceEqual(s_signature) || png[12] != (byte)'I' || png[13] != (byte)'H' || png[14] != (byte)'D' || png[15] != (byte)'R')
        {
            throw new InvalidDataException("not a PNG image");
        }
        int width = (png[16] << 24) | (png[17] << 16) | (png[18] << 8) | png[19];
        int height = (png[20] << 24) | (png[21] << 16) | (png[22] << 8) | png[23];
        if (width <= 0 || height <= 0)
        {
            throw new InvalidDataException("a PNG image without pixels");
        }
        return (width, height);
    }

    /// <summary>
    /// The scale (at most 1) that brings an image of <paramref name="width"/> x <paramref name="height"/> and
    /// <paramref name="bytes"/> bytes under <paramref name="maxPx"/> on its long side and, roughly, under
    /// <paramref name="maxBytes"/> (a PNG's size grows about with its area; 10 % margin).
    /// </summary>
    public static double Scale(int width, int height, long bytes, int maxPx, int maxBytes)
    {
        double byPixels = Math.Min(1.0, maxPx / (double)Math.Max(width, height));
        double byBytes = bytes > maxBytes ? Math.Sqrt(maxBytes / (double)bytes) * 0.9 : 1.0;
        return Math.Min(byPixels, byBytes);
    }

    /// <summary>
    /// The box of <paramref name="points"/> (each [x, y] or [x, y, z]), grown by <paramref name="margin"/> on every side.
    /// Throws <see cref="ArgumentException"/> when there is no point or a point is malformed.
    /// </summary>
    public static (double[] Min, double[] Max) Box(IEnumerable<IReadOnlyList<double>> points, double margin)
    {
        ArgumentNullException.ThrowIfNull(points);
        double[] min = { double.MaxValue, double.MaxValue, double.MaxValue };
        double[] max = { double.MinValue, double.MinValue, double.MinValue };
        int count = 0;
        foreach (IReadOnlyList<double> p in points)
        {
            if (p is null || p.Count < 2 || p.Count > 3 || p.Any(v => double.IsNaN(v) || double.IsInfinity(v)))
            {
                throw new ArgumentException("a point is [x, y] or [x, y, z] in mm");
            }
            for (int i = 0; i < 3; i++)
            {
                double v = i < p.Count ? p[i] : 0.0;
                min[i] = Math.Min(min[i], v);
                max[i] = Math.Max(max[i], v);
            }
            count++;
        }
        if (count == 0)
        {
            throw new ArgumentException("no point");
        }
        if (margin < 0 || double.IsNaN(margin))
        {
            throw new ArgumentException("the margin is zero or more");
        }
        for (int i = 0; i < 3; i++)
        {
            min[i] -= margin;
            max[i] += margin;
        }
        return (min, max);
    }

    /// <summary>
    /// The annotation crop offset a region capture asks for, in feet of paper (1 mm): annotations just around the region
    /// stay in the image, those far away (north arrow, scale bar, other tags) no longer widen it.
    /// </summary>
    public const double RegionAnnotationOffsetFeet = 1.0 / MmPerFoot;

    /// <summary>
    /// How far an image's proportions are from the region's (1 = same; 2 = one side twice too long for the other):
    /// above <see cref="FramingTolerance"/> the image is not framed on the region (something outside it widened the
    /// export). Width and height of zero or less give <see cref="double.PositiveInfinity"/>.
    /// </summary>
    public static double AspectMismatch(double regionWidth, double regionHeight, int imageWidth, int imageHeight)
    {
        if (!(regionWidth > 0) || !(regionHeight > 0) || imageWidth <= 0 || imageHeight <= 0)
        {
            return double.PositiveInfinity;
        }
        double region = regionWidth / regionHeight;
        double image = imageWidth / (double)imageHeight;
        return region > image ? region / image : image / region;
    }

    /// <summary>The proportion gap an image may show against its region before the receipt warns (rounding, frame lines).</summary>
    public const double FramingTolerance = 1.2;

    /// <summary>Whether a box seen in the view's plane has some width and height (a region of zero size is refused).</summary>
    public static bool HasArea(double minX, double minY, double maxX, double maxY, double tolerance = 1e-6) =>
        maxX - minX > tolerance && maxY - minY > tolerance;
}
