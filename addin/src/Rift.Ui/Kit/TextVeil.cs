// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
// RIFT's copy of NORN Core's NornTextVeil (2026-12-11): same rule, same plates; the layer is placed by RiftWindow.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;

namespace Rift.Ui.Kit;

/// <summary>
/// Keeps text readable on the translucent body of a plain window (transparency preference, <see cref="Glass"/>).
/// The rule of design I is that text lives in resin blocks; a text whose only background, up to the window, is the
/// body (a footer remark, a quiet link, a label between blocks) gets a soft rounded plate of the body's colour behind
/// it (<c>Brush.TextVeil</c>), exactly as dense as needed for every text colour to keep 4.5:1 over a black or white
/// Revit view, and fully transparent at 100 %. The plates are drawn by <see cref="VeilLayer"/> (placed by RiftWindow
/// behind its content): the layout never changes. Switched on by RiftWindow; the window is scanned once its layout
/// settles, at most every 300 ms, so text that appears or moves later (a fold opened, a report, scrolling) is followed.
/// </summary>
internal static class TextVeil
{
    private static readonly DependencyProperty TimerProperty = DependencyProperty.RegisterAttached(
        "Timer", typeof(DispatcherTimer), typeof(TextVeil), new PropertyMetadata(null));

    // The translucent body itself (RiftWindow's box): it is what the text would be read against, not a backing.
    private static readonly DependencyProperty BodyProperty = DependencyProperty.RegisterAttached(
        "Body", typeof(bool), typeof(TextVeil), new PropertyMetadata(false));

    /// <summary>Marks <paramref name="body"/> as the window's translucent body: the walk up from a text stops there.</summary>
    public static void MarkBody(DependencyObject body) => body.SetValue(BodyProperty, true);

    private static readonly DependencyProperty LayerProperty = DependencyProperty.RegisterAttached(
        "Layer", typeof(VeilLayer), typeof(TextVeil), new PropertyMetadata(null));

    /// <summary>Makes <paramref name="window"/> lay its plates on <paramref name="layer"/> (behind its content).</summary>
    public static void Attach(Window window, VeilLayer layer)
    {
        window.SetValue(LayerProperty, layer);
        Attach(window);
    }

    public static void Attach(Window window)
    {
        if (window.GetValue(TimerProperty) is DispatcherTimer)
            return;
        var timer = new DispatcherTimer(DispatcherPriority.Background, window.Dispatcher) { Interval = TimeSpan.FromMilliseconds(300) };
        timer.Tick += (_, _) =>
        {
            timer.Stop();
            UiGuard.Run("text veil", () => Scan(window));
        };
        window.SetValue(TimerProperty, timer);
        window.LayoutUpdated += (_, _) => UiGuard.Run("text veil layout", () =>
        {
            if (!timer.IsEnabled && window.IsLoaded)
                timer.Start();
        });
        window.Loaded += (_, _) => UiGuard.Run("text veil load", () => Scan(window));
        window.Closed += (_, _) => timer.Stop();
    }

    /// <summary>Places a plate behind every visible text that sits straight on the body; returns how many.</summary>
    public static int Scan(Window window)
    {
        if (window.GetValue(LayerProperty) is not VeilLayer layer || !layer.IsLoaded)
            return 0;
        var plates = new List<Rect>();
        try
        {
            Walk(window, window, layer, plates);
        }
        catch (Exception ex) when (ex is InvalidOperationException or ArgumentException)
        {
            System.Diagnostics.Trace.WriteLine($"text veil skipped: {ex.GetType().Name} — {ex.Message}");
        }
        layer.SetPlates(plates);
        return plates.Count;
    }

    private static void Walk(DependencyObject node, Window window, VeilLayer layer, List<Rect> plates)
    {
        if (node is UIElement { IsVisible: false })
            return;
        if (node is TextBlock text && text.ActualWidth > 0 && !string.IsNullOrWhiteSpace(text.Text) && OnBody(text, window)
            && Plate(text, layer) is { } plate)
            plates.Add(plate);
        for (var i = 0; i < VisualTreeHelper.GetChildrenCount(node); i++)
            Walk(VisualTreeHelper.GetChild(node, i), window, layer, plates);
    }

    // The text's own ink box (a stretched one-line text is measured), padded, clipped by the scroll viewers it is in.
    private static Rect? Plate(TextBlock text, VeilLayer layer)
    {
        var width = text.ActualWidth;
        var x = 0.0;
        var inner = width - text.Padding.Left - text.Padding.Right;
        if (inner > 0)
        {
            var ink = new FormattedText(text.Text, CultureInfo.CurrentUICulture, text.FlowDirection,
                new Typeface(text.FontFamily, text.FontStyle, text.FontWeight, text.FontStretch), text.FontSize, Brushes.Black,
                VisualTreeHelper.GetDpi(text).PixelsPerDip);
            if (text.TextWrapping != TextWrapping.NoWrap)
                ink.MaxTextWidth = inner; // widest wrapped line
            var run = Math.Min(ink.WidthIncludingTrailingWhitespace, inner) + text.Padding.Left + text.Padding.Right;
            if (run < width)
            {
                x = text.TextAlignment switch
                {
                    TextAlignment.Right => width - run,
                    TextAlignment.Center => (width - run) / 2,
                    _ => 0,
                };
                width = run;
            }
        }
        var box = text.TransformToVisual(layer).TransformBounds(new Rect(x, 0, width, text.ActualHeight));
        box.Inflate(8, 3);
        for (var parent = VisualTreeHelper.GetParent(text); parent is not null; parent = VisualTreeHelper.GetParent(parent))
        {
            if (parent is ScrollContentPresenter clip)
            {
                var bounds = clip.TransformToVisual(layer).TransformBounds(new Rect(0, 0, clip.ActualWidth, clip.ActualHeight));
                box.Intersect(bounds);
                if (box.IsEmpty)
                    return null;
            }
            if (parent is Window)
                break;
        }
        return box;
    }

    /// <summary>
    /// True when nothing between the text and the window paints a dense enough background (a resin block, a field,
    /// a segment, a button's plate): the text would be read against the translucent body. Only what is drawn counts:
    /// borders and panels of the visual tree (templates included), not a control's unused Background property.
    /// </summary>
    public static bool OnBody(DependencyObject element, Window window)
    {
        for (DependencyObject? node = element; node is not null && node != window && !(bool)node.GetValue(BodyProperty); node = VisualTreeHelper.GetParent(node))
        {
            var background = node switch
            {
                Border border => border.Background,
                Panel panel => panel.Background,
                TextBlock block => block.Background,
                _ => null,
            };
            if (Dense(background))
                return false;
        }
        return true;
    }

    // A solid colour at 69 % or more, or any gradient / drawing brush (resin, glass slabs) at 69 % or more.
    private static bool Dense(Brush? brush) => brush switch
    {
        null => false,
        SolidColorBrush solid => solid.Color.A * solid.Opacity >= 0.69 * 255,
        _ => brush.Opacity >= 0.69,
    };
}

/// <summary>
/// Placed by RiftWindow between the body and the content: draws the rounded
/// plates of <see cref="TextVeil"/> with <c>Brush.TextVeil</c> (radius 9). Not hit-testable.
/// </summary>
internal sealed class VeilLayer : FrameworkElement
{
    public static readonly DependencyProperty FillProperty = DependencyProperty.Register(
        nameof(Fill), typeof(Brush), typeof(VeilLayer), new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.AffectsRender));

    private List<Rect> _plates = [];

    public VeilLayer()
    {
        IsHitTestVisible = false;
        Focusable = false;
        SetResourceReference(FillProperty, "Brush.TextVeil");
    }

    public Brush? Fill
    {
        get => (Brush?)GetValue(FillProperty);
        set => SetValue(FillProperty, value);
    }

    /// <summary>The plates drawn now (layer coordinates).</summary>
    public IReadOnlyList<Rect> Plates => _plates;

    public void SetPlates(List<Rect> plates)
    {
        if (plates.Count == _plates.Count && plates.TrueForAll(p => _plates.Contains(p)))
            return;
        _plates = plates;
        InvalidateVisual();
    }

    protected override void OnRender(DrawingContext dc)
    {
        if (Fill is not { } fill || fill is SolidColorBrush { Color.A: 0 })
            return;
        // One geometry (non-zero union): plates that touch (two lines of a list) never double the veil's density.
        var union = new GeometryGroup { FillRule = FillRule.Nonzero };
        foreach (var plate in _plates)
            union.Children.Add(new RectangleGeometry(plate, 9, 9));
        union.Freeze();
        dc.DrawGeometry(fill, null, union);
    }
}
