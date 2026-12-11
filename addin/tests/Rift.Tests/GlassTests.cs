// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Runtime.CompilerServices;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

using Rift.Ui;
using Rift.Ui.Kit;
using Rift.Ui.Windows;

using Xunit;

namespace Rift.Tests;

/// <summary>Points the opacity preference to a temporary file before any test runs: tests never touch the user's.</summary>
internal static class GlassIsolation
{
    [ModuleInitializer]
    internal static void Init()
    {
        Glass.PreferencePath = Path.Combine(Path.GetTempPath(), "rift-glass-tests", Guid.NewGuid().ToString("N"), "design.json");
        Glass.Persist = false;
    }
}

/// <summary>
/// Opacity preference shared with the NORN plugins (2026-12-11): same file and key as NORN Core, persistence, bounds and
/// floor, live application to every RIFT window, the icon and its flyout.
/// </summary>
public sealed class GlassTests
{
    private static string TempFile() => Path.Combine(Path.GetTempPath(), "rift-glass-tests", Guid.NewGuid().ToString("N"), "design.json");

    [Fact]
    public void The_preference_is_the_norn_file_and_survives_a_round_trip()
    {
        Assert.Equal("windowOpacity", Glass.JsonKey);
        Assert.Equal((72, 30, 100), (Glass.Default, Glass.Floor, Glass.Maximum));
        string path = TempFile();
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, "{\"other\": \"kept\"}");
        Assert.True(Glass.Write(path, 58));
        Assert.Equal(58, Glass.Read(path));
        Assert.Contains("\"other\"", File.ReadAllText(path), StringComparison.Ordinal);
        Assert.Empty(Directory.GetFiles(Path.GetDirectoryName(path)!, "*.tmp"));
    }

    [Theory]
    [InlineData("")]
    [InlineData("{")]
    [InlineData("[1,2]")]
    [InlineData("{\"windowOpacity\": \"high\"}")]
    [InlineData("not json at all")]
    public void A_broken_file_gives_the_default(string content)
    {
        string path = TempFile();
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, content);
        Assert.Equal(Glass.Default, Glass.Read(path));
        Assert.Equal(Glass.Default, Glass.Read(path + ".missing"));
    }

    [Fact]
    public void Values_are_bounded_and_floored()
    {
        Assert.Equal(Glass.Floor, Glass.Clamp(5));
        Assert.Equal(100, Glass.Clamp(140));
        Assert.Equal(0.30, Glass.BodyAlpha(0), 3);
        for (int v = Glass.Floor; v <= 100; v++)
        {
            double body = Glass.BodyAlpha(v);
            Assert.True(body + Glass.BandAlpha(v) * (1 - body) >= Glass.BandMin - 1e-9, "band at " + v);
        }
    }

    [Fact]
    public void Blocks_keep_their_text_readable_over_black_and_white()
    {
        OnSta(() =>
        {
            foreach (LookTheme theme in new[] { LookTheme.Noir, LookTheme.Sable })
            {
                ResourceDictionary palette = Look.Palette(theme);
                foreach (int v in new[] { Glass.Floor, Glass.Default, 100 })
                {
                    double resin = Glass.ResinAlpha(palette, v);
                    double body = Glass.BodyAlpha(v);
                    Assert.True(resin >= body);
                    foreach (Color view in new[] { Colors.Black, Colors.White })
                    {
                        foreach (string b in new[] { "Color.Surface1", "Color.Bed" })
                        {
                            foreach (string r in new[] { "Color.Surface2", "Color.Surface1", "Color.ResinDeep" })
                            {
                                Color face = Glass.Mix((Color)palette[r], Glass.Mix((Color)palette[b], view, body), resin);
                                foreach (string t in new[] { "Color.Text1", "Color.Text2", "Color.Text3", "Color.StatusOk", "Color.StatusWarn", "Color.StatusDanger", "Color.StatusInfo" })
                                {
                                    Assert.True(Glass.Contrast((Color)palette[t], face) >= 4.5, $"{theme} {v}% {t} on {r}/{b} over {view}");
                                }
                            }
                        }
                    }
                }
            }
        });
    }

    [Fact]
    public void A_change_applies_live_to_every_open_window_and_the_icon_opens_a_slider()
    {
        OnSta(() =>
        {
            int before = Glass.Opacity;
            try
            {
                var host = new PanelHost();
                var status = new StatusWindow(host, IntPtr.Zero);
                var history = new HistoryWindow(host, IntPtr.Zero);
                status.RenderNow();
                history.RenderNow();
                Glass.Set(40);
                foreach (RiftWindow w in new RiftWindow[] { status, history })
                {
                    Assert.True(w.AllowsTransparency);
                    var body = (Brush)w.FindResource("Brush.WindowBody");
                    Assert.Equal(0.40, body.Opacity, 3);
                    var resin = (Brush)w.FindResource("Brush.Resin");
                    Assert.True(resin.Opacity > 0.40);
                }
                Look.Swap(status, LookTheme.Noir);
                Assert.Equal(0.40, ((Brush)status.FindResource("Brush.WindowBody")).Opacity, 3);
                Glass.Set(5);
                Assert.Equal(Glass.Floor, Glass.Opacity);

                // The icon: a click opens the flyout, the slider moves every window.
                status.Left = -20000;
                status.ShowActivated = false;
                status.Show();
                status.UpdateLayout();
                GlassButton icon = status.GlassControl;
                Assert.Equal("opacity", ToolTipService.GetToolTip((DependencyObject)icon.Children[0]));
                icon.IsOpen = true;
                Assert.True(icon.Flyout.IsOpen);
                Assert.Equal(Glass.Floor, icon.Slider.Minimum);
                icon.Slider.Value = 66;
                Assert.Equal(66, Glass.Opacity);
                Assert.Equal(0.66, ((Brush)history.FindResource("Brush.WindowBody")).Opacity, 3);
                icon.IsOpen = false;
                Assert.False(icon.Flyout.IsOpen);
                status.Close();
                history.Close();
            }
            finally
            {
                Glass.Set(before);
            }
        });
    }

    private static void OnSta(Action body)
    {
        Exception? error = null;
        var thread = new Thread(() =>
        {
            try
            {
                body();
            }
            catch (Exception ex)
            {
                error = ex;
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        thread.Join();
        if (error is not null)
        {
            throw new Xunit.Sdk.XunitException(error.ToString());
        }
    }

    private sealed class PanelHost : IUiHost
    {
        public Rift.Core.Activity.ActivityLog Log { get; } = new();

        public StatusSnapshot Status() => new("1.0.3", false, null, "rift-1", 3, "claude-code 2.0", DateTimeOffset.UtcNow,
            DateTimeOffset.UtcNow.AddSeconds(60), 1, null, "IronPython 3.4", true, "C:\\logs\\addin.log", null, "Heimdall · set by Revit", "Sample project");

        public Rift.Core.Activity.ActivitySnapshot Activity() => Log.Snapshot();

        public void TogglePause()
        {
        }

        public void SetActivityCard(bool enabled)
        {
        }

        public void OpenTools()
        {
        }
    }
}
