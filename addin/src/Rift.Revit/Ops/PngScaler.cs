// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System.IO;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Rift.Revit.Ops;

/// <summary>ADR-043, domain see: scales a PNG down in memory (WPF imaging, already loaded by the activity card).</summary>
internal static class PngScaler
{
    public static byte[] Scale(byte[] png, double factor)
    {
        using var input = new MemoryStream(png, writable: false);
        BitmapDecoder decoder = BitmapDecoder.Create(input, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
        var scaled = new TransformedBitmap(decoder.Frames[0], new ScaleTransform(factor, factor));
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(scaled));
        using var output = new MemoryStream();
        encoder.Save(output);
        return output.ToArray();
    }
}
