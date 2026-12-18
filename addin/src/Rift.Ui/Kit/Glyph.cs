// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Windows;
using System.Windows.Documents;
using System.Windows.Media;

namespace Rift.Ui.Kit;

/// <summary>
/// A stroke icon of design J: one of the <c>Icon.*</c> geometries of <c>Design/tokens.xaml</c>, drawn on its 24 x 24 grid at
/// the size of the element (18 px by default) with round ends, in the inherited text colour. Every icon keeps the same scale
/// and the same line weight.
/// </summary>
public sealed class Glyph : FrameworkElement
{
    public static readonly DependencyProperty DataProperty = DependencyProperty.Register(
        nameof(Data), typeof(Geometry), typeof(Glyph), new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.AffectsRender));

    public static readonly DependencyProperty ForegroundProperty = TextElement.ForegroundProperty.AddOwner(
        typeof(Glyph), new FrameworkPropertyMetadata(Brushes.Black, FrameworkPropertyMetadataOptions.AffectsRender | FrameworkPropertyMetadataOptions.Inherits));

    private const double Grid = 24;
    private const double DefaultSize = 18;

    public Glyph()
    {
        IsHitTestVisible = false;
        Focusable = false;
    }

    /// <summary>A glyph of the <c>Icon.*</c> geometry <paramref name="key"/>, read by resource reference (the window's tokens).</summary>
    public Glyph(string key, double size = DefaultSize)
        : this()
    {
        SetResourceReference(DataProperty, key);
        Width = size;
        Height = size;
        VerticalAlignment = VerticalAlignment.Center;
    }

    public Geometry? Data
    {
        get => (Geometry?)GetValue(DataProperty);
        set => SetValue(DataProperty, value);
    }

    public Brush Foreground
    {
        get => (Brush)GetValue(ForegroundProperty);
        set => SetValue(ForegroundProperty, value);
    }

    /// <summary>Line weight on the 24 px grid.</summary>
    public double StrokeWidth { get; set; } = 2.0;

    protected override Size MeasureOverride(Size availableSize) => new(
        double.IsNaN(Width) ? DefaultSize : Width,
        double.IsNaN(Height) ? DefaultSize : Height);

    protected override void OnRender(DrawingContext drawingContext)
    {
        if (Data is not { } data || ActualWidth <= 0 || ActualHeight <= 0)
        {
            return;
        }
        double scale = Math.Min(ActualWidth, ActualHeight) / Grid;
        var pen = new Pen(Foreground, StrokeWidth)
        {
            StartLineCap = PenLineCap.Round,
            EndLineCap = PenLineCap.Round,
            LineJoin = PenLineJoin.Round,
        };
        drawingContext.PushTransform(new TranslateTransform((ActualWidth - Grid * scale) / 2, (ActualHeight - Grid * scale) / 2));
        drawingContext.PushTransform(new ScaleTransform(scale, scale));
        drawingContext.DrawGeometry(null, pen, data);
        drawingContext.Pop();
        drawingContext.Pop();
    }
}
