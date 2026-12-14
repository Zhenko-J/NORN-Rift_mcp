// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

using Rift.Core;
using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// Base of the RIFT windows (UI gate 3, design I): modeless, owned by Revit's main window, "plain" — no Windows title bar
/// and no heading repeating the tool's name, one rounded box with a small close cross inside its top-right corner, moved
/// by dragging its background, resizable from the grip. Space Mono, the theme of Revit's interface (<see cref="Look"/>,
/// switched live), Esc closes. A refresh timer redraws the body only when <see cref="Fingerprint"/> changes; it stops
/// with the window.
/// </summary>
public abstract class RiftWindow : Window
{
    private readonly DispatcherTimer _timer;
    private readonly ScrollViewer _scroll;
    private object? _last;

    protected RiftWindow(string title, IntPtr owner, double width, double height, TimeSpan refresh)
    {
        // Kept for Alt+Tab and the accessibility tree; never drawn (no title bar).
        Title = Brand.Product + " · " + title;
        Width = width;
        Height = height;
        MinWidth = 340;
        MinHeight = 320;
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        ResizeMode = ResizeMode.CanResizeWithGrip;
        Background = Brushes.Transparent;
        ShowInTaskbar = false;
        UseLayoutRounding = true;
        SnapsToDevicePixels = true;
        Look.Attach(this);
        WindowStartupLocation = owner == IntPtr.Zero ? WindowStartupLocation.CenterScreen : WindowStartupLocation.CenterOwner;
        if (owner != IntPtr.Zero)
        {
            _ = new WindowInteropHelper(this) { Owner = owner };
        }
        // Top 44 (was 30): the opacity icon and the close cross (24 px from y = 8) sit in a band above the content.
        _scroll = new ScrollViewer
        {
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
            Margin = new Thickness(18, 44, 18, 16),
        };
        var inside = new Grid();
        // Denser band under the opacity icon and the cross (Glass: at least 82 % with the body), fading out below their
        // line. Not hit-testable: dragging it moves the window.
        var band = new Border
        {
            Height = 44,
            VerticalAlignment = VerticalAlignment.Top,
            CornerRadius = new CornerRadius(Lu.RadiusLg - 1, Lu.RadiusLg - 1, 0, 0),
            IsHitTestVisible = false,
        };
        band.SetResourceReference(Border.BackgroundProperty, "Brush.WindowBand");
        inside.Children.Add(band);
        // Soft plates of the body's colour behind text left straight on the translucent body (TextVeil, as NORN Core).
        var veil = new VeilLayer();
        inside.Children.Add(veil);
        TextVeil.Attach(this, veil);
        inside.Children.Add(_scroll);
        Button close = Lu.Close(Close);
        close.Margin = new Thickness(0, 8, 10, 0);
        inside.Children.Add(close);
        // The opacity icon, left of the cross (2026-12-11): one value for every NORN window and RIFT (Glass).
        GlassControl = new GlassButton { Margin = new Thickness(0, 8, 40, 0) };
        inside.Children.Add(GlassControl);
        var box = new Border
        {
            CornerRadius = new CornerRadius(Lu.RadiusLg),
            BorderThickness = new Thickness(1),
            Child = inside,
        };
        // The translucent body (Glass sets its opacity; text sits in resin blocks, which stay as opaque as it needs).
        box.SetResourceReference(Border.BackgroundProperty, "Brush.WindowBody");
        TextVeil.MarkBody(box);
        box.SetResourceReference(Border.BorderBrushProperty, Lu.Line2);
        box.MouseLeftButtonDown += (_, e) =>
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
        Content = box;
        PreviewKeyDown += (_, e) =>
        {
            if (e.Key == Key.Escape)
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

    /// <summary>The opacity icon of the top band (tests, off-Revit renderings).</summary>
    internal GlassButton GlassControl { get; }

    /// <summary>A value equal between two refreshes when nothing visible changed.</summary>
    protected abstract object Fingerprint();

    /// <summary>The body of the card, rebuilt when <see cref="Fingerprint"/> changes.</summary>
    protected abstract UIElement Build();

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
    }

    /// <summary>
    /// A heading block: the caption, the key figure, one line in the second voice; <paramref name="kit"/> puts that kit
    /// icon (design I, 40 px resin face) at the top right of the block, as the RIFT icon heads the Status panel.
    /// </summary>
    protected StackPanel Heading(string label, string numeral, string aside, string? kit = null)
    {
        var stack = new StackPanel();
        if (kit is null)
        {
            stack.Children.Add(Lu.Label(label));
        }
        else
        {
            var top = new Grid();
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            top.Children.Add(Lu.Label(label));
            try
            {
                var icon = new Image
                {
                    Source = Look.Icon(kit, 40, VisualTreeHelper.GetDpi(this).DpiScaleX),
                    Width = 40,
                    Height = 40,
                    VerticalAlignment = VerticalAlignment.Top,
                    // Beside the key figure, without pushing it down.
                    Margin = new Thickness(12, 0, 0, -26),
                };
                Grid.SetColumn(icon, 1);
                top.Children.Add(icon);
            }
            catch (Exception ex) when (UiGuard.IsIconFailure(ex, kit))
            {
                // The caption alone if the icon cannot be decoded.
            }
            stack.Children.Add(top);
        }
        stack.Children.Add(Lu.Counter(numeral));
        TextBlock a = Lu.Text(aside, Lu.Text2, 12);
        a.Margin = new Thickness(0, 4, 0, 0);
        stack.Children.Add(a);
        return stack;
    }

    /// <summary>Builds the body now (the off-Revit renderings and the tests, which never show the window).</summary>
    internal void RenderNow() => Refresh(true);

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
