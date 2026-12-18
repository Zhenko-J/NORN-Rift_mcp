// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.IO;
using System.Windows;
using System.Windows.Documents;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Rift.Ui;

/// <summary>The two themes of design J: Sable under Revit's light theme, Noir under its dark theme.</summary>
public enum LookTheme
{
    Sable,
    Noir,
}

/// <summary>
/// Design J (December 2026, after design I of ADR-029 revision 2026-12-10): the theme dictionaries <c>Design/tokens.xaml</c>, <c>Design/Theme.Noir.xaml</c> and
/// <c>Design/Theme.Sable.xaml</c> (same keys in both themes), embedded and read with <see cref="XamlReader.Parse(string)"/>:
/// no BAML and no <c>pack://</c> URI, both unsafe in the isolated load context (ADR-023). Every RIFT window merges the tokens
/// and one theme into its own resources and reads the roles by <c>DynamicResource</c>; <see cref="Set"/> swaps the theme of
/// every open window at once (Revit's <c>ThemeChanged</c>). Replaces <see cref="Theme"/> (Z_D01), which stays for reference.
/// A fourth dictionary carries the opacity preference shared with the NORN plugins (<see cref="Glass"/>,
/// <c>%LOCALAPPDATA%\NORN\design.json</c>): the window canvas and the cards, with their opacity set.
/// </summary>
public static class Look
{
    public const string TokensFile = "tokens.xaml";
    public const string NoirFile = "Theme.Noir.xaml";
    public const string SableFile = "Theme.Sable.xaml";

    /// <summary>RIFT's own implicit styles of stock controls (scroll bar, tooltip), merged after the theme.</summary>
    public const string ControlsFile = "Rift.Controls.xaml";

    private static readonly List<WeakReference<FrameworkElement>> s_roots = new();

    // Every attached root, pinned themes included: all follow the opacity preference (Glass).
    private static readonly List<WeakReference<FrameworkElement>> s_glassRoots = new();
    private static readonly object s_gate = new();
    private static LookTheme s_current = LookTheme.Sable;

    /// <summary>Raised after <see cref="Set"/> changed the theme (on the caller's thread).</summary>
    public static event Action<LookTheme>? Changed;

    /// <summary>The theme of Revit's interface as last reported by the host; Sable until then.</summary>
    public static LookTheme Current
    {
        get
        {
            lock (s_gate)
            {
                return s_current;
            }
        }
    }

    /// <summary>Folder of the fonts shipped beside Rift.Ui.dll (OFL, see THIRD_PARTY.md).</summary>
    public const string FontsFolder = "Fonts";

    private static FontFamily? s_ui;
    private static FontFamily? s_mono;

    /// <summary>
    /// Urbanist (design J), read from <c>Fonts/</c> beside Rift.Ui.dll through a file URI (no <c>pack://</c> in the isolated
    /// load context, ADR-023); Segoe UI when the files are missing.
    /// </summary>
    public static FontFamily Font => s_ui ??= Family("Urbanist-Medium.ttf", "Urbanist", "Segoe UI");

    /// <summary>Space Mono for paths and codes, from the same folder; Consolas when missing.</summary>
    public static FontFamily MonoFont => s_mono ??= Family("SpaceMono-Regular.ttf", "Space Mono", "Consolas");

    /// <summary>The font folder beside the assembly, or null (tests from another folder, a stripped install).</summary>
    internal static string? FontDirectory()
    {
        try
        {
            string? dir = Path.GetDirectoryName(typeof(Look).Assembly.Location);
            return string.IsNullOrEmpty(dir) ? null : Path.Combine(dir, FontsFolder);
        }
        catch (Exception ex) when (ex is ArgumentException or IOException or NotSupportedException)
        {
            return null;
        }
    }

    private static FontFamily Family(string probe, string name, string fallback)
    {
        string? dir = FontDirectory();
        if (dir is not null && File.Exists(Path.Combine(dir, probe)))
        {
            return new FontFamily(new Uri(dir + Path.DirectorySeparatorChar), "./#" + name + ", " + fallback);
        }
        return new FontFamily(name + ", " + fallback);
    }

    /// <summary>The shared dictionary with the shipped fonts in place of the fallbacks of the file.</summary>
    public static ResourceDictionary Tokens()
    {
        ResourceDictionary tokens = Parse(TokensFile);
        tokens["Font.Ui"] = Font;
        tokens["Font.Display"] = Font;
        tokens["Font.Mono"] = MonoFont;
        return tokens;
    }

    /// <summary>The text of an embedded design file.</summary>
    public static string Xaml(string file)
    {
        using Stream stream = typeof(Look).Assembly.GetManifestResourceStream("Rift.Ui.Design." + file)
            ?? throw new InvalidOperationException("design file not embedded: " + file);
        using var reader = new StreamReader(stream);
        return reader.ReadToEnd();
    }

    /// <summary>A fresh dictionary parsed from an embedded design file (one per window: styles belong to their thread).</summary>
    public static ResourceDictionary Parse(string file) => (ResourceDictionary)XamlReader.Parse(Xaml(file));

    public static ResourceDictionary Palette(LookTheme theme) => Parse(theme == LookTheme.Noir ? NoirFile : SableFile);

    /// <summary>
    /// Merges the tokens and the current theme into <paramref name="root"/> and makes it follow <see cref="Set"/>;
    /// <paramref name="fixedTheme"/> pins a theme (the off-Revit renderings) and does not follow.
    /// </summary>
    public static void Attach(FrameworkElement root, LookTheme? fixedTheme = null)
    {
        ArgumentNullException.ThrowIfNull(root);
        root.Resources.MergedDictionaries.Add(Tokens());
        root.Resources.MergedDictionaries.Add(Palette(fixedTheme ?? Current));
        root.Resources.MergedDictionaries.Add(Parse(ControlsFile));
        // Fourth: the opacity preference (Glass), body and resin copies with their opacity set; rebuilt by Swap and GlassAll.
        root.Resources.MergedDictionaries.Add(Glass.Overlay(root.Resources.MergedDictionaries[1], Glass.Opacity));
        root.SetResourceReference(TextElement.FontFamilyProperty, "Font.Ui");
        lock (s_gate)
        {
            s_glassRoots.RemoveAll(w => !w.TryGetTarget(out _));
            s_glassRoots.Add(new WeakReference<FrameworkElement>(root));
            if (fixedTheme is null)
            {
                s_roots.RemoveAll(w => !w.TryGetTarget(out _));
                s_roots.Add(new WeakReference<FrameworkElement>(root));
            }
        }
    }

    /// <summary>
    /// Applies the opacity preference <paramref name="value"/> to every attached root, on its own thread (called by
    /// <see cref="Glass.Set"/> and when another plugin changed the shared file). Never throws.
    /// </summary>
    internal static void GlassAll(int value)
    {
        List<FrameworkElement> roots = new();
        lock (s_gate)
        {
            foreach (WeakReference<FrameworkElement> w in s_glassRoots)
            {
                if (w.TryGetTarget(out FrameworkElement? root))
                {
                    roots.Add(root);
                }
            }
        }
        foreach (FrameworkElement root in roots)
        {
            try
            {
                if (root.Dispatcher.CheckAccess())
                {
                    ApplyGlass(root, value);
                }
                else if (!root.Dispatcher.HasShutdownStarted)
                {
                    root.Dispatcher.BeginInvoke(new Action(() => UiGuard.Run("glass", () => ApplyGlass(root, value))));
                }
            }
            catch (Exception ex) when (ex is not OutOfMemoryException)
            {
                UiGuard.Log("ui: glass/theme apply failed: " + ex.GetType().Name + ": " + ex.Message);
            }
        }
    }

    private static void ApplyGlass(FrameworkElement root, int value)
    {
        IList<ResourceDictionary> merged = root.Resources.MergedDictionaries;
        if (merged.Count >= 4)
        {
            merged[3] = Glass.Overlay(merged[1], value);
        }
    }

    /// <summary>Switches every attached window to <paramref name="theme"/>, without closing anything. Never throws.</summary>
    public static void Set(LookTheme theme)
    {
        List<FrameworkElement> roots = new();
        lock (s_gate)
        {
            if (s_current == theme)
            {
                return;
            }
            s_current = theme;
            foreach (WeakReference<FrameworkElement> w in s_roots)
            {
                if (w.TryGetTarget(out FrameworkElement? root))
                {
                    roots.Add(root);
                }
            }
        }
        foreach (FrameworkElement root in roots)
        {
            try
            {
                if (root.Dispatcher.CheckAccess())
                {
                    Swap(root, theme);
                }
                else
                {
                    root.Dispatcher.BeginInvoke(new Action(() => UiGuard.Run("theme swap", () => Swap(root, theme))));
                }
            }
            catch (Exception ex) when (ex is not OutOfMemoryException)
            {
                UiGuard.Log("ui: glass/theme apply failed: " + ex.GetType().Name + ": " + ex.Message);
            }
        }
        UiGuard.Run("theme changed handler", () => Changed?.Invoke(theme));
    }

    /// <summary>Replaces the theme dictionary of one root (the second merged dictionary, after the tokens).</summary>
    internal static void Swap(FrameworkElement root, LookTheme theme)
    {
        IList<ResourceDictionary> merged = root.Resources.MergedDictionaries;
        ResourceDictionary next = Palette(theme);
        if (merged.Count >= 2)
        {
            merged[1] = next;
        }
        else
        {
            merged.Add(next);
        }
        ApplyGlass(root, Glass.Opacity);
    }

    /// <summary>
    /// The RIFT icon of the kit (resin face, nothing under it) at <paramref name="px"/> device-independent pixels and the
    /// monitor's <paramref name="scale"/>: the smallest kit image at least that size, resampled once, frozen. <paramref name="flat"/>
    /// takes the flat 16 px drawing (the ribbon's small images).
    /// </summary>
    public static BitmapSource Icon(int px, double scale = 1.0, bool flat = false) => Icon(KitRift, px, scale, flat);

    /// <summary>Kit id of the RIFT icon.</summary>
    public const string KitRift = "rift";

    /// <summary>Kit id of the mode button when no working mode is chosen (2026-12-10).</summary>
    public const string KitModeNone = "rift-mode-none";

    /// <summary>Kit id of the mode button in Heimdall (2026-12-10).</summary>
    public const string KitModeHeimdall = "rift-mode-heimdall";

    /// <summary>Kit id of the mode button in Loki (2026-12-10).</summary>
    public const string KitModeLoki = "rift-mode-loki";

    /// <summary>Kit id of the history button (2026-12-10).</summary>
    public const string KitHistory = "rift-history";

    /// <summary>
    /// A kit icon by id (<see cref="KitRift"/>, <see cref="KitModeNone"/>...): same choice of file as the RIFT icon,
    /// <c>&lt;id&gt;-32/-64/-128.png</c> or <c>&lt;id&gt;-16-flat(.png|@2x.png)</c>, embedded from Design/Icons.
    /// </summary>
    public static BitmapSource Icon(string id, int px, double scale = 1.0, bool flat = false)
    {
        ArgumentException.ThrowIfNullOrEmpty(id);
        ArgumentOutOfRangeException.ThrowIfNegativeOrZero(px);
        scale = scale is > 0 and <= 4 ? scale : 1.0;
        int size = Math.Max(1, (int)Math.Round(px * scale));
        string file = flat
            ? (size <= 16 ? id + "-16-flat.png" : id + "-16-flat@2x.png")
            : size <= 32 ? id + "-32.png" : size <= 64 ? id + "-64.png" : id + "-128.png";
        BitmapSource source = Png(file);
        double dpi = 96.0 * size / px;
        var visual = new DrawingVisual();
        RenderOptions.SetBitmapScalingMode(visual, BitmapScalingMode.HighQuality);
        using (DrawingContext dc = visual.RenderOpen())
        {
            dc.DrawImage(source, new Rect(0, 0, px, px));
        }
        var bitmap = new RenderTargetBitmap(size, size, dpi, dpi, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        bitmap.Freeze();
        return bitmap;
    }

    /// <summary>An embedded kit PNG, decoded from the resource stream (never <c>pack://</c>).</summary>
    internal static BitmapSource Png(string file)
    {
        using Stream stream = typeof(Look).Assembly.GetManifestResourceStream("Rift.Ui.Icons." + file)
            ?? throw new InvalidOperationException("icon not embedded: " + file);
        var decoder = new PngBitmapDecoder(stream, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
        BitmapFrame frame = decoder.Frames[0];
        frame.Freeze();
        return frame;
    }
}
