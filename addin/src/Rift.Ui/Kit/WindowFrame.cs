// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Windows;
using System.Windows.Media;

namespace Rift.Ui.Kit;

/// <summary>
/// The frame of a design J window: the black shell all around (56 px title bar at the top, an 8 px rim on the other sides)
/// and the canvas in the theme's colour with its own rounded corners. Drawn as two separate shapes: at a lower opacity the
/// canvas shows what is behind the window, not the black under it.
/// </summary>
public sealed class WindowFrame : FrameworkElement
{
    public static readonly DependencyProperty ShellProperty = DependencyProperty.Register(
        nameof(Shell), typeof(Brush), typeof(WindowFrame), new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.AffectsRender));

    public static readonly DependencyProperty CanvasProperty = DependencyProperty.Register(
        nameof(Canvas), typeof(Brush), typeof(WindowFrame), new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.AffectsRender));

    public static readonly DependencyProperty EdgeProperty = DependencyProperty.Register(
        nameof(Edge), typeof(Brush), typeof(WindowFrame), new FrameworkPropertyMetadata(null, FrameworkPropertyMetadataOptions.AffectsRender));

    /// <summary>Width of the shell on each side; the top is the title bar.</summary>
    public static readonly Thickness Rim = new(8, 56, 8, 8);

    private const double OuterRadius = 16;
    private const double InnerRadius = 12;

    public WindowFrame()
    {
        SetResourceReference(ShellProperty, Lu.Shell);
        SetResourceReference(CanvasProperty, "Brush.WindowBody");
        SetResourceReference(EdgeProperty, Lu.ShellLine);
    }

    public Brush? Shell
    {
        get => (Brush?)GetValue(ShellProperty);
        set => SetValue(ShellProperty, value);
    }

    public Brush? Canvas
    {
        get => (Brush?)GetValue(CanvasProperty);
        set => SetValue(CanvasProperty, value);
    }

    /// <summary>Hairline around the window: it detaches the black frame from a dark Revit view.</summary>
    public Brush? Edge
    {
        get => (Brush?)GetValue(EdgeProperty);
        set => SetValue(EdgeProperty, value);
    }

    protected override void OnRender(DrawingContext drawingContext)
    {
        if (ActualWidth <= 1 || ActualHeight <= 1)
        {
            return;
        }
        var outer = new Rect(0.5, 0.5, ActualWidth - 1, ActualHeight - 1);
        var inner = new Rect(
            new Point(Math.Min(Rim.Left, ActualWidth), Math.Min(Rim.Top, ActualHeight)),
            new Point(Math.Max(Rim.Left, ActualWidth - Rim.Right), Math.Max(Rim.Top, ActualHeight - Rim.Bottom)));
        var canvas = new RectangleGeometry(inner, InnerRadius, InnerRadius);
        var frame = new CombinedGeometry(GeometryCombineMode.Exclude, new RectangleGeometry(outer, OuterRadius, OuterRadius), canvas);
        frame.Freeze();
        drawingContext.DrawGeometry(Shell, null, frame);
        drawingContext.DrawGeometry(Canvas, null, canvas);
        if (Edge is not null)
        {
            drawingContext.DrawRoundedRectangle(null, new Pen(Edge, 1), outer, OuterRadius, OuterRadius);
        }
    }
}
