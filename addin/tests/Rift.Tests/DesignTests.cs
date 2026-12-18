// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Linq;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

using Xunit;

using Rift.Ui;
using Rift.Ui.Kit;
using Rift.Ui.Windows;

namespace Rift.Tests;

/// <summary>Design J (December 2026): the embedded theme dictionaries, the live theme switch, the kit icon, the ribbon LEDs, the panel.</summary>
public sealed class DesignTests
{
    private static void OnSta(Action action) => Sta.Run(action);

    private static string[] Keys(ResourceDictionary d) => d.Keys.Cast<object>().Select(k => k.ToString()!).OrderBy(k => k, StringComparer.Ordinal).ToArray();

    [Fact]
    public void Both_themes_parse_with_the_same_keys_and_hold_every_role_the_kit_reads()
    {
        OnSta(() =>
        {
            ResourceDictionary tokens = Look.Parse(Look.TokensFile);
            ResourceDictionary noir = Look.Palette(LookTheme.Noir);
            ResourceDictionary sable = Look.Palette(LookTheme.Sable);
            Assert.Equal(Keys(noir), Keys(sable));
            foreach (string role in Lu.Roles)
            {
                Assert.True(noir.Contains(role), "Noir lacks " + role);
                Assert.True(sable.Contains(role), "Sable lacks " + role);
            }
            foreach (string style in new[] { "Lu.Resin", "Lu.Led", "Lu.Plate", "Lu.ButtonPrimary" })
            {
                Assert.IsType<Style>(tokens[style]);
            }
            // Fallbacks of the file; Look.Tokens puts the fonts shipped beside the assembly in their place.
            Assert.Equal("Urbanist, Segoe UI", ((FontFamily)tokens["Font.Ui"]).Source);
            Assert.StartsWith("Space Mono", ((FontFamily)tokens["Font.Mono"]).Source, StringComparison.Ordinal);
            Assert.Contains("Urbanist", ((FontFamily)Look.Tokens()["Font.Ui"]).Source, StringComparison.Ordinal);
            Assert.Contains("Space Mono", ((FontFamily)Look.Tokens()["Font.Mono"]).Source, StringComparison.Ordinal);
            // The single accent of design J, the same in both themes, with its dark ink.
            Assert.Equal(Color.FromRgb(0xFE, 0x71, 0x47), ((SolidColorBrush)noir["Brush.Accent"]).Color);
            Assert.Equal(Color.FromRgb(0xFE, 0x71, 0x47), ((SolidColorBrush)sable["Brush.Accent"]).Color);
            Assert.Equal(Color.FromRgb(0x1A, 0x13, 0x10), ((SolidColorBrush)sable["Brush.AccentInk"]).Color);
            Assert.Equal(Color.FromRgb(0x10, 0x0F, 0x0E), ((SolidColorBrush)noir["Brush.Shell"]).Color);
            Assert.Equal(Color.FromRgb(0x10, 0x0F, 0x0E), ((SolidColorBrush)sable["Brush.Shell"]).Color);
            Assert.Equal(Color.FromRgb(0x1A, 0x19, 0x18), ((SolidColorBrush)noir["Brush.WindowBody"]).Color);
            Assert.Equal(Color.FromRgb(0xF0, 0xEE, 0xE9), ((SolidColorBrush)sable["Brush.WindowBody"]).Color);
        });
    }

    [Fact]
    public void The_resin_style_has_no_effect_and_a_one_pixel_rim()
    {
        OnSta(() =>
        {
            var style = (Style)Look.Parse(Look.TokensFile)["Lu.Resin"];
            Assert.DoesNotContain(style.Setters.OfType<Setter>(), s => s.Property == UIElement.EffectProperty);
            Assert.Contains(style.Setters.OfType<Setter>(), s => s.Property == Border.BorderThicknessProperty);
        });
    }

    [Fact]
    public void An_attached_window_follows_the_theme_live()
    {
        OnSta(() =>
        {
            Look.Set(LookTheme.Sable);
            var root = new Border();
            Look.Attach(root);
            var text = Lu.Text("x");
            root.Child = text;
            Color sable = ((SolidColorBrush)text.Foreground).Color;
            Look.Set(LookTheme.Noir);
            Color noir = ((SolidColorBrush)text.Foreground).Color;
            Look.Set(LookTheme.Sable);
            Assert.Equal(Color.FromRgb(0x1A, 0x19, 0x18), sable);
            Assert.Equal(Color.FromRgb(0xF8, 0xF6, 0xF2), noir);
            Assert.Equal(sable, ((SolidColorBrush)text.Foreground).Color);
        });
    }

    [Theory]
    [InlineData(32, 1.0, 32)]
    [InlineData(32, 1.5, 48)]
    [InlineData(16, 1.0, 16)]
    [InlineData(40, 2.0, 80)]
    public void The_kit_icon_renders_at_the_monitor_scale_and_is_opaque_in_its_centre(int px, double scale, int expected)
    {
        OnSta(() =>
        {
            foreach (bool flat in new[] { false, true })
            {
                BitmapSource bmp = Look.Icon(px, scale, flat);
                Assert.Equal((expected, expected), (bmp.PixelWidth, bmp.PixelHeight));
                Assert.Equal(px, bmp.Width, 3);
                Assert.True(bmp.IsFrozen);
                var pixel = new byte[4];
                bmp.CopyPixels(new Int32Rect(expected / 2, expected / 2, 1, 1), pixel, 4, 0);
                Assert.True(pixel[3] > 200, "centre not opaque, flat=" + flat);
            }
        });
    }

    [Theory]
    [InlineData(Look.KitModeNone)]
    [InlineData(Look.KitModeHeimdall)]
    [InlineData(Look.KitModeLoki)]
    [InlineData(Look.KitHistory)]
    public void Every_ribbon_button_kit_icon_is_embedded_at_every_scale(string id)
    {
        OnSta(() =>
        {
            foreach (double scale in new[] { 1.0, 1.5, 2.0, 3.0 })
            {
                foreach (bool flat in new[] { false, true })
                {
                    int px = flat ? 16 : 32;
                    BitmapSource bmp = Look.Icon(id, px, scale, flat);
                    int expected = (int)Math.Round(px * scale);
                    Assert.Equal((expected, expected), (bmp.PixelWidth, bmp.PixelHeight));
                    Assert.True(bmp.IsFrozen);
                }
            }
        });
    }

    [Fact]
    public void The_ribbon_leds_take_the_status_colours_of_each_theme_and_show_their_form()
    {
        OnSta(() =>
        {
            ResourceDictionary noir = Look.Palette(LookTheme.Noir);
            ResourceDictionary sable = Look.Palette(LookTheme.Sable);
            Assert.Equal(((SolidColorBrush)sable["Brush.StatusOk"]).Color, LedIcon.ColorOf(LedState.Connected, LookTheme.Sable));
            Assert.Equal(((SolidColorBrush)noir["Brush.StatusOk"]).Color, LedIcon.ColorOf(LedState.Connected, LookTheme.Noir));
            Assert.Equal(((SolidColorBrush)sable["Brush.StatusWarn"]).Color, LedIcon.ColorOf(LedState.Paused, LookTheme.Sable));
            Assert.Equal(((SolidColorBrush)noir["Brush.StatusWarn"]).Color, LedIcon.ColorOf(LedState.Paused, LookTheme.Noir));

            // At 16 px the centre of each LED is painted when full, empty when hollow.
            static bool Lit(BitmapSource b, int x)
            {
                var p = new byte[4];
                b.CopyPixels(new Int32Rect(x, 8, 1, 1), p, 4, 0);
                return p[3] > 128;
            }
            BitmapSource on = LedIcon.Render(LedState.Connected, LookTheme.Sable, 16);
            Assert.True(Lit(on, 3) && Lit(on, 8) && Lit(on, 13));
            BitmapSource paused = LedIcon.Render(LedState.Paused, LookTheme.Noir, 16);
            Assert.True(Lit(paused, 3));
            Assert.False(Lit(paused, 8) || Lit(paused, 13));
            BitmapSource off = LedIcon.Render(LedState.Off, LookTheme.Noir, 16);
            Assert.False(Lit(off, 3) || Lit(off, 8) || Lit(off, 13));
            Assert.Equal((48, 48), (LedIcon.Render(LedState.Connected, LookTheme.Noir, 32, 1.5).PixelWidth, LedIcon.Render(LedState.Connected, LookTheme.Noir, 32, 1.5).PixelHeight));
        });
    }

    [Fact]
    public void The_panel_reads_the_state_and_the_mode_from_the_snapshot()
    {
        StatusSnapshot on = new("1", false, null, "p", 0, "claude-code 2", null, null, 1, null, "e", true, null, null);
        Assert.Equal(StatusWindow.PanelState.Connected, StatusWindow.StateOf(on));
        Assert.Equal(StatusWindow.PanelState.Waiting, StatusWindow.StateOf(on with { Client = null }));
        Assert.Equal(StatusWindow.PanelState.Paused, StatusWindow.StateOf(on with { Paused = true }));
        Assert.Equal(0, StatusWindow.ModeIndex("Heimdall · set by Revit"));
        Assert.Equal(1, StatusWindow.ModeIndex("Loki · set by claude-code"));
        Assert.Equal(-1, StatusWindow.ModeIndex(null));
    }

    [Fact]
    public void Every_window_is_plain_and_has_exactly_one_orange_action_at_most()
    {
        OnSta(() =>
        {
            var host = new PanelHost();
            foreach (RiftWindow w in new RiftWindow[] { new StatusWindow(host, IntPtr.Zero), new HistoryWindow(host, IntPtr.Zero), new ToolsWindow(ToolCatalog.Load(), IntPtr.Zero) })
            {
                Assert.Equal(WindowStyle.None, w.WindowStyle);
                Assert.True(w.AllowsTransparency);
                w.RenderNow();
                int orange = Count(w, d => d is Button && d is Control c && c.Background is SolidColorBrush s && s.Color == Color.FromRgb(0xFE, 0x71, 0x47));
                Assert.True(orange <= 1, w.Title + ": " + orange + " orange actions");
                Assert.StartsWith("RIFT — ", w.Title, StringComparison.Ordinal);
                Assert.Equal(0, Count(w, d => d is UIElement u && u.Effect is not null));
                w.Close();
            }
        });
    }

    [Fact]
    public void The_panel_keeps_every_function_of_the_status_window_behind_its_fold()
    {
        OnSta(() =>
        {
            var host = new PanelHost();
            var w = new StatusWindow(host, IntPtr.Zero) { DetailsOpen = true };
            w.RenderNow();
            string[] names = Names(w);
            foreach (string verb in new[] { "Pause", "History", "Heimdall", "Loki", "Activity card off", "Tools", "Copy log path", "close", "Close" })
            {
                Assert.Contains(names, n => n.StartsWith(verb, StringComparison.Ordinal));
            }
            w.Close();
        });
    }

    private static int Count(DependencyObject root, Func<DependencyObject, bool> match)
    {
        int n = match(root) ? 1 : 0;
        foreach (object child in LogicalTreeHelper.GetChildren(root))
        {
            if (child is DependencyObject d)
            {
                n += Count(d, match);
            }
        }
        if (root is Button { Template: not null } b)
        {
            b.ApplyTemplate();
            if (VisualTreeHelper.GetChildrenCount(b) > 0)
            {
                n += Count(VisualTreeHelper.GetChild(b, 0), match);
            }
        }
        return n;
    }

    private static string[] Names(DependencyObject root)
    {
        var list = new System.Collections.Generic.List<string>();
        void Walk(DependencyObject d)
        {
            string name = System.Windows.Automation.AutomationProperties.GetName(d);
            if (d is System.Windows.Controls.Primitives.ButtonBase && !string.IsNullOrEmpty(name))
            {
                list.Add(name);
            }
            foreach (object child in LogicalTreeHelper.GetChildren(d))
            {
                if (child is DependencyObject c)
                {
                    Walk(c);
                }
            }
        }
        Walk(root);
        return list.ToArray();
    }

    private sealed class PanelHost : IUiHost
    {
        public Rift.Core.Activity.ActivityLog Log { get; } = new();

        public StatusSnapshot Status() => new("1.0.1", false, null, "rift-1", 3, "claude-code 2.0", DateTimeOffset.UtcNow,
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
