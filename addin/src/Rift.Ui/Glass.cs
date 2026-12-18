// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Windows;
using System.Windows.Media;
using Trace = System.Diagnostics.Trace;

namespace Rift.Ui;

/// <summary>
/// RIFT's copy of NORN Core's NornGlass (same file, same key, same values, same calculation): the "opacity" preference of
/// design I, shared by every NORN plugin and RIFT: the opacity of the body of a plain window
/// (<c>Brush.WindowBody</c>, 30-100 %), applied while windows are open (proposal D of
/// DESIGN Research/2026-12_Identite-visuelle/Propositions_Verre: a translucent body carrying the resin relief, a denser
/// band under the opacity icon and the cross, resin blocks that stay as opaque as their text needs).
/// <list type="bullet">
/// <item>Body: <see cref="BodyAlpha"/> = value / 100, never under <see cref="Floor"/> (30 %). No text should sit straight
/// on a translucent body (rule of proposal D): a footer goes in a resin block or rail; a text that still does gets a
/// veil of the body's colour (<c>Brush.TextVeil</c>, NORN Core's NornTextVeil), as dense as its contrast needs.</item>
/// <item>Band (<c>Brush.WindowBand</c>, top of the window: opacity icon, cross): at least <see cref="BandMin"/> (82 %).</item>
/// <item>Resin blocks (<c>Brush.Resin</c>): <see cref="ResinAlpha"/> = the larger of the body opacity and the lowest
/// opacity that keeps text-1..3 and the four statuses at 4.5:1 (plus a margin for the relief) over a black or a white
/// Revit view, computed for the palette shown (at the default 72 %: Noir 83 %, Sable 72 %; at the floor 30 %: Noir 94 %,
/// Sable 87 %). Calculation in NORN Core's docs/design-i.md §8.</item>
/// </list>
/// Text, the yellow action, statuses and the cross are never made transparent.
/// <para>
/// Stored in <c>%LOCALAPPDATA%\NORN\design.json</c> (<c>{"windowOpacity": 72}</c>), read tolerantly (missing or broken
/// file: <see cref="Default"/>), written atomically (temporary file then move). Each plugin compiles its own copy of
/// this class: a change made in one plugin reaches the others through the file (watched), and the open windows of
/// every plugin follow.
/// </para>
/// </summary>
public static class Glass
{
    /// <summary>Opacity when nothing is stored: 100 %, opaque (design J, as NORN Core).</summary>
    public const int Default = 100;

    /// <summary>Lowest body opacity (proposal D's slider runs 30..100 %).</summary>
    public const int Floor = 30;

    public const int Maximum = 100;

    /// <summary>Lowest opacity of the band under the opacity icon and the cross (82 % in proposal D).</summary>
    public const double BandMin = 0.82;

    /// <summary>
    /// Contrast the block opacity is computed for, from the flat colours of the palette: 4.5:1 (WCAG AA) plus the
    /// palette's <c>Glass.ContrastMargin</c> for the resin relief drawn under text (checked on renders by the tests).
    /// </summary>
    public const double TargetContrast = 4.5;
    /// <summary>Name of the value in design.json.</summary>
    public const string JsonKey = "windowOpacity";

    private static readonly object Gate = new();
    private static int? _opacity;
    private static string? _path;
    private static Timer? _saveTimer;
    private static Timer? _reloadTimer;
    private static FileSystemWatcher? _watcher;
    private static bool _persist = true;
    private static long _lastLocalSet = long.MinValue / 2;

    /// <summary>Raised after <see cref="Opacity"/> changed (any thread).</summary>
    public static event EventHandler? Changed;

    /// <summary>
    /// The preference file. Default <c>%LOCALAPPDATA%\NORN\design.json</c>; tests point it elsewhere before any use.
    /// </summary>
    public static string PreferencePath
    {
        get
        {
            lock (Gate)
                return _path ??= Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NORN", "design.json");
        }
        set
        {
            lock (Gate)
            {
                _path = value;
                _opacity = null;
                _watcher?.Dispose();
                _watcher = null;
            }
        }
    }

    /// <summary>False: <see cref="Set"/> changes the open windows but writes nothing (tests).</summary>
    public static bool Persist
    {
        get { lock (Gate) return _persist; }
        set { lock (Gate) _persist = value; }
    }

    /// <summary>Current opacity of the window body, <see cref="Floor"/>..<see cref="Maximum"/>; read from the file once.</summary>
    public static int Opacity
    {
        get
        {
            lock (Gate)
            {
                if (_opacity is null)
                {
                    _opacity = Clamp(Read(PreferencePath));
                    Watch();
                }
                return _opacity.Value;
            }
        }
    }

    /// <summary>The value brought within <see cref="Floor"/>..<see cref="Maximum"/>.</summary>
    public static int Clamp(int value) => value < Floor ? Floor : value > Maximum ? Maximum : value;

    /// <summary>Alpha of the window body (0.30..1).</summary>
    public static double BodyAlpha(int value) => Clamp(value) / 100.0;

    /// <summary>
    /// Alpha of the band under the opacity icon and the cross, drawn over the body so that both together are at least
    /// <see cref="BandMin"/> opaque (0 when the body alone is enough).
    /// </summary>
    public static double BandAlpha(int value)
    {
        var body = BodyAlpha(value);
        return body >= BandMin ? 0.0 : 1.0 - (1.0 - BandMin) / (1.0 - body);
    }

    /// <summary>Alpha of the resin blocks for this palette: never under what their text needs, never under the body.</summary>
    public static double ResinAlpha(ResourceDictionary palette, int value)
    {
        var body = BodyAlpha(value);
        return Math.Max(body, MinResinAlpha(palette, body));
    }

    /// <summary>
    /// Lowest block opacity (by 1 %) that keeps every text colour (text-1..3, the four statuses) at
    /// <see cref="TargetContrast"/>:1 or more on a block (top surface-2, bottom surface-1) laid on the body (top
    /// surface-1, bottom bed) at <paramref name="bodyAlpha"/>, over a black and over a white Revit view.
    /// </summary>
    public static double MinResinAlpha(ResourceDictionary palette, double bodyAlpha)
    {
        Color[] texts = Colors(palette, "Color.Text1", "Color.Text2", "Color.Text3", "Color.StatusOk", "Color.StatusWarn",
            "Color.StatusDanger", "Color.StatusInfo");
        Color[] resins = Colors(palette, "Color.Surface2", "Color.Surface1", "Color.ResinDeep");
        Color[] bodies = Colors(palette, "Color.Surface1", "Color.Bed");
        if (texts.Length == 0 || resins.Length == 0 || bodies.Length == 0)
            return 1.0;
        Color[] views = [System.Windows.Media.Colors.Black, System.Windows.Media.Colors.White];
        var target = TargetContrast + (palette["Glass.ContrastMargin"] is double margin ? margin : 0.5);
        for (var step = 0; step <= 100; step++)
        {
            var alpha = step / 100.0;
            var ok = true;
            foreach (var view in views)
                foreach (var body in bodies)
                {
                    var under = Mix(body, view, bodyAlpha);
                    foreach (var resin in resins)
                    {
                        var face = Mix(resin, under, alpha);
                        foreach (var text in texts)
                            if (Contrast(text, face) < target)
                                ok = false;
                    }
                }
            if (ok)
                return alpha;
        }
        return 1.0;
    }

    /// <summary>
    /// Alpha of the veil (surface-1) that NORN Core's NornTextVeil lays under a text sitting straight on the body:
    /// the lowest (by 1 %) for which every text colour keeps 4.5:1 (+ 0.2) on veil + body over black and white;
    /// 0 when the body alone is enough (at 100 % always).
    /// </summary>
    public static double VeilAlpha(ResourceDictionary palette, int value)
    {
        var bodyAlpha = BodyAlpha(value);
        Color[] texts = Colors(palette, "Color.Text1", "Color.Text2", "Color.Text3", "Color.StatusOk", "Color.StatusWarn",
            "Color.StatusDanger", "Color.StatusInfo");
        Color[] bodies = Colors(palette, "Color.Surface1", "Color.Bed");
        if (texts.Length == 0 || bodies.Length == 0)
            return 0.0;
        var veil = bodies[0];
        Color[] views = [System.Windows.Media.Colors.Black, System.Windows.Media.Colors.White];
        for (var step = 0; step <= 100; step++)
        {
            var alpha = step / 100.0;
            var ok = true;
            foreach (var view in views)
                foreach (var body in bodies)
                {
                    var face = Mix(veil, Mix(body, view, bodyAlpha), alpha);
                    foreach (var text in texts)
                        if (Contrast(text, face) < TargetContrast + 0.2)
                            ok = false;
                }
            if (ok)
                return alpha;
        }
        return 1.0;
    }

    /// <summary>WCAG contrast ratio of two opaque colours.</summary>
    public static double Contrast(Color a, Color b)
    {
        double la = Luminance(a), lb = Luminance(b);
        return (Math.Max(la, lb) + 0.05) / (Math.Min(la, lb) + 0.05);
    }

    /// <summary>WCAG relative luminance.</summary>
    public static double Luminance(Color c) => 0.2126 * Linear(c.R) + 0.7152 * Linear(c.G) + 0.0722 * Linear(c.B);

    private static double Linear(byte channel)
    {
        var v = channel / 255.0;
        return v <= 0.03928 ? v / 12.92 : Math.Pow((v + 0.055) / 1.055, 2.4);
    }

    /// <summary><paramref name="top"/> (its own alpha ignored) at <paramref name="alpha"/> over an opaque colour.</summary>
    public static Color Mix(Color top, Color under, double alpha) => Color.FromRgb(
        (byte)Math.Round(top.R * alpha + under.R * (1 - alpha)),
        (byte)Math.Round(top.G * alpha + under.G * (1 - alpha)),
        (byte)Math.Round(top.B * alpha + under.B * (1 - alpha)));

    private static Color[] Colors(ResourceDictionary palette, params string[] keys)
    {
        var list = new System.Collections.Generic.List<Color>();
        foreach (var key in keys)
            if (palette[key] is Color color)
                list.Add(color);
        return [.. list];
    }
    /// <summary>
    /// Changes the opacity of every open NORN window of this plugin at once and, unless <see cref="Persist"/> is false,
    /// saves it (debounced 300 ms) so that the other plugins follow.
    /// </summary>
    public static void Set(int value)
    {
        var clamped = Clamp(value);
        bool persist;
        lock (Gate)
        {
            _ = Opacity; // loads the stored value first, so a later lazy load cannot overwrite this one
            if (_opacity == clamped)
                return;
            _opacity = clamped;
            _lastLocalSet = Environment.TickCount64;
            persist = _persist;
        }
        if (persist)
            ScheduleSave(clamped);
        Notify(clamped);
    }

    // ----- Persistence -----

    /// <summary>
    /// Reads the stored opacity, tolerantly: a missing, empty, locked or broken file, or a value that is not a number,
    /// gives <see cref="Default"/>. The value is clamped to 0..100 (the floor is applied by <see cref="Clamp"/>).
    /// </summary>
    public static int Read(string path)
    {
        try
        {
            if (!File.Exists(path))
                return Default;
            var node = JsonNode.Parse(File.ReadAllText(path));
            if (node is JsonObject obj && obj[JsonKey] is JsonValue v)
            {
                if (v.TryGetValue<int>(out var i))
                    return Math.Max(0, Math.Min(100, i));
                if (v.TryGetValue<double>(out var d) && !double.IsNaN(d))
                    return (int)Math.Round(Math.Max(0, Math.Min(100, d)));
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException
                                       or FormatException or ArgumentException or NotSupportedException)
        {
            // Broken or unreadable: the default, the file is left as it is (rewritten at the next change).
        }
        return Default;
    }

    /// <summary>
    /// Writes the opacity into the file, keeping its other values (a broken file is replaced), atomically: a temporary
    /// file in the same folder, then a move over the old one. Returns false when it could not be written.
    /// </summary>
    public static bool Write(string path, int value)
    {
        string? temp = null;
        try
        {
            var folder = Path.GetDirectoryName(Path.GetFullPath(path))!;
            Directory.CreateDirectory(folder);
            JsonObject obj;
            try
            {
                obj = File.Exists(path) && JsonNode.Parse(File.ReadAllText(path)) is JsonObject existing ? existing : new JsonObject();
            }
            catch (Exception ex) when (ex is JsonException or IOException or InvalidOperationException)
            {
                obj = new JsonObject();
            }
            obj[JsonKey] = Math.Max(0, Math.Min(100, value));
            temp = Path.Combine(folder, $".{Path.GetFileName(path)}.{Guid.NewGuid():N}.tmp");
            File.WriteAllText(temp, obj.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            File.Move(temp, path, overwrite: true);
            temp = null;
            return true;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or NotSupportedException or ArgumentException)
        {
            Trace.WriteLine($"transparency not saved: {ex.GetType().Name} — {ex.Message}");
            return false;
        }
        finally
        {
            if (temp is not null)
            {
                try { File.Delete(temp); } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
            }
        }
    }

    private static void ScheduleSave(int value)
    {
        lock (Gate)
        {
            _saveTimer?.Dispose();
            var path = PreferencePath;
            _saveTimer = new Timer(_ =>
            {
                if (Write(path, value))
                    lock (Gate)
                        Watch();
            }, null, 300, Timeout.Infinite);
        }
    }

    // Another plugin (another copy of this class) wrote the file: take its value. Called under Gate.
    private static void Watch()
    {
        if (_watcher is not null)
            return;
        try
        {
            var full = Path.GetFullPath(PreferencePath);
            var folder = Path.GetDirectoryName(full);
            if (folder is null || !Directory.Exists(folder))
                return; // created by the first save, which calls Watch again
            var watcher = new FileSystemWatcher(folder, Path.GetFileName(full))
            {
                NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName | NotifyFilters.Size,
            };
            watcher.Changed += OnFileEvent;
            watcher.Created += OnFileEvent;
            watcher.Renamed += OnFileEvent;
            watcher.EnableRaisingEvents = true;
            _watcher = watcher;
        }
        catch (Exception ex) when (ex is IOException or ArgumentException or UnauthorizedAccessException or PlatformNotSupportedException)
        {
            // No live sync between plugins: each still reads the file when it first opens a window.
            Trace.WriteLine($"transparency not watched: {ex.GetType().Name} — {ex.Message}");
        }
    }

    private static void OnFileEvent(object sender, FileSystemEventArgs e)
    {
        lock (Gate)
        {
            _reloadTimer?.Dispose();
            _reloadTimer = new Timer(_ => Reload(), null, 150, Timeout.Infinite);
        }
    }

    /// <summary>Reads the file again and applies its value if it differs (also used by tests).</summary>
    internal static void Reload()
    {
        int value;
        lock (Gate)
        {
            // A file event that follows this plugin's own recent change carries an older value: ignore it.
            if (!File.Exists(PreferencePath) || Environment.TickCount64 - _lastLocalSet < 1000)
                return;
            value = Clamp(Read(PreferencePath));
            if (_opacity == value)
                return;
            _opacity = value;
        }
        Notify(value);
    }

    private static void Notify(int value)
    {
        UiGuard.Run("glass apply", () => Look.GlassAll(value));
        UiGuard.Run("glass changed handler", () => Changed?.Invoke(null, EventArgs.Empty));
    }

    // ----- Brushes -----

    /// <summary>
    /// The dictionary merged last into every RIFT window (<see cref="Look.Attach"/>): <c>Brush.WindowBody</c>
    /// and <c>Brush.Resin</c> of the palette, copied with their opacity set (the copies are frozen), and
    /// <c>Brush.WindowBand</c> (surface-1 over the top of the window, fading out under the line of the cross).
    /// </summary>
    public static ResourceDictionary Overlay(ResourceDictionary palette, int value)
    {
        var overlay = new ResourceDictionary();
        Put(overlay, palette, "Brush.WindowBody", BodyAlpha(value));
        Put(overlay, palette, "Brush.Resin", ResinAlpha(palette, value));
        var band = BandAlpha(value);
        var surface = palette["Color.Surface1"] is Color s ? s : System.Windows.Media.Colors.Black;
        var bandBrush = new LinearGradientBrush { StartPoint = new Point(0, 0), EndPoint = new Point(0, 1) };
        bandBrush.GradientStops.Add(new GradientStop(Color.FromArgb((byte)Math.Round(band * 255), surface.R, surface.G, surface.B), 0));
        bandBrush.GradientStops.Add(new GradientStop(Color.FromArgb((byte)Math.Round(band * 255), surface.R, surface.G, surface.B), 0.78));
        bandBrush.GradientStops.Add(new GradientStop(Color.FromArgb(0, surface.R, surface.G, surface.B), 1));
        bandBrush.Freeze();
        overlay["Brush.WindowBand"] = bandBrush;
        var veil = new SolidColorBrush(Color.FromArgb((byte)Math.Round(VeilAlpha(palette, value) * 255), surface.R, surface.G, surface.B));
        veil.Freeze();
        overlay["Brush.TextVeil"] = veil;
        return overlay;
    }
    private static void Put(ResourceDictionary overlay, ResourceDictionary palette, string key, double alpha)
    {
        if (palette[key] is not Brush brush)
            return;
        var copy = brush.CloneCurrentValue();
        copy.Opacity = brush.Opacity * alpha;
        if (copy.CanFreeze)
            copy.Freeze();
        overlay[key] = copy;
    }
}
