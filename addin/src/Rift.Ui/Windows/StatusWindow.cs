// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

using Rift.Core.Activity;
using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// The RIFT panel (UI gate 3 tranche 3, redrawn for design J): one card per piece of information — the connection (LED band,
/// one word, the document), the working mode (Heimdall | Loki segments), the last three calls with a link to History — and
/// the single orange action, pause or resume, at the right of the footer. Everything the Status window showed before is kept
/// behind the "Details" fold: client and lease, server and add-in version, calls served, pipe and secret generation, script
/// engine, last refusal, other agents, the mode's source, the log path, the activity card switch, the tool catalogue and
/// copying the log path.
/// </summary>
public sealed class StatusWindow : RiftWindow
{
    public const int RecentMax = 3;

    private static readonly string[] s_modes = { "Heimdall", "Loki" };

    private readonly IUiHost _host;
    private string? _copied;
    private bool _details;

    public StatusWindow(IUiHost host, IntPtr owner)
        : base("status", Look.KitRift, "What RIFT is doing in this Revit session, and which assistant is connected.", owner, 520, 780,
            TimeSpan.FromSeconds(1))
    {
        _host = host ?? throw new ArgumentNullException(nameof(host));
        MinWidth = 460;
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
        body.Children.Add(State(s));
        body.Children.Add(Mode(s));
        body.Children.Add(Recent());
        Button fold = Lu.Link("Details", () =>
        {
            _details = !_details;
            Refresh(true);
        }, _details ? "Icon.ChevronUp" : "Icon.ChevronDown");
        fold.Margin = new Thickness(0, 0, 0, 12);
        body.Children.Add(fold);
        if (_details)
        {
            body.Children.Add(Details(s));
        }
        return body;
    }

    protected override UIElement? FooterAside() => Lu.Aside("Add-in " + _host.Status().Version);

    protected override Button? FooterAction()
    {
        bool paused = _host.Status().Paused;
        return Lu.Primary(paused ? "Resume" : "Pause", () =>
        {
            _host.TogglePause();
            Refresh(true);
        }, paused ? "Icon.Play" : "Icon.Pause");
    }

    private static Border State(StatusSnapshot s)
    {
        PanelState state = StateOf(s);
        (int lit, string key, PastilleState shape, string word) = state switch
        {
            PanelState.Paused => (10, Lu.StatusWarn, PastilleState.Paused, "Paused"),
            PanelState.Waiting => (0, Lu.StatusInfo, PastilleState.Running, "Waiting for an assistant"),
            _ => (30, Lu.StatusOk, PastilleState.Done, "Connected"),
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
        TextBlock doc = Lu.Text(s.Document ?? "No document open", Lu.Text2, 14, wrap: false);
        doc.Margin = new Thickness(0, 6, 0, 0);
        stack.Children.Add(doc);
        if (state == PanelState.Paused)
        {
            Border since = Lu.Notice("By you at " + Local(s.PausedSinceUtc) + " · every call gets PAUSED until you resume", warn: true);
            since.Margin = new Thickness(0, 14, 0, 0);
            stack.Children.Add(since);
        }
        return Lu.Card(stack, "Connection");
    }

    private Border Mode(StatusSnapshot s)
    {
        var stack = new StackPanel();
        // The kit image of the mode (the same as the ribbon's mode button), then the Heimdall | Loki segments.
        var row = new DockPanel();
        Image? icon = KitImage(ModeKit(ModeIndex(s.Mode)), 32);
        if (icon is not null)
        {
            icon.Margin = new Thickness(0, 0, 14, 0);
            icon.VerticalAlignment = VerticalAlignment.Center;
            DockPanel.SetDock(icon, Dock.Left);
            row.Children.Add(icon);
        }
        Border modes = Lu.Segments(s_modes, ModeIndex(s.Mode), i =>
        {
            _host.SetMode(i == 0 ? "heimdall" : "loki");
            Refresh(true);
        }, fill: true);
        row.Children.Add(modes);
        stack.Children.Add(row);
        if (ModeIndex(s.Mode) < 0)
        {
            TextBlock hint = Lu.Aside("No mode · chosen in the chat: reads only until then");
            hint.Margin = new Thickness(0, 10, 0, 0);
            stack.Children.Add(hint);
        }
        return Lu.Card(stack, "Working mode");
    }

    private Border Recent()
    {
        ActivitySnapshot a = _host.Activity();
        IReadOnlyList<HistoryRow> rows = HistoryView.Rows(a).Take(RecentMax).ToArray();
        var stack = new StackPanel();
        if (rows.Count == 0)
        {
            TextBlock none = Lu.Aside("No call yet");
            none.Margin = new Thickness(0, 0, 0, 6);
            stack.Children.Add(none);
        }
        foreach (HistoryRow r in rows)
        {
            var grid = new Grid { Height = 36 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(56) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            TextBlock time = Lu.Text(r.Time.Length >= 5 ? r.Time[..5] : r.Time, Lu.Text3, 13, wrap: false);
            time.VerticalAlignment = VerticalAlignment.Center;
            time.ToolTip = r.Time;
            grid.Children.Add(time);
            TextBlock tool = Lu.Text(r.Tool, Lu.Text1, 14, wrap: false);
            tool.VerticalAlignment = VerticalAlignment.Center;
            tool.ToolTip = r.Result + (r.Code is null ? "" : " · " + r.Code) + " · " + r.Duration;
            Grid.SetColumn(tool, 1);
            grid.Children.Add(tool);
            // Status = form + word: the shape, then the result in the status colour.
            var status = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(8, 0, 0, 0) };
            FrameworkElement mark = Lu.Status(r.State, 11);
            mark.Margin = new Thickness(0, 0, 6, 0);
            status.Children.Add(mark);
            TextBlock word = Lu.Text(Lu.Sentence(r.Result), Lu.StatusKey(r.State), 13, wrap: false);
            word.VerticalAlignment = VerticalAlignment.Center;
            status.Children.Add(word);
            Grid.SetColumn(status, 2);
            grid.Children.Add(status);
            stack.Children.Add(grid);
        }
        Button more = Lu.Link("History", _host.OpenHistory, "Icon.ArrowRight");
        more.Margin = new Thickness(0, 8, 0, 0);
        stack.Children.Add(more);
        return Lu.Card(stack, "Recent calls");
    }

    private Border Details(StatusSnapshot s)
    {
        // Two columns: label above its value, left edges aligned.
        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(24) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var fields = new List<StackPanel>
        {
            Lu.Field("client", s.Client ?? "None",
                s.Client is null ? "No assistant holds the lease" : "Since " + Local(s.ClientSinceUtc) + " · lease until " + Local(s.LeaseUntilUtc)),
            Lu.Field("server", s.Paused ? "Paused" : "On", "Add-in " + s.Version),
            Lu.Field("calls served", s.Served.ToString(CultureInfo.InvariantCulture)),
            Lu.Field("pipe", s.PipeName ?? "-", "Secret generation " + s.SecretGeneration.ToString(CultureInfo.InvariantCulture), code: true),
            Lu.Field("script engine", s.Engine),
            Lu.Field("last refusal", s.LastRefusal ?? "None"),
            Lu.Field("other agents", s.Coexistence ?? "None detected"),
            Lu.Field("mode", s.Mode ?? "No mode",
                s.Mode is null && s.Client is not null ? "Chosen in the chat: reads only until then" : null),
        };
        for (int i = 0; i < fields.Count; i++)
        {
            if (i % 2 == 0)
            {
                grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            }
            Grid.SetRow(fields[i], i / 2);
            Grid.SetColumn(fields[i], i % 2 == 0 ? 0 : 2);
            grid.Children.Add(fields[i]);
        }
        var stack = new StackPanel();
        stack.Children.Add(grid);
        stack.Children.Add(Lu.Field("log", s.LogPath ?? "-", _copied, code: true));

        var verbs = new WrapPanel { Margin = new Thickness(0, 4, 0, 0) };
        Button card = Lu.Small(s.CardOn ? "Activity card off" : "Activity card on", () =>
        {
            _host.SetActivityCard(!s.CardOn);
            Refresh(true);
        });
        card.Margin = new Thickness(0, 0, 8, 8);
        verbs.Children.Add(card);
        Button tools = Lu.Small("Tools", _host.OpenTools, "Icon.Layers");
        tools.Margin = new Thickness(0, 0, 8, 8);
        verbs.Children.Add(tools);
        if (s.LogPath is not null)
        {
            string path = s.LogPath;
            Button copy = Lu.Small("Copy log path", () =>
            {
                _copied = Copy(path) ? "Path copied" : "Clipboard busy, copy it from here";
                Refresh(true);
            }, "Icon.Copy");
            copy.Margin = new Thickness(0, 0, 8, 8);
            verbs.Children.Add(copy);
        }
        stack.Children.Add(verbs);
        return Lu.Card(stack, "Session and server");
    }

    /// <summary>Kit id of a mode index (<see cref="ModeIndex"/>): the same images as the ribbon's mode button.</summary>
    public static string ModeKit(int index) => index switch
    {
        0 => Look.KitModeHeimdall,
        1 => Look.KitModeLoki,
        _ => Look.KitModeNone,
    };

    private static string Local(DateTimeOffset? utc) =>
        utc?.ToLocalTime().ToString("HH:mm:ss", CultureInfo.InvariantCulture) ?? "?";
}
