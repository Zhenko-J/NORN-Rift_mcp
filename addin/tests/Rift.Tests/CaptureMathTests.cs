// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;

using Xunit;

using Rift.Core.Protocol;
using Rift.Scripting.See;

namespace Rift.Tests;

/// <summary>ADR-043, domain see: the sizes of capture_view, without Revit.</summary>
public sealed class CaptureMathTests
{
    private static byte[] PngHeader(int width, int height)
    {
        byte[] png = new byte[33];
        new byte[] { 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0, 0, 0, 13, (byte)'I', (byte)'H', (byte)'D', (byte)'R' }.CopyTo(png, 0);
        png[16] = (byte)(width >> 24);
        png[17] = (byte)(width >> 16);
        png[18] = (byte)(width >> 8);
        png[19] = (byte)width;
        png[20] = (byte)(height >> 24);
        png[21] = (byte)(height >> 16);
        png[22] = (byte)(height >> 8);
        png[23] = (byte)height;
        return png;
    }

    [Fact]
    public void The_long_side_defaults_to_1568_and_stays_within_256_and_2048()
    {
        Assert.Equal(1568, CaptureMath.ClampMaxPx(null));
        Assert.Equal(256, CaptureMath.ClampMaxPx(10));
        Assert.Equal(2048, CaptureMath.ClampMaxPx(100000));
        Assert.Equal(1000, CaptureMath.ClampMaxPx(1000));
    }

    [Fact]
    public void A_capture_fits_in_one_pipe_frame_once_base64_encoded()
    {
        long encoded = (CaptureMath.MaxPngBytes + 2) / 3 * 4;
        Assert.True(encoded + 64 * 1024 < ProtocolVersion.MaxBodyBytes, "room for the envelope");
    }

    [Fact]
    public void The_size_of_a_png_comes_from_its_header()
    {
        Assert.Equal((1568, 1100), CaptureMath.PngSize(PngHeader(1568, 1100)));
        Assert.Throws<InvalidDataException>(() => CaptureMath.PngSize(new byte[40]));
        Assert.Throws<InvalidDataException>(() => CaptureMath.PngSize(PngHeader(0, 10)));
    }

    [Theory]
    [InlineData(1568, 1000, 100_000, 1.0)]
    [InlineData(3136, 1000, 100_000, 0.5)]
    public void Scale_brings_the_long_side_under_max_px(int w, int h, long bytes, double expected) =>
        Assert.Equal(expected, CaptureMath.Scale(w, h, bytes, 1568, CaptureMath.MaxPngBytes), 3);

    [Fact]
    public void Scale_brings_a_heavy_png_under_the_byte_cap()
    {
        double s = CaptureMath.Scale(1500, 1000, 4L * CaptureMath.MaxPngBytes, 1568, CaptureMath.MaxPngBytes);
        Assert.InRange(s, 0.4, 0.5);
    }

    [Fact]
    public void The_long_side_gets_the_pixel_size()
    {
        Assert.True(CaptureMath.FitHorizontal(2, 1));
        Assert.True(CaptureMath.FitHorizontal(1, 1));
        Assert.False(CaptureMath.FitHorizontal(1, 2));
    }

    [Fact]
    public void A_box_of_points_grows_by_its_margin()
    {
        (double[] min, double[] max) = CaptureMath.Box(new List<IReadOnlyList<double>> { new[] { 0.0, 10.0 }, new[] { 100.0, -5.0, 3000.0 } }, 500);
        Assert.Equal(new[] { -500.0, -505.0, -500.0 }, min);
        Assert.Equal(new[] { 600.0, 510.0, 3500.0 }, max);
        Assert.Throws<ArgumentException>(() => CaptureMath.Box(new List<IReadOnlyList<double>>(), 0));
        Assert.Throws<ArgumentException>(() => CaptureMath.Box(new List<IReadOnlyList<double>> { new[] { 1.0 } }, 0));
        Assert.Throws<ArgumentException>(() => CaptureMath.Box(new List<IReadOnlyList<double>> { new[] { 1.0, 2.0 } }, -1));
        Assert.False(CaptureMath.HasArea(0, 0, 0, 10));
        Assert.True(CaptureMath.HasArea(0, 0, 1, 1));
    }

    [Fact]
    public void An_image_framed_on_its_region_keeps_the_region_proportions()
    {
        // 10000 x 2200 mm landscape region exported 512 x 113: framed.
        Assert.InRange(CaptureMath.AspectMismatch(10000, 2200, 512, 113), 1.0, CaptureMath.FramingTolerance);
        // The same region exported portrait 244 x 512 (annotations far away widened the export): not framed.
        Assert.True(CaptureMath.AspectMismatch(10000, 2200, 244, 512) > CaptureMath.FramingTolerance);
        // Symmetric, and degenerate sizes never pass.
        Assert.Equal(CaptureMath.AspectMismatch(2, 1, 100, 100), CaptureMath.AspectMismatch(1, 2, 100, 100), 6);
        Assert.Equal(double.PositiveInfinity, CaptureMath.AspectMismatch(0, 1, 100, 100));
        Assert.Equal(double.PositiveInfinity, CaptureMath.AspectMismatch(1, 1, 0, 100));
    }

    [Fact]
    public void A_region_capture_asks_for_a_one_millimetre_annotation_crop() =>
        Assert.Equal(1.0, CaptureMath.RegionAnnotationOffsetFeet * CaptureMath.MmPerFoot, 9);
}
