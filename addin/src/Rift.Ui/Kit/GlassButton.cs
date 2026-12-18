// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Threading;

namespace Rift.Ui.Kit;

/// <summary>
/// The opacity control of a RIFT window's black title bar, by the close cross (design J, same control as NORN Core's
/// NornGlassControl): a drop on a 32 px disc; a click (or Enter / Space) opens a flyout under it with the slider
/// (<see cref="Glass.Floor"/>..100 %) and its value; a click elsewhere or Escape closes it. Arrows ±1, Page Up / Down ±10.
/// The value is <see cref="Glass.Opacity"/>, shared with every NORN plugin through <c>%LOCALAPPDATA%\NORN\design.json</c>:
/// set here, it applies at once to every open window.
/// </summary>
public sealed class GlassButton : Grid
{
    private readonly ToggleButton _toggle;
    private readonly Popup _popup;
    private readonly Slider _slider;
    private readonly TextBlock _value;
    private bool _syncing;

    public GlassButton()
    {
        HorizontalAlignment = HorizontalAlignment.Right;
        VerticalAlignment = VerticalAlignment.Top;
        _toggle = new ToggleButton { ToolTip = "Window opacity", Content = new Glyph("Icon.Drop", 16) };
        _toggle.SetResourceReference(StyleProperty, "Lu.GlassToggle");
        System.Windows.Automation.AutomationProperties.SetName(_toggle, "opacity");
        Children.Add(_toggle);

        _slider = new Slider { Width = 140, Minimum = Glass.Floor, Maximum = Glass.Maximum, Value = Glass.Opacity };
        _slider.SetResourceReference(StyleProperty, "Lu.GlassSlider");
        System.Windows.Automation.AutomationProperties.SetName(_slider, "opacity");
        _value = Lu.Text(Format(Glass.Opacity), Lu.Text1, 13, display: true, bold: true, wrap: false);
        _value.Width = 48;
        _value.TextAlignment = TextAlignment.Right;
        _value.VerticalAlignment = VerticalAlignment.Center;
        var row = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
        row.Children.Add(_slider);
        row.Children.Add(_value);
        var flyout = new Border
        {
            Width = 220,
            Height = 52,
            CornerRadius = new CornerRadius(10),
            Padding = new Thickness(16, 0, 16, 0),
            BorderThickness = new Thickness(1),
            Child = row,
        };
        flyout.SetResourceReference(Border.BackgroundProperty, Lu.Surface2);
        flyout.SetResourceReference(Border.BorderBrushProperty, Lu.FieldLine);
        flyout.PreviewKeyDown += (_, e) =>
        {
            if (e.Key is Key.Escape or Key.Enter or Key.Tab)
            {
                Fold();
                e.Handled = true;
            }
        };
        _popup = new Popup
        {
            PlacementTarget = _toggle,
            Placement = PlacementMode.Bottom,
            HorizontalOffset = 32 - 220,
            VerticalOffset = 10,
            AllowsTransparency = true,
            StaysOpen = false,
            PopupAnimation = PopupAnimation.None,
            Child = flyout,
        };
        Children.Add(_popup);

        _toggle.Checked += (_, _) => Open(true);
        _toggle.Unchecked += (_, _) => Open(false);
        _popup.Closed += (_, _) =>
        {
            _toggle.IsChecked = false;
            _toggle.IsHitTestVisible = true;
        };
        _slider.ValueChanged += (_, e) =>
        {
            int v = Glass.Clamp((int)Math.Round(e.NewValue));
            _value.Text = Format(v);
            if (!_syncing)
            {
                Glass.Set(v);
            }
        };
        Loaded += (_, _) =>
        {
            Glass.Changed += OnGlassChanged;
            Sync();
        };
        Unloaded += (_, _) => Glass.Changed -= OnGlassChanged;
    }

    /// <summary>The flyout is open.</summary>
    public bool IsOpen
    {
        get => _popup.IsOpen;
        set => _toggle.IsChecked = value;
    }

    /// <summary>The slider of the flyout (tests).</summary>
    internal Slider Slider => _slider;

    /// <summary>The flyout (off-Revit renderings).</summary>
    internal Popup Flyout => _popup;

    private void Open(bool open)
    {
        _popup.IsOpen = open;
        // While open, a click on the drop only closes the flyout (StaysOpen = false), never reopens it.
        _toggle.IsHitTestVisible = !open;
        if (open)
        {
            Dispatcher.BeginInvoke(DispatcherPriority.Input, new Action(() => UiGuard.Run("glass focus", () => _slider.Focus())));
        }
    }

    private void Fold()
    {
        _toggle.IsChecked = false;
        _toggle.Focus();
    }

    private void OnGlassChanged(object? sender, EventArgs e)
    {
        if (Dispatcher.CheckAccess())
        {
            UiGuard.Run("glass sync", Sync);
        }
        else if (!Dispatcher.HasShutdownStarted)
        {
            Dispatcher.BeginInvoke(new Action(() => UiGuard.Run("glass sync", Sync)));
        }
    }

    private void Sync()
    {
        _syncing = true;
        try
        {
            _slider.Value = Glass.Opacity;
            _value.Text = Format(Glass.Opacity);
        }
        finally
        {
            _syncing = false;
        }
    }

    private static string Format(int v) => v.ToString(CultureInfo.InvariantCulture) + " %";
}
