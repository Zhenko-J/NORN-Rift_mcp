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
    public void Cancelling_cancels_even_when_the_bookkeeping_fails()
    {
        bool cancelled = false;
        UiGuard.Cancelling("t", () => throw new InvalidOperationException("list"), () => cancelled = true);
        Assert.True(cancelled);
    }

    [Fact]
    public void Cancelling_cancels_before_out_of_memory_leaves()
    {
        bool cancelled = false;
        Assert.Throws<OutOfMemoryException>(() =>
            UiGuard.Cancelling("t", () => throw new OutOfMemoryException(), () => cancelled = true));
        Assert.True(cancelled);
    }

    [Fact]
    public void Cancelling_never_throws_when_the_cancel_itself_fails()
    {
        UiGuard.Cancelling("t", () => { }, () => throw new InvalidOperationException("cancel"));
    }

    [Fact]
    public void FailSafe_blocks_when_the_handler_raises()
    {
        bool blocked = false;
        UiGuard.FailSafe("t", () => throw new NullReferenceException(), () => blocked = true);
        Assert.True(blocked);
        blocked = false;
        UiGuard.FailSafe("t", () => { }, () => blocked = true);
        Assert.False(blocked);
        UiGuard.FailSafe("t", () => throw new NullReferenceException(), () => throw new InvalidOperationException());
        Assert.Throws<OutOfMemoryException>(() =>
            UiGuard.FailSafe("t", () => throw new OutOfMemoryException(), () => blocked = true));
        Assert.True(blocked);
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
