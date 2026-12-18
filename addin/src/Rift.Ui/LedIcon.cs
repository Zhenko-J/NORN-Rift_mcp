// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Rift.Ui;

/// <summary>What the ribbon's state button shows (design I): three LEDs, form and colour, readable in grey.</summary>
public enum LedState
{
    /// <summary>The server is on: the assistant can reach this model. Three full LEDs, status ok.</summary>
    Connected,

    /// <summary>Paused by the user: nothing goes through. One full LED and two hollow, status warning.</summary>
    Paused,

    /// <summary>The server did not start. Three hollow LEDs, neutral.</summary>
    Off,
}

/// <summary>
/// The 3-LED image of the ribbon's state button (design I, "Bouton d'état RIFT"), drawn on the 16 px grid of the design (colours of design J) —
/// LEDs of 4 × 4 at x = 1, 6, 11, y = 6, hollow ones 3 × 3 with a 1 px outline — and scaled to 16 or 32 px at the
/// monitor's scale. Colours: the status roles of Sable on Revit's light ribbon, of Noir on its dark ribbon; the hollow
/// neutral LED takes the design's grey for each ribbon. Pure WPF, no Revit API.
/// </summary>
public static class LedIcon
{
    /// <summary>Status ok of Sable / Noir (<c>Color.StatusOk</c>).</summary>
    public static readonly Color OkLight = Color.FromRgb(0x1F, 0x6B, 0x3F);
    public static readonly Color OkDark = Color.FromRgb(0x6F, 0xCF, 0x97);

    /// <summary>Status warning of Sable / Noir (<c>Color.StatusWarn</c>).</summary>
    public static readonly Color WarnLight = Color.FromRgb(0x75, 0x52, 0x00);
    public static readonly Color WarnDark = Color.FromRgb(0xF2, 0xC9, 0x5B);

    /// <summary>The design's neutral grey of a disconnected button, on the light and the dark ribbon.</summary>
    public static readonly Color OffLight = Color.FromRgb(0x8F, 0x86, 0x76);
    public static readonly Color OffDark = Color.FromRgb(0xA6, 0xA2, 0x98);

    public static Color ColorOf(LedState state, LookTheme theme) => (state, theme) switch
    {
        (LedState.Connected, LookTheme.Noir) => OkDark,
        (LedState.Connected, _) => OkLight,
        (LedState.Paused, LookTheme.Noir) => WarnDark,
        (LedState.Paused, _) => WarnLight,
        (_, LookTheme.Noir) => OffDark,
        _ => OffLight,
    };

    /// <summary>
    /// A frozen bitmap of <paramref name="px"/> device-independent pixels (<c>round(px × scale)</c> physical pixels), like
    /// the ribbon's other icons.
    /// </summary>
    public static BitmapSource Render(LedState state, LookTheme theme, int px, double scale = 1.0)
    {
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(px);
        scale = scale is > 0 and <= 4 ? scale : 1.0;
        int size = Math.Max(1, (int)Math.Round(px * scale));
        double dpi = 96.0 * size / px;
        double k = px / 16.0;
        var brush = new SolidColorBrush(ColorOf(state, theme));
        brush.Freeze();
        var pen = new Pen(brush, 1.0 * k);
        pen.Freeze();
        var visual = new DrawingVisual();
        using (DrawingContext dc = visual.RenderOpen())
        {
            for (int i = 0; i < 3; i++)
            {
                double x = 1 + (5 * i);
                bool full = state == LedState.Connected || (state == LedState.Paused && i == 0);
                if (full)
                {
                    dc.DrawRoundedRectangle(brush, null, new Rect(x * k, 6 * k, 4 * k, 4 * k), 1 * k, 1 * k);
                }
                else
                {
                    dc.DrawRoundedRectangle(null, pen, new Rect((x + 0.5) * k, 6.5 * k, 3 * k, 3 * k), 0.8 * k, 0.8 * k);
                }
            }
        }
        var bitmap = new RenderTargetBitmap(size, size, dpi, dpi, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        bitmap.Freeze();
        return bitmap;
    }
}
