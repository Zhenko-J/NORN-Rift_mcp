// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

using Rift.Core;
using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// Base of the RIFT windows (UI gate 3, design J): modeless, owned by Revit's main window. A black frame
/// (<see cref="WindowFrame"/>) whose 56 px title bar carries a neutral mark, the name RIFT, the icon of the screen and its
/// name, the opacity control and the close cross; inside, the rounded canvas in the theme of Revit's interface
/// (<see cref="Look"/>, switched live) with the page title and its line of help, the body (scrolled), and a footer — quiet
/// information on the left, Close and at most one orange action on the right. Moved by dragging the bar or the background,
/// resizable from the grip, Esc closes. A refresh timer redraws the body and the footer only when <see cref="Fingerprint"/>
/// changes; it stops with the window.
/// </summary>
public abstract class RiftWindow : Window
{
    /// <summary>Content inside the canvas: 28 px from its edges (frame rim 8, title bar 56).</summary>
    public static readonly Thickness ContentPadding = new(36, 82, 36, 34);

    private readonly DispatcherTimer _timer;
    private readonly ScrollViewer _scroll;
    private readonly Grid _footer;
    private object? _last;

    protected RiftWindow(string screen, string kit, string subtitle, IntPtr owner, double width, double height, TimeSpan refresh)
    {
        ArgumentException.ThrowIfNullOrEmpty(screen);
        Screen = Lu.Sentence(screen);
        // « RIFT — Status »: read by Alt+Tab and the accessibility tree; the bar shows the same two parts.
        Title = Brand.Product + " — " + Screen;
        Width = width;
        Height = height;
        MinWidth = 420;
        MinHeight = 480;
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        ResizeMode = ResizeMode.CanResizeWithGrip;
        Background = Brushes.Transparent;
        ShowInTaskbar = false;
        UseLayoutRounding = true;
        SnapsToDevicePixels = true;
        TextOptions.SetTextFormattingMode(this, TextFormattingMode.Ideal);
        Look.Attach(this);
        SetResourceReference(ForegroundProperty, Lu.Text1);
        FontSize = Lu.FsUi;
        FontWeight = FontWeights.Medium;
        WindowStartupLocation = owner == IntPtr.Zero ? WindowStartupLocation.CenterScreen : WindowStartupLocation.CenterOwner;
        if (owner != IntPtr.Zero)
        {
            _ = new WindowInteropHelper(this) { Owner = owner };
        }

        var root = new Grid();
        root.Children.Add(new WindowFrame());
        // Soft plates of the canvas colour behind text left straight on a translucent canvas (TextVeil); none at 100 %.
        var veil = new VeilLayer();
        root.Children.Add(veil);
        TextVeil.Attach(this, veil);
        TextVeil.MarkBody(root);

        // Content: title and help, the body (scrolled, the scroll bar in the right margin), the footer.
        var content = new Grid { Margin = ContentPadding };
        content.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        content.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        content.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        var head = new StackPanel { Margin = new Thickness(0, 0, 0, 22) };
        head.Children.Add(Lu.PageTitle(Screen));
        head.Children.Add(Lu.PageSubtitle(subtitle));
        content.Children.Add(head);
        _scroll = new ScrollViewer
        {
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            Margin = new Thickness(0, 0, -22, 0),
            Padding = new Thickness(0, 0, 22, 0),
            Focusable = false,
        };
        Grid.SetRow(_scroll, 1);
        content.Children.Add(_scroll);
        _footer = new Grid { Margin = new Thickness(0, 8, 0, 0) };
        Grid.SetRow(_footer, 2);
        content.Children.Add(_footer);
        root.Children.Add(content);

        root.Children.Add(Bar(kit));
        var grip = new ResizeGrip
        {
            HorizontalAlignment = HorizontalAlignment.Right,
            VerticalAlignment = VerticalAlignment.Bottom,
            Margin = new Thickness(0, 0, 11, 11),
            IsTabStop = false,
        };
        root.Children.Add(grip);

        // Raised only when no control handled the press (buttons, segments, scroll bars handle it): the bar or the background.
        root.MouseLeftButtonDown += (_, e) =>
        {
            if (e.ButtonState == MouseButtonState.Pressed)
            {
                try
                {
                    DragMove();
                }
                catch (InvalidOperationException)
                {
                }
            }
        };
        Content = root;
        PreviewKeyDown += (_, e) =>
        {
            if (e.Key == Key.Escape && !GlassControl.IsOpen)
            {
                Close();
            }
        };
        var tick = new UiGuard.Tick(GetType().Name);
        _timer = new DispatcherTimer(refresh, DispatcherPriority.Background,
            (sender, _) =>
            {
                tick.Run(() => Refresh(false));
                // Backoff while it fails (up to 30 s), the normal pace again on the first success; never stopped.
                if (sender is DispatcherTimer t)
                {
                    t.Interval = tick.Interval(refresh);
                }
            }, Dispatcher);
        Loaded += (_, _) =>
        {
            tick.Run(() => Refresh(true));
            _timer.Interval = tick.Interval(refresh);
            _timer.Start();
        };
        Closed += (_, _) => _timer.Stop();
    }

    /// <summary>The name of the screen, sentence case (« Status »).</summary>
    public string Screen { get; }

    /// <summary>The opacity control of the title bar (tests, off-Revit renderings).</summary>
    internal GlassButton GlassControl { get; private set; } = null!;

    /// <summary>
    /// The black title bar: neutral mark and « RIFT », a separator, the kit icon of the screen and its name; the opacity
    /// control and the close cross on the right. Not part of the content: nothing else is ever placed there.
    /// </summary>
    private DockPanel Bar(string kit)
    {
        var bar = new DockPanel
        {
            Height = 54,
            VerticalAlignment = VerticalAlignment.Top,
            Margin = new Thickness(20, 1, 14, 0),
            LastChildFill = true,
        };
        bar.SetResourceReference(Panel.BackgroundProperty, Lu.Shell);

        var mark = new Glyph("Icon.Rift", 20) { Margin = new Thickness(0, 0, 10, 0) };
        mark.SetResourceReference(Glyph.ForegroundProperty, Lu.ShellText1);
        DockPanel.SetDock(mark, Dock.Left);
        bar.Children.Add(mark);
        TextBlock name = Lu.Text(Brand.Product, Lu.ShellText1, 15, display: true, bold: true, wrap: false);
        name.VerticalAlignment = VerticalAlignment.Center;
        DockPanel.SetDock(name, Dock.Left);
        bar.Children.Add(name);
        var separator = new Border { Width = 1, Height = 20, Margin = new Thickness(16, 0, 16, 0) };
        separator.SetResourceReference(Border.BackgroundProperty, Lu.ShellLine);
        DockPanel.SetDock(separator, Dock.Left);
        bar.Children.Add(separator);
        try
        {
            var icon = new Image
            {
                Source = Look.Icon(kit, 24, 2.0),
                Width = 24,
                Height = 24,
                Margin = new Thickness(0, 0, 10, 0),
                VerticalAlignment = VerticalAlignment.Center,
                IsHitTestVisible = false,
            };
            RenderOptions.SetBitmapScalingMode(icon, BitmapScalingMode.HighQuality);
            DockPanel.SetDock(icon, Dock.Left);
            bar.Children.Add(icon);
        }
        catch (Exception ex) when (UiGuard.IsIconFailure(ex, kit))
        {
            // The screen name alone if the icon cannot be decoded.
        }

        Button close = Lu.BarButton("Icon.Close", "close", "Close (Esc)", Close);
        close.Margin = new Thickness(8, 0, 0, 0);
        close.VerticalAlignment = VerticalAlignment.Center;
        DockPanel.SetDock(close, Dock.Right);
        bar.Children.Add(close);
        // The opacity control, left of the cross: one value for every NORN window and RIFT (Glass).
        GlassControl = new GlassButton { VerticalAlignment = VerticalAlignment.Center };
        DockPanel.SetDock(GlassControl, Dock.Right);
        bar.Children.Add(GlassControl);

        TextBlock screen = Lu.Text(Screen, Lu.ShellText1, 14, bold: true, wrap: false);
        screen.VerticalAlignment = VerticalAlignment.Center;
        screen.IsHitTestVisible = false;
        bar.Children.Add(screen);
        return bar;
    }

    /// <summary>A value equal between two refreshes when nothing visible changed.</summary>
    protected abstract object Fingerprint();

    /// <summary>The body of the screen (under the title, scrolled), rebuilt when <see cref="Fingerprint"/> changes.</summary>
    protected abstract UIElement Build();

    /// <summary>The quiet information at the left of the footer; null for none.</summary>
    protected virtual UIElement? FooterAside() => null;

    /// <summary>The orange action of the screen, right of Close; null for none (one at most).</summary>
    protected virtual Button? FooterAction() => null;

    /// <summary>Redraws now (after a button), keeping the scroll position.</summary>
    protected void Refresh(bool force)
    {
        object now;
        try
        {
            now = Fingerprint();
        }
        catch (Exception ex) when (ex is InvalidOperationException or ObjectDisposedException)
        {
            return;
        }
        if (!force && Equals(now, _last))
        {
            return;
        }
        _last = now;
        double offset = _scroll.VerticalOffset;
        _scroll.Content = Build();
        _scroll.ScrollToVerticalOffset(offset);
        BuildFooter();
    }

    private void BuildFooter()
    {
        _footer.Children.Clear();
        _footer.ColumnDefinitions.Clear();
        _footer.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        _footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        if (FooterAside() is { } aside)
        {
            if (aside is FrameworkElement fe)
            {
                fe.VerticalAlignment = VerticalAlignment.Center;
                fe.Margin = new Thickness(0, 0, 16, 0);
            }
            _footer.Children.Add(aside);
        }
        var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        Button close = Lu.Secondary("Close", Close);
        close.IsCancel = true;
        actions.Children.Add(close);
        if (FooterAction() is { } action)
        {
            action.Margin = new Thickness(12, 0, 0, 0);
            action.IsDefault = true;
            actions.Children.Add(action);
        }
        Grid.SetColumn(actions, 1);
        _footer.Children.Add(actions);
    }

    /// <summary>Builds the body now (the off-Revit renderings and the tests, which never show the window).</summary>
    internal void RenderNow() => Refresh(true);

    /// <summary>A kit icon at <paramref name="px"/> and this window's scale; null if it cannot be decoded (the text stays).</summary>
    protected Image? KitImage(string id, int px, bool flat = false)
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

    /// <summary>Copies <paramref name="text"/>, with one retry when another process holds the clipboard.</summary>
    protected static bool Copy(string text)
    {
        for (int attempt = 0; attempt < 2; attempt++)
        {
            try
            {
                Clipboard.SetText(text);
                return true;
            }
            catch (System.Runtime.InteropServices.COMException)
            {
                System.Threading.Thread.Sleep(80);
            }
        }
        return false;
    }
}

/// <summary>One window of each kind at a time (UI gate 3): a second click brings the open one to the front. UI thread only.</summary>
public static class UiWindows
{
    private static readonly Dictionary<string, Window> s_open = new(StringComparer.Ordinal);

    public static Window Show(string key, Func<Window> create)
    {
        ArgumentNullException.ThrowIfNull(create);
        if (s_open.TryGetValue(key, out Window? open))
        {
            if (open.WindowState == WindowState.Minimized)
            {
                open.WindowState = WindowState.Normal;
            }
            open.Activate();
            return open;
        }
        Window created = create();
        s_open[key] = created;
        created.Closed += (_, _) => s_open.Remove(key);
        created.Show();
        return created;
    }

    public static void Close(string key)
    {
        if (s_open.TryGetValue(key, out Window? open))
        {
            open.Close();
        }
    }

    public static void CloseAll()
    {
        foreach (Window w in new List<Window>(s_open.Values))
        {
            w.Close();
        }
    }
}
