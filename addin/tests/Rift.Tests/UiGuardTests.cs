// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;

using Xunit;

using Rift.Ui;

namespace Rift.Tests;

/// <summary>R23, R24: an exception in a callback Revit's dispatcher runs must never escape.</summary>
public sealed class UiGuardTests
{
    [Fact]
    public void Decoder_failures_are_icon_failures()
    {
        Assert.True(UiGuard.IsIconFailure(new InvalidOperationException()));
        Assert.True(UiGuard.IsIconFailure(new NotSupportedException()));
        Assert.True(UiGuard.IsIconFailure(new IOException()));
        Assert.True(UiGuard.IsIconFailure(new FileFormatException()));
        Assert.True(UiGuard.IsIconFailure(new ArgumentException()));
        Assert.True(UiGuard.IsIconFailure(new BadImageFormatException()));
        Assert.False(UiGuard.IsIconFailure(new InvalidCastException()));
    }

    [Fact]
    public void Corrupt_png_raises_an_icon_failure()
    {
        using var stream = new MemoryStream(new byte[] { 1, 2, 3, 4, 5 });
        Exception? caught = null;
        try
        {
            _ = new System.Windows.Media.Imaging.PngBitmapDecoder(stream,
                System.Windows.Media.Imaging.BitmapCreateOptions.PreservePixelFormat,
                System.Windows.Media.Imaging.BitmapCacheOption.OnLoad);
        }
        catch (Exception ex)
        {
            caught = ex;
        }
        Assert.NotNull(caught);
        Assert.True(UiGuard.IsIconFailure(caught!), caught!.GetType().FullName);
    }

    [Fact]
    public void Tick_swallows_a_failure_and_stops_after_the_limit()
    {
        var tick = new UiGuard.Tick("test");
        for (int i = 1; i < UiGuard.MaxConsecutiveFailures; i++)
        {
            Assert.True(tick.Run(() => throw new InvalidCastException("boom")));
        }
        Assert.False(tick.Run(() => throw new InvalidCastException("boom")));
    }

    [Fact]
    public void Tick_resets_the_count_on_success()
    {
        var tick = new UiGuard.Tick("test");
        tick.Run(() => throw new InvalidCastException());
        tick.Run(() => throw new InvalidCastException());
        Assert.True(tick.Run(() => { }));
        Assert.Equal(0, tick.Failures);
        Assert.True(tick.Run(() => throw new InvalidCastException()));
    }
}
