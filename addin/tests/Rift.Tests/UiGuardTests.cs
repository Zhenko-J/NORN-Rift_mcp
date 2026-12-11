// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
#pragma warning disable CA2201 // the tests throw OutOfMemoryException on purpose: the guards must let it through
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

    private static readonly TimeSpan Normal = TimeSpan.FromSeconds(1);

    [Fact]
    public void Tick_swallows_failures_and_backs_off_up_to_the_cap()
    {
        var tick = new UiGuard.Tick("test");
        Assert.Equal(Normal, tick.Interval(Normal));
        Assert.False(tick.Run(() => throw new InvalidCastException("boom")));
        Assert.Equal(TimeSpan.FromSeconds(2), tick.Interval(Normal));
        Assert.False(tick.Run(() => throw new InvalidCastException("boom")));
        Assert.Equal(TimeSpan.FromSeconds(4), tick.Interval(Normal));
        for (int i = 0; i < 20; i++)
        {
            tick.Run(() => throw new InvalidCastException("boom"));
        }
        Assert.Equal(UiGuard.MaxBackoff, tick.Interval(Normal));
    }

    [Fact]
    public void Tick_returns_to_the_normal_pace_on_the_first_success()
    {
        var tick = new UiGuard.Tick("test");
        tick.Run(() => throw new InvalidCastException());
        tick.Run(() => throw new InvalidCastException());
        Assert.True(tick.Run(() => { }));
        Assert.Equal(0, tick.Failures);
        Assert.Equal(Normal, tick.Interval(Normal));
    }

    [Fact]
    public void Run_swallows_and_reports_failure_but_never_out_of_memory()
    {
        Assert.True(UiGuard.Run("test", () => { }));
        Assert.False(UiGuard.Run("test", () => throw new InvalidCastException()));
        Assert.Throws<OutOfMemoryException>(() => UiGuard.Run("test", () => throw new OutOfMemoryException()));
        var tick = new UiGuard.Tick("test");
        Assert.Throws<OutOfMemoryException>(() => tick.Run(() => throw new OutOfMemoryException()));
    }
}
