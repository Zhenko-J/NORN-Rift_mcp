// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using System.Windows.Media.Imaging;

using Rift.Core;
using Rift.Core.Activity;
using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// The RIFT panel (UI gate 3 tranche 3, redrawn for design I): five resin blocks, one piece of information each — who
/// (icon and name), the state (LED band, one word, the document), the working mode (one Heimdall | Loki switch), the last
/// three calls with a link to History, and the single yellow action, pause or resume. Everything the Status window showed
/// before is kept behind the "details" fold: client and lease, server and add-in version, calls served, pipe and secret
/// generation, script engine, last refusal, other agents, the mode's source, the log path, the activity card switch, the
/// tool catalogue and copying the log path.
/// </summary>
public sealed class StatusWindow : RiftWindow
{
    public const int RecentMax = 3;

    private static readonly string[] s_modes = { "Heimdall", "Loki" };

    private readonly IUiHost _host;
    private string? _copied;
    private bool _details;
    private BitmapSource? _icon;

    public StatusWindow(IUiHost host, IntPtr owner)
        : base("status", owner, 380, 640, TimeSpan.FromSeconds(1))
    {
        _host = host ?? throw new ArgumentNullException(nameof(host));
    }

    /// <summary>What the panel's state block says: one word and its form, the lit LEDs and their colour.</summary>
    public enum PanelState
    {
        Connected,
        Waiting,
        Paused,
    }

    /// <summary>Opens or closes the details fold (the off-Revit renderings).</summary>
    internal bool DetailsOpen
    {
        get => _details;
        set => _details = value;
    }

    public static PanelState StateOf(StatusSnapshot s)
    {
        ArgumentNullException.ThrowIfNull(s);
        if (s.Paused)
        {
            return PanelState.Paused;
        }
        return s.Client is null ? PanelState.Waiting : PanelState.Connected;
    }

    /// <summary>0 = Heimdall, 1 = Loki, -1 = no mode yet (from the snapshot's label "Heimdall · set by …").</summary>
    public static int ModeIndex(string? mode) =>
        mode is null ? -1
        : mode.StartsWith("Heimdall", StringComparison.Ordinal) ? 0
        : mode.StartsWith("Loki", StringComparison.Ordinal) ? 1
        : -1;

    protected override object Fingerprint() => (_host.Status(), _host.Activity().Version, _copied, _details);

    protected override UIElement Build()
    {
        StatusSnapshot s = _host.Status();
        var body = new StackPanel();
        body.Children.Add(Header());
        body.Children.Add(State(s));
        body.Children.Add(Mode(s));
        body.Children.Add(Recent());
        Button pause = Lu.Primary(s.Paused ? "resume" : "pause", () =>
        {
            _host.TogglePause();
            Refresh(true);
        });
        pause.Margin = new Thickness(0, 2, 0, 12);
        body.Children.Add(pause);
        Button fold = Lu.Link(_details ? "details ↑" : "details ↓", () =>
        {
            _details = !_details;
            Refresh(true);
        });
        fold.Margin = new Thickness(4, 0, 0, 12);
        body.Children.Add(fold);
        if (_details)
        {
            body.Children.Add(Details(s));
        }
        return body;
    }

    private Border Header()
    {
        var row = new StackPanel { Orientation = Orientation.Horizontal };
        try
        {
            _icon ??= Look.Icon(40, VisualTreeHelper.GetDpi(this).DpiScaleX);
            row.Children.Add(new Image { Source = _icon, Width = 40, Height = 40, Margin = new Thickness(0, 0, 14, 0) });
        }
        catch (Exception ex) when (UiGuard.IsIconFailure(ex, "rift header"))
        {
            // The name alone if the icon cannot be decoded.
        }
        TextBlock name = Lu.Text(Brand.Product, Lu.Text1, 20, display: true, bold: true, wrap: false);
        name.VerticalAlignment = VerticalAlignment.Center;
        row.Children.Add(name);
        return Lu.Resin(row, new Thickness(16, 12, 18, 12), radius: 34);
    }

    private static Border State(StatusSnapshot s)
    {
        PanelState state = StateOf(s);
        (int lit, string key, PastilleState shape, string word) = state switch
        {
            PanelState.Paused => (10, Lu.StatusWarn, PastilleState.Paused, "paused"),
            PanelState.Waiting => (0, Lu.StatusInfo, PastilleState.Running, "waiting for an assistant"),
            _ => (30, Lu.StatusOk, PastilleState.Done, "connected"),
        };
        var stack = new StackPanel();
        stack.Children.Add(Lu.LedBand(lit, key));
        var line = new StackPanel { Orientation = Orientation.Horizontal };
        FrameworkElement mark = Lu.Status(shape, 14);
        mark.Margin = new Thickness(0, 0, 10, 0);
        line.Children.Add(mark);
        TextBlock w = Lu.Text(word, key, 20, display: true, bold: true);
        w.VerticalAlignment = VerticalAlignment.Center;
        line.Children.Add(w);
        stack.Children.Add(line);
        TextBlock doc = Lu.Text(s.Document ?? "no document open", Lu.Text2, 12, wrap: false);
        doc.Margin = new Thickness(0, 6, 0, 0);
        stack.Children.Add(doc);
        if (state == PanelState.Paused)
        {
            TextBlock since = Lu.Text("by you at " + Local(s.PausedSinceUtc) + " · every call gets PAUSED until you resume", Lu.Text3, 11);
            since.Margin = new Thickness(0, 4, 0, 0);
            stack.Children.Add(since);
        }
        return Lu.Resin(stack);
    }

    private Border Mode(StatusSnapshot s)
    {
        var stack = new StackPanel();
        // The kit image of the mode (the same as the ribbon's mode button), then the Heimdall | Loki switch.
        var row = new Grid();
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        Image? icon = KitImage(ModeKit(ModeIndex(s.Mode)), 32);
        if (icon is not null)
        {
            icon.Margin = new Thickness(6, 0, 8, 0);
            icon.VerticalAlignment = VerticalAlignment.Center;
            row.Children.Add(icon);
        }
        UniformGrid modes = Lu.Switch(s_modes, ModeIndex(s.Mode), i =>
        {
            _host.SetMode(i == 0 ? "heimdall" : "loki");
            Refresh(true);
        });
        Grid.SetColumn(modes, 1);
        row.Children.Add(modes);
        stack.Children.Add(row);
        if (ModeIndex(s.Mode) < 0)
        {
            TextBlock hint = Lu.Text("no mode · chosen in the chat: reads only until then", Lu.Text3, 11);
            hint.Margin = new Thickness(8, 8, 8, 2);
            stack.Children.Add(hint);
        }
        return Lu.Resin(stack, new Thickness(6), radius: 26);
    }

    private Border Recent()
    {
        ActivitySnapshot a = _host.Activity();
        IReadOnlyList<HistoryRow> rows = HistoryView.Rows(a).Take(RecentMax).ToArray();
        var stack = new StackPanel();
        if (rows.Count == 0)
        {
            TextBlock none = Lu.Text("no call yet", Lu.Text3, 12);
            none.Margin = new Thickness(0, 4, 0, 8);
            stack.Children.Add(none);
        }
        foreach (HistoryRow r in rows)
        {
            var grid = new Grid { Height = 32 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(52) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            TextBlock time = Lu.Text(r.Time.Length >= 5 ? r.Time[..5] : r.Time, Lu.Text3, 11.5, wrap: false);
            time.VerticalAlignment = VerticalAlignment.Center;
            time.ToolTip = r.Time;
            grid.Children.Add(time);
            TextBlock tool = Lu.Text(r.Tool, Lu.Text1, 12, wrap: false);
            tool.VerticalAlignment = VerticalAlignment.Center;
            tool.ToolTip = r.Result + (r.Code is null ? "" : " · " + r.Code) + " · " + r.Duration;
            Grid.SetColumn(tool, 1);
            grid.Children.Add(tool);
            // Status = form + word (design I): the shape, then the result in the status colour.
            var status = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(8, 0, 0, 0) };
            FrameworkElement mark = Lu.Status(r.State, 11);
            mark.Margin = new Thickness(0, 0, 6, 0);
            status.Children.Add(mark);
            TextBlock word = Lu.Text(r.Result, Lu.StatusKey(r.State), 11.5, wrap: false);
            word.VerticalAlignment = VerticalAlignment.Center;
            status.Children.Add(word);
            Grid.SetColumn(status, 2);
            grid.Children.Add(status);
            stack.Children.Add(grid);
        }
        // The history link carries the history icon of the kit (flat 16 px, as on the ribbon's small image).
        var link = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 8, 0, 0) };
        Image? history = KitImage(Look.KitHistory, 16, flat: true);
        if (history is not null)
        {
            history.Margin = new Thickness(0, 0, 8, 0);
            history.VerticalAlignment = VerticalAlignment.Center;
            link.Children.Add(history);
        }
        Button more = Lu.Link("history →", _host.OpenHistory);
        more.VerticalAlignment = VerticalAlignment.Center;
        link.Children.Add(more);
        stack.Children.Add(link);
        return Lu.Resin(stack, new Thickness(20, 14, 20, 16));
    }

    private Border Details(StatusSnapshot s)
    {
        var stack = new StackPanel();
        stack.Children.Add(Lu.Field("client", s.Client ?? "none",
            s.Client is null ? "no assistant holds the lease" : "since " + Local(s.ClientSinceUtc) + " · lease until " + Local(s.LeaseUntilUtc)));
        stack.Children.Add(Lu.Field("server", s.Paused ? "paused" : "on", "add-in " + s.Version));
        stack.Children.Add(Lu.Field("calls served", s.Served.ToString(CultureInfo.InvariantCulture)));
        stack.Children.Add(Lu.Field("pipe", s.PipeName ?? "-", "secret generation " + s.SecretGeneration.ToString(CultureInfo.InvariantCulture)));
        stack.Children.Add(Lu.Field("script engine", s.Engine));
        stack.Children.Add(Lu.Field("last refusal", s.LastRefusal ?? "none"));
        stack.Children.Add(Lu.Field("other agents", s.Coexistence ?? "none detected"));
        stack.Children.Add(Lu.Field("mode", s.Mode ?? "no mode",
            s.Mode is null && s.Client is not null ? "chosen in the chat: reads only until then" : null));
        stack.Children.Add(Lu.Field("log", s.LogPath ?? "-", _copied));

        var verbs = new WrapPanel { Margin = new Thickness(0, 4, 0, 0) };
        verbs.Children.Add(Lu.Secondary(s.CardOn ? "activity card off" : "activity card on", () =>
        {
            _host.SetActivityCard(!s.CardOn);
            Refresh(true);
        }));
        verbs.Children.Add(Lu.Secondary("tools", _host.OpenTools));
        if (s.LogPath is not null)
        {
            string path = s.LogPath;
            verbs.Children.Add(Lu.Secondary("copy log path", () =>
            {
                _copied = Copy(path) ? "path copied" : "clipboard busy, copy it from here";
                Refresh(true);
            }));
        }
        stack.Children.Add(verbs);
        return Lu.Resin(stack);
    }

    /// <summary>Kit id of a mode index (<see cref="ModeIndex"/>): the same images as the ribbon's mode button.</summary>
    public static string ModeKit(int index) => index switch
    {
        0 => Look.KitModeHeimdall,
        1 => Look.KitModeLoki,
        _ => Look.KitModeNone,
    };

    /// <summary>A kit icon at <paramref name="px"/> and this window's scale; null if it cannot be decoded (the text stays).</summary>
    private Image? KitImage(string id, int px, bool flat = false)
    {
        try
        {
            return new Image { Source = Look.Icon(id, px, VisualTreeHelper.GetDpi(this).DpiScaleX, flat), Width = px, Height = px };
        }
        catch (Exception ex) when (UiGuard.IsIconFailure(ex, id))
        {
            return null;
        }
    }

    private static string Local(DateTimeOffset? utc) =>
        utc?.ToLocalTime().ToString("HH:mm:ss", CultureInfo.InvariantCulture) ?? "?";
}
