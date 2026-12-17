// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Windows.Media;

using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Events;

using Rift.Core;
using Rift.Core.Logging;
using Rift.Ui;

namespace Rift.Revit.Ui;

/// <summary>
/// The RIFT panel of the shared NORN tab (ADR-028 §7), built on the isolated side (ADR-029 §1): a
/// <see cref="PushButtonData"/> names its command by assembly path and class name only, so the commands stay in the
/// bootstrap while images and layout live here. Every button has an icon (no blank slot), inked for Revit's light or dark
/// theme and repainted when the theme changes; an icon that cannot be drawn never costs its button. "Probe Python" is a
/// development tool shown only with <c>developer: true</c> in <c>config.json</c>.
/// Design I (2026-12-10): the server button is the state button with three LEDs (connected, paused, off), the Status
/// button — the RIFT panel — carries the RIFT icon of the kit (resin face at 32 px, flat drawing at 16 px), the mode
/// button one kit image per state (rift-mode-none, rift-mode-heimdall, rift-mode-loki) and history the rift-history
/// kit image (2026-12-10); only "probe python" keeps its line pictogram; no accent in the ribbon. Revit's interface theme also switches the windows
/// between Sable (light) and Noir (dark), live (<see cref="Look.Set"/>).
/// </summary>
internal static partial class Ribbon
{
    // Texts of the buttons (UI gate 1, voice Z_D01: lower case, no final period). The bold title of a tooltip is the
    // button's ItemText, shown by Revit itself: the tooltip does not repeat it.
    internal const string ServerOnText = "server\non";
    internal const string PausedText = "paused";
    internal const string ServerOnTip = "the assistant can reach this model\nclick to pause it";
    internal static string PausedTip(string at) => "paused by you at " + at + " · every call gets PAUSED\nclick to resume";
    internal const string ServerLong =
        "pausing refuses every assistant call with PAUSED before anything runs\n"
        + "a call already running is allowed to finish; queued calls are cancelled\n"
        + "Revit always starts with the server on: the pause is not remembered\n"
        + "nothing in the model changes when you pause or resume";
    internal const string PausedLong =
        "while paused the assistant holds no lease and no queued job runs\n"
        + "resuming lets its next call through; it does not replay refused calls";
    internal const string StatusTip = "who is connected, since when, and where the log is";
    internal const string StatusLong =
        "shows the add-in version, the server state, the pipe, the client holding the lease, the last refusal and the script engine\n"
        + "holds the pause, the activity card switch, the tool catalogue and copies the log path: the add-in never opens a program";
    internal const string HistoryTip = "what the assistant asked for during this session";
    internal const string HistoryLong =
        "one line per call: time, tool, result, code and duration, with what a kept change added, modified or deleted\n"
        + "never the script text and never model values; the history is not kept once Revit closes";
    internal const string NoModeText = "no\nmode";
    internal const string ModeTip = "the working mode of the assistant: Heimdall or Loki; click to switch";
    internal const string ModeLong =
        "Heimdall: every change is dry-run first, and the assistant asks you in the chat before deleting, closing or synchronising\n"
        + "Loki: minimum guards, changes are kept at once; the assistant can also switch it when you ask in the chat\n"
        + "a session starts in the default_mode of config.json: Loki, unless you wrote heimdall or ask there";
    internal const string ProbeTip = "developer check of the embedded IronPython 3.4 engine";
    internal const string ProbeLong = "shown only with developer: true in config.json\nreads nothing from the model and changes nothing";

    private static readonly List<(PushButton Button, string Icon)> s_buttons = new();
    private static readonly List<(PushButton Button, string Kit)> s_kitButtons = new();
    private static readonly List<string> s_kitLog = new();
    private static double s_scale = 1.0;
    private static FileLog s_log = FileLog.Null;
    private static PushButton? s_toggle;
    private static bool s_paused;
    private static bool s_started;
    private static PushButton? s_mode;
    private static string? s_modeValue;

    public static void Build(UIControlledApplication app, string bootstrapPath, bool developer, FileLog log)
    {
        s_log = log;
        Rift.Ui.UiGuard.UseLog(log);
        // Computed first: nothing between the panel's creation and its buttons may throw.
        s_scale = Scale(app.MainWindowHandle);

        // Whichever plugin of the suite loads first creates the tab; the others reuse it.
        try
        {
            app.CreateRibbonTab(Brand.RibbonTab);
        }
        catch (Autodesk.Revit.Exceptions.ArgumentException)
        {
        }
        RibbonPanel panel = app.CreateRibbonPanel(Brand.RibbonTab, Brand.RibbonPanel);
        Color ink = Ink();
        FollowTheme(log);

        // The pause (ADR-029 §2), shown as the state button of design I: three LEDs, off until the host has started.
        var toggle = new PushButtonData(Brand.Id + ".server.toggle", ServerOnText, bootstrapPath, "Rift.Addin.ServerToggleCommand")
        {
            ToolTip = ServerOnTip,
            LongDescription = ServerLong,
            AvailabilityClassName = Availability,
        };
        SetImages(toggle, Icons.Power, ink);
        s_toggle = panel.AddItem(toggle) as PushButton;
        if (s_toggle is not null)
        {
            PaintToggle(s_toggle, ink);
        }

        var status = new PushButtonData(Brand.Id + ".status", "status", bootstrapPath, "Rift.Addin.StatusCommand")
        {
            ToolTip = StatusTip,
            LongDescription = StatusLong,
            AvailabilityClassName = Availability,
        };
        // Design I: the RIFT panel carries the RIFT icon of the kit, the same in both themes; the line pictogram only if
        // the kit image cannot be read.
        SetKitImages(status, Look.KitRift, Icons.Gauge, ink);
        AddKit(panel, status, Look.KitRift);

        // ADR-037 revision 2026-10-30: the working mode, switched from here or chosen in the chat; the last choice wins.
        var mode = new PushButtonData(Brand.Id + ".mode", NoModeText, bootstrapPath, "Rift.Addin.ModeCommand")
        {
            ToolTip = ModeTip,
            LongDescription = ModeLong,
            AvailabilityClassName = Availability,
        };
        // Design I (2026-12-10): three kit images, one per state (none, Heimdall, Loki); none until a mode is chosen.
        SetKitImages(mode, ModeKit(s_modeValue), s_modeValue == "loki" ? Icons.Flame : Icons.Shield, ink);
        s_mode = panel.AddItem(mode) as PushButton;

        var history = new PushButtonData(Brand.Id + ".history", "history", bootstrapPath, "Rift.Addin.HistoryCommand")
        {
            ToolTip = HistoryTip,
            LongDescription = HistoryLong,
            AvailabilityClassName = Availability,
        };
        // Design I (2026-12-10): the history icon of the kit, the same in both themes.
        SetKitImages(history, Look.KitHistory, Icons.History, ink);
        AddKit(panel, history, Look.KitHistory);

        if (developer)
        {
            var probe = new PushButtonData(Brand.Id + ".probe.python", "probe\npython", bootstrapPath, "Rift.Addin.ProbePythonCommand")
            {
                ToolTip = ProbeTip,
                LongDescription = ProbeLong,
            };
            SetImages(probe, Icons.Flask, ink);
            Add(panel, probe, Icons.Flask);
        }

        try
        {
            app.ThemeChanged += OnThemeChanged;
        }
        catch (Exception ex)
        {
            log.Write("ribbon: theme events unavailable: " + ex.Message);
        }
        log.Write("ribbon: tab=" + Brand.RibbonTab + " panel=" + Brand.RibbonPanel + " developer=" + developer
            + " scale=" + s_scale.ToString("0.##", CultureInfo.InvariantCulture) + " ink=" + ink
            + " kit=" + (s_kitLog.Count == 0 ? "none" : string.Join(",", s_kitLog)));
    }

    /// <summary>Class of the bootstrap that keeps the server and status buttons usable with no document open.</summary>
    private const string Availability = "Rift.Addin.AlwaysAvailable";

    /// <summary>
    /// Shows the pause on the toggle: text, tooltip and icon (accent "power" when on, ink "pause" when paused). API or UI
    /// thread only (a command, or <c>EnqueueUi</c>); an open tooltip refreshes on the next hover. Never throws.
    /// </summary>
    public static void SetPaused(bool paused, DateTimeOffset? sinceUtc)
    {
        s_paused = paused;
        s_started = true;
        PushButton? toggle = s_toggle;
        if (toggle is null)
        {
            return;
        }
        try
        {
            toggle.ItemText = paused ? PausedText : ServerOnText;
            toggle.ToolTip = paused
                ? PausedTip(sinceUtc?.ToLocalTime().ToString("HH:mm", CultureInfo.InvariantCulture) ?? "?")
                : ServerOnTip;
            toggle.LongDescription = paused ? PausedLong : ServerLong;
            PaintToggle(toggle, Ink());
        }
        catch (Exception ex)
        {
            s_log.Write("ribbon: pause display failed: " + ex.Message);
        }
    }

    /// <summary>
    /// Shows the working mode on its button: "Heimdall", "Loki" or "no mode", each with its kit image (rift-mode-heimdall,
    /// rift-mode-loki, rift-mode-none). API or UI thread only; never throws.
    /// </summary>
    public static void SetMode(string? mode)
    {
        s_modeValue = mode;
        PushButton? button = s_mode;
        if (button is null)
        {
            return;
        }
        try
        {
            button.ItemText = mode switch { "heimdall" => "Heimdall", "loki" => "Loki", _ => NoModeText };
            PaintMode(button, Ink());
        }
        catch (Exception ex)
        {
            s_log.Write("ribbon: mode display failed: " + ex.Message);
        }
    }

    /// <summary>
    /// The mode button's image (design I, 2026-12-10): the kit image of the state, the same in both themes. The line
    /// pictograms (shield for Heimdall and no mode, flame for Loki) stay as the fallback if a kit image cannot be read.
    /// </summary>
    private static void PaintMode(PushButton button, Color ink)
    {
        try
        {
            string kit = ModeKit(s_modeValue);
            button.LargeImage = Look.Icon(kit, 32, s_scale);
            button.Image = Look.Icon(kit, 16, s_scale, flat: true);
        }
        catch (Exception ex)
        {
            s_log.Write("ribbon: mode kit icon failed: " + ex.Message);
            string icon = s_modeValue == "loki" ? Icons.Flame : Icons.Shield;
            button.LargeImage = Icons.Render(icon, 32, s_scale, ink);
            button.Image = Icons.Render(icon, 16, s_scale, ink);
        }
    }

    /// <summary>Kit id of the mode button for a mode value: "heimdall", "loki", anything else = no mode.</summary>
    internal static string ModeKit(string? mode) => mode switch
    {
        "heimdall" => Look.KitModeHeimdall,
        "loki" => Look.KitModeLoki,
        _ => Look.KitModeNone,
    };

    /// <summary>The state button's three LEDs: off before the host started, connected, or paused (ink unused: LED colours).</summary>
    private static void PaintToggle(PushButton toggle, Color ink)
    {
        _ = ink;
        try
        {
            LedState state = !s_started ? LedState.Off : s_paused ? LedState.Paused : LedState.Connected;
            LookTheme theme = Dark() ? LookTheme.Noir : LookTheme.Sable;
            toggle.LargeImage = LedIcon.Render(state, theme, 32, s_scale);
            toggle.Image = LedIcon.Render(state, theme, 16, s_scale);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // Called from Build (the buttons after it must still be created), SetPaused and the theme event: never throws.
            s_log.Write("ribbon: toggle LEDs failed: " + ex.GetType().Name + ": " + ex.Message);
        }
    }

    /// <summary>
    /// The kit images of a button (32 px resin face, 16 px flat drawing), the same in both themes. Only when a kit image
    /// cannot be read does the button get its line pictogram (<paramref name="fallback"/>), and the log says so: before
    /// 2026-12-10 the line pictogram was set first and the kit image over it, so a silent failure left the old drawing.
    /// </summary>
    private static void SetKitImages(PushButtonData button, string kit, string fallback, Color ink)
    {
        try
        {
            button.LargeImage = Look.Icon(kit, 32, s_scale);
            button.Image = Look.Icon(kit, 16, s_scale, flat: true);
            s_kitLog.Add(kit);
        }
        catch (Exception ex)
        {
            s_log.Write("ribbon: kit icon " + kit + " failed, line pictogram " + fallback + " instead: " + ex.Message);
            SetImages(button, fallback, ink);
        }
    }

    /// <summary>Adds a button that shows a kit image and keeps it for <see cref="OnThemeChanged"/>.</summary>
    private static void AddKit(RibbonPanel panel, PushButtonData data, string kit)
    {
        if (panel.AddItem(data) is PushButton button)
        {
            s_kitButtons.Add((button, kit));
        }
    }

    /// <summary>Puts the kit images on a button again (after a theme change); never the line pictogram unless they fail.</summary>
    private static void PaintKit(PushButton button, string kit)
    {
        button.LargeImage = Look.Icon(kit, 32, s_scale);
        button.Image = Look.Icon(kit, 16, s_scale, flat: true);
    }

    /// <summary>Sable under Revit's light interface, Noir under its dark one, for every RIFT window. Never throws.</summary>
    private static void FollowTheme(FileLog log)
    {
        try
        {
            Look.Set(Dark() ? LookTheme.Noir : LookTheme.Sable);
        }
        catch (Exception ex)
        {
            log.Write("ribbon: window theme not applied: " + ex.Message);
        }
    }

    private static void Add(RibbonPanel panel, PushButtonData data, string icon)
    {
        if (panel.AddItem(data) is PushButton button)
        {
            s_buttons.Add((button, icon));
        }
    }

    private static void OnThemeChanged(object? sender, ThemeChangedEventArgs e)
    {
        FollowTheme(s_log);
        Color ink = Ink();
        foreach ((PushButton button, string icon) in s_buttons)
        {
            try
            {
                button.LargeImage = Icons.Render(icon, 32, s_scale, ink);
                button.Image = Icons.Render(icon, 16, s_scale, ink);
            }
            catch (Exception ex)
            {
                s_log.Write("ribbon: icon " + icon + " repaint failed: " + ex.Message);
            }
        }
        foreach ((PushButton button, string kit) in s_kitButtons)
        {
            try
            {
                PaintKit(button, kit);
            }
            catch (Exception ex)
            {
                s_log.Write("ribbon: kit icon " + kit + " repaint failed: " + ex.Message);
            }
        }
        if (s_mode is not null)
        {
            try
            {
                PaintMode(s_mode, ink);
            }
            catch (Exception ex)
            {
                s_log.Write("ribbon: mode repaint failed: " + ex.Message);
            }
        }
        if (s_toggle is not null)
        {
            try
            {
                PaintToggle(s_toggle, ink);
            }
            catch (Exception ex)
            {
                s_log.Write("ribbon: toggle repaint failed: " + ex.Message);
            }
        }
        s_log.Write("ribbon: theme changed, icons repainted with ink " + ink + ", windows in " + Look.Current);
    }

    /// <summary>The line pictograms' ink: dark on Revit's light theme, light on its dark theme (design I ribbon).</summary>
    private static Color Ink() => Dark() ? Icons.InkOnDark : Icons.InkOnLight;

    /// <summary>Revit's interface theme is dark (<c>UIThemeManager.CurrentTheme</c>, Revit 2024+); light when unknown.</summary>
    private static bool Dark()
    {
        try
        {
            return UIThemeManager.CurrentTheme == UITheme.Dark;
        }
        catch (Exception)
        {
            return false;
        }
    }

    private static void SetImages(PushButtonData button, string icon, Color ink)
    {
        try
        {
            button.LargeImage = Icons.Render(icon, 32, s_scale, ink);
            button.Image = Icons.Render(icon, 16, s_scale, ink);
        }
        catch (Exception ex)
        {
            // An icon must never cost its button: the button keeps its text.
            s_log.Write("ribbon: icon " + icon + " failed: " + ex.Message);
        }
    }

    /// <summary>Monitor scale of Revit's main window, else of the system (1.0 at 96 DPI); 1.0 when unknown.</summary>
    private static double Scale(IntPtr hwnd)
    {
        try
        {
            uint dpi = hwnd == IntPtr.Zero ? 0 : GetDpiForWindow(hwnd);
            if (dpi == 0)
            {
                // At OnStartup the main window may not exist yet.
                dpi = GetDpiForSystem();
            }
            return ScaleOf(dpi);
        }
        catch (Exception)
        {
            return 1.0;
        }
    }

    /// <summary>96 → 1.0, 144 → 1.5; anything outside 96..384 (0 = unknown) → 1.0.</summary>
    internal static double ScaleOf(uint dpi) => dpi is >= 96 and <= 384 ? dpi / 96.0 : 1.0;

    [LibraryImport("user32.dll")]
    private static partial uint GetDpiForWindow(IntPtr hwnd);

    [LibraryImport("user32.dll")]
    private static partial uint GetDpiForSystem();
}
