// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;

namespace Rift.Ui.Kit;

/// <summary>
/// The primitives of design I, built in code: resin block, texts in three voices, status shape (form + colour), LED band,
/// the single yellow action, secondary button, two-way switch, link, close cross. Every colour is a role of the theme read
/// by <c>DynamicResource</c> (<see cref="Look"/>), so that a theme change repaints an open window. No <c>Effect</c>.
/// </summary>
public static class Lu
{
    // Roles of Theme.Noir.xaml / Theme.Sable.xaml (same keys in both).
    public const string Surface1 = "Brush.Surface1";
    public const string Surface2 = "Brush.Surface2";
    public const string Surface3 = "Brush.Surface3";
    public const string Glass1 = "Brush.Glass1";
    public const string Glass3 = "Brush.Glass3";
    public const string GlassEdge = "Brush.GlassEdge";
    public const string GlassSpecular = "Brush.GlassSpecular";
    public const string GlassSheen = "Brush.GlassSheen";
    public const string ResinFill = "Brush.Resin";
    public const string Text1 = "Brush.Text1";
    public const string Text2 = "Brush.Text2";
    public const string Text3 = "Brush.Text3";
    public const string Line1 = "Brush.Line1";
    public const string Line2 = "Brush.Line2";
    public const string Accent = "Brush.Accent";
    public const string AccentInk = "Brush.AccentInk";
    public const string AccentHover = "Brush.AccentHover";
    public const string StatusOk = "Brush.StatusOk";
    public const string StatusWarn = "Brush.StatusWarn";
    public const string StatusDanger = "Brush.StatusDanger";
    public const string StatusInfo = "Brush.StatusInfo";
    public const string LedOff = "Brush.LedOff";

    /// <summary>Every role key the kit reads (the tests check both themes define them).</summary>
    public static readonly IReadOnlyList<string> Roles = new[]
    {
        Surface1, Surface2, Surface3, Glass1, Glass3, GlassEdge, GlassSpecular, GlassSheen, ResinFill, Text1, Text2, Text3, Line1, Line2,
        Accent, AccentInk, AccentHover, StatusOk, StatusWarn, StatusDanger, StatusInfo, LedOff,
    };

    public const double RadiusLg = 20;
    public const double RadiusSm = 6;
    public const double FsUi = 13;
    public const double FsLabel = 11;
    public const double Gap = 14;

    /// <summary>
    /// A resin block (style <c>Lu.Resin</c>): vertical gradient, 1 px rim, a sheen over the top and a 1 px specular line;
    /// one piece of information per block.
    /// </summary>
    public static Border Resin(UIElement child, Thickness? padding = null, double radius = RadiusLg)
    {
        var sheen = new Border { CornerRadius = new CornerRadius(Math.Max(0, radius - 1)), IsHitTestVisible = false };
        sheen.SetResourceReference(Border.BackgroundProperty, GlassSheen);
        var specular = new Border
        {
            Height = 1,
            Margin = new Thickness(radius, 0, radius, 0),
            VerticalAlignment = VerticalAlignment.Top,
            IsHitTestVisible = false,
        };
        specular.SetResourceReference(Border.BackgroundProperty, GlassSpecular);
        var grid = new Grid();
        grid.Children.Add(sheen);
        grid.Children.Add(specular);
        grid.Children.Add(new Border { Padding = padding ?? new Thickness(20, 18, 20, 18), Child = child });
        var block = new Border { Child = grid };
        block.SetResourceReference(FrameworkElement.StyleProperty, "Lu.Resin");
        // Local values over the style: the padding is inside, under the sheen.
        block.Padding = new Thickness(0);
        block.CornerRadius = new CornerRadius(radius);
        block.Margin = new Thickness(0, 0, 0, Gap);
        return block;
    }

    /// <summary>Text in one of the three voices (<see cref="Text1"/>, <see cref="Text2"/>, <see cref="Text3"/>) or a status colour.</summary>
    public static TextBlock Text(string text, string brush = Text1, double size = FsUi, bool display = false, bool bold = false, bool wrap = true)
    {
        var t = new TextBlock
        {
            Text = text,
            FontSize = size,
            FontWeight = bold ? FontWeights.Bold : FontWeights.Normal,
            TextWrapping = wrap ? TextWrapping.Wrap : TextWrapping.NoWrap,
            TextTrimming = wrap ? TextTrimming.None : TextTrimming.CharacterEllipsis,
        };
        t.SetResourceReference(TextBlock.ForegroundProperty, brush);
        if (display)
        {
            t.SetResourceReference(TextBlock.FontFamilyProperty, "Font.Display");
        }
        return t;
    }

    /// <summary>The caption of a block: upper case, small, the quietest voice.</summary>
    public static TextBlock Label(string text)
    {
        TextBlock t = Text(text.ToUpper(CultureInfo.InvariantCulture), Text3, FsLabel, display: true, wrap: false);
        t.Margin = new Thickness(0, 0, 0, 8);
        return t;
    }

    /// <summary>The key figure of a view: Space Mono bold, the main ink.</summary>
    public static TextBlock Counter(string digits, double size = 72)
    {
        TextBlock t = Text(digits, Text1, size, display: true, bold: true, wrap: false);
        t.Margin = new Thickness(-3, -8, 0, 0);
        return t;
    }

    /// <summary>The brush key of a state: ● ok, ■ information (running), ✕ danger (failed or refused), ▲ warning (paused).</summary>
    public static string StatusKey(PastilleState state) => state switch
    {
        PastilleState.Running => StatusInfo,
        PastilleState.Failed => StatusDanger,
        PastilleState.Paused => StatusWarn,
        _ => StatusOk,
    };

    /// <summary>The status as a form and a colour, readable in grey: circle, square, cross, triangle.</summary>
    public static Shape Status(PastilleState state, double size = 12)
    {
        string key = StatusKey(state);
        Shape shape = state switch
        {
            PastilleState.Running => new Rectangle { Width = size * 0.82, Height = size * 0.82, RadiusX = size * 0.08, RadiusY = size * 0.08 },
            PastilleState.Failed => new Path
            {
                Data = Geometry.Parse("M 0,0 L 10,10 M 10,0 L 0,10"),
                Stretch = Stretch.Fill,
                Width = size * 0.78,
                Height = size * 0.78,
                StrokeThickness = Math.Max(1.5, size * 0.17),
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
            },
            PastilleState.Paused => new Path { Data = Geometry.Parse("M 5,0 L 10,9 L 0,9 Z"), Stretch = Stretch.Fill, Width = size, Height = size * 0.88 },
            _ => new Ellipse { Width = size, Height = size },
        };
        if (state == PastilleState.Failed)
        {
            shape.SetResourceReference(Shape.StrokeProperty, key);
        }
        else
        {
            shape.SetResourceReference(Shape.FillProperty, key);
        }
        shape.VerticalAlignment = VerticalAlignment.Center;
        shape.HorizontalAlignment = HorizontalAlignment.Center;
        System.Windows.Automation.AutomationProperties.SetName(shape, state.ToString().ToLowerInvariant());
        return shape;
    }

    /// <summary>A hollow ring in the control line: planned, not shipped.</summary>
    public static Shape Hollow(double size = 12)
    {
        var e = new Ellipse { Width = size, Height = size, StrokeThickness = 1.5, VerticalAlignment = VerticalAlignment.Center };
        e.SetResourceReference(Shape.StrokeProperty, Line2);
        return e;
    }

    /// <summary>The LED band: <paramref name="count"/> segments, the first <paramref name="lit"/> in <paramref name="litKey"/>.</summary>
    public static UniformGrid LedBand(int lit, string litKey, int count = 30)
    {
        var band = new UniformGrid { Rows = 1, Columns = count, Height = 8, Margin = new Thickness(0, 0, 0, 16) };
        for (int i = 0; i < count; i++)
        {
            var led = new Border();
            led.SetResourceReference(FrameworkElement.StyleProperty, "Lu.Led");
            led.Width = double.NaN;
            led.Height = 8;
            if (i < lit)
            {
                led.SetResourceReference(Border.BackgroundProperty, litKey);
            }
            band.Children.Add(led);
        }
        System.Windows.Automation.AutomationProperties.SetName(band, lit.ToString(CultureInfo.InvariantCulture) + " of " + count.ToString(CultureInfo.InvariantCulture));
        return band;
    }

    /// <summary>The single yellow action of a view (text #1F1F1F on #F2C200), a full-width pill.</summary>
    public static Button Primary(string verb, Action onClick, double height = 52)
    {
        ArgumentNullException.ThrowIfNull(onClick);
        // D glossy (2026-12-11): the flat yellow, then a candy gloss over it (Brush.AccentGloss / AccentGlossRim of
        // Rift.Controls.xaml), then the label. No Effect, no drop shadow.
        var root = new FrameworkElementFactory(typeof(Grid));
        var bd = new FrameworkElementFactory(typeof(Border), "Bd");
        bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(height / 2));
        bd.SetResourceReference(Border.BackgroundProperty, Accent);
        root.AppendChild(bd);
        var gloss = new FrameworkElementFactory(typeof(Border), "Gloss");
        gloss.SetValue(Border.CornerRadiusProperty, new CornerRadius(height / 2));
        gloss.SetValue(Border.BorderThicknessProperty, new Thickness(1.5));
        gloss.SetValue(UIElement.IsHitTestVisibleProperty, false);
        gloss.SetResourceReference(Border.BackgroundProperty, "Brush.AccentGloss");
        gloss.SetResourceReference(Border.BorderBrushProperty, "Brush.AccentGlossRim");
        root.AppendChild(gloss);
        var content = new FrameworkElementFactory(typeof(ContentPresenter));
        content.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
        content.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
        root.AppendChild(content);
        var template = new ControlTemplate(typeof(Button)) { VisualTree = root };
        var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
        hover.Setters.Add(new Setter(Border.BackgroundProperty, new DynamicResourceExtension(AccentHover), "Bd"));
        template.Triggers.Add(hover);
        TextBlock label = Text(verb, AccentInk, 16, display: true, bold: true, wrap: false);
        var button = new Button { Template = template, Content = label, Height = height, Cursor = Cursors.Hand };
        button.Click += (_, _) => onClick();
        System.Windows.Automation.AutomationProperties.SetName(button, verb);
        return button;
    }

    /// <summary>
    /// A neutral button (glass plate, 1 px edge). <paramref name="selected"/> inverts it (main ink, background text): the
    /// chosen filter. Never yellow.
    /// </summary>
    public static Button Secondary(string verb, Action onClick, bool selected = false)
    {
        ArgumentNullException.ThrowIfNull(onClick);
        var bd = new FrameworkElementFactory(typeof(Border), "Bd");
        bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(RadiusSm));
        bd.SetValue(Border.BorderThicknessProperty, new Thickness(1));
        bd.SetValue(Border.PaddingProperty, new Thickness(12, 8, 12, 8));
        bd.SetResourceReference(Border.BackgroundProperty, selected ? Text1 : Glass3);
        bd.SetResourceReference(Border.BorderBrushProperty, selected ? Text1 : GlassEdge);
        var content = new FrameworkElementFactory(typeof(ContentPresenter));
        content.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
        content.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
        bd.AppendChild(content);
        var template = new ControlTemplate(typeof(Button)) { VisualTree = bd };
        if (!selected)
        {
            var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            hover.Setters.Add(new Setter(Border.BorderBrushProperty, new DynamicResourceExtension(Line2), "Bd"));
            template.Triggers.Add(hover);
        }
        TextBlock label = Text(verb, selected ? Surface1 : Text1, FsUi, display: true, bold: selected, wrap: false);
        var button = new Button
        {
            Template = template,
            Content = label,
            Cursor = Cursors.Hand,
            Margin = new Thickness(0, 0, 8, 8),
        };
        button.Click += (_, _) => onClick();
        System.Windows.Automation.AutomationProperties.SetName(button, selected ? verb + " (selected)" : verb);
        return button;
    }

    /// <summary>One control for a choice between options (Heimdall | Loki); <paramref name="selected"/> -1 = none chosen yet.</summary>
    public static UniformGrid Switch(IReadOnlyList<string> options, int selected, Action<int> onSelect)
    {
        ArgumentNullException.ThrowIfNull(options);
        ArgumentNullException.ThrowIfNull(onSelect);
        var grid = new UniformGrid { Rows = 1, Columns = options.Count };
        for (int i = 0; i < options.Count; i++)
        {
            int index = i;
            bool on = i == selected;
            var bd = new FrameworkElementFactory(typeof(Border), "Bd");
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(18));
            bd.SetValue(Border.PaddingProperty, new Thickness(0, 9, 0, 9));
            bd.SetValue(FrameworkElement.MarginProperty, new Thickness(2, 0, 2, 0));
            if (on)
            {
                bd.SetResourceReference(Border.BackgroundProperty, Text1);
            }
            else
            {
                bd.SetValue(Border.BackgroundProperty, Brushes.Transparent);
            }
            var content = new FrameworkElementFactory(typeof(ContentPresenter));
            content.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            bd.AppendChild(content);
            var template = new ControlTemplate(typeof(Button)) { VisualTree = bd };
            if (!on)
            {
                var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
                hover.Setters.Add(new Setter(Border.BackgroundProperty, new DynamicResourceExtension(Glass1), "Bd"));
                template.Triggers.Add(hover);
            }
            var b = new Button
            {
                Template = template,
                Content = Text(options[i], on ? Surface1 : Text2, FsUi, display: true, bold: on, wrap: false),
                Cursor = on ? Cursors.Arrow : Cursors.Hand,
            };
            b.Click += (_, _) => onSelect(index);
            System.Windows.Automation.AutomationProperties.SetName(b, on ? options[i] + " (selected)" : options[i]);
            grid.Children.Add(b);
        }
        return grid;
    }

    /// <summary>A text link ("history →"): the second voice, the main ink under the pointer.</summary>
    public static Button Link(string text, Action onClick)
    {
        ArgumentNullException.ThrowIfNull(onClick);
        var content = new FrameworkElementFactory(typeof(ContentPresenter));
        var template = new ControlTemplate(typeof(Button)) { VisualTree = content };
        // The label is the button's logical child: it inherits from the button, not from the presenter, so the voice is
        // set on the label itself and swapped under the pointer.
        TextBlock label = Text(text, Text2, 12, display: true, wrap: false);
        var button = new Button
        {
            Template = template,
            Content = label,
            Cursor = Cursors.Hand,
            HorizontalAlignment = HorizontalAlignment.Left,
            Background = Brushes.Transparent,
        };
        button.MouseEnter += (_, _) => label.SetResourceReference(TextBlock.ForegroundProperty, Text1);
        button.MouseLeave += (_, _) => label.SetResourceReference(TextBlock.ForegroundProperty, Text2);
        button.Click += (_, _) => onClick();
        System.Windows.Automation.AutomationProperties.SetName(button, text);
        return button;
    }

    /// <summary>The small close cross of a plain window, in its top-right corner.</summary>
    public static Button Close(Action onClick)
    {
        ArgumentNullException.ThrowIfNull(onClick);
        var bd = new FrameworkElementFactory(typeof(Border), "Bd");
        bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(12));
        bd.SetValue(Border.BackgroundProperty, Brushes.Transparent);
        var cross = new FrameworkElementFactory(typeof(Path), "X");
        cross.SetValue(Path.DataProperty, Geometry.Parse("M 0,0 L 8,8 M 8,0 L 0,8"));
        cross.SetValue(Shape.StrokeThicknessProperty, 1.4);
        cross.SetValue(Shape.StrokeStartLineCapProperty, PenLineCap.Round);
        cross.SetValue(Shape.StrokeEndLineCapProperty, PenLineCap.Round);
        cross.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
        cross.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
        cross.SetResourceReference(Shape.StrokeProperty, Text3);
        bd.AppendChild(cross);
        var template = new ControlTemplate(typeof(Button)) { VisualTree = bd };
        var hover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
        hover.Setters.Add(new Setter(Border.BackgroundProperty, new DynamicResourceExtension(Glass1), "Bd"));
        hover.Setters.Add(new Setter(Shape.StrokeProperty, new DynamicResourceExtension(Text1), "X"));
        template.Triggers.Add(hover);
        var button = new Button
        {
            Template = template,
            Width = 24,
            Height = 24,
            Cursor = Cursors.Hand,
            HorizontalAlignment = HorizontalAlignment.Right,
            VerticalAlignment = VerticalAlignment.Top,
            Focusable = false,
            ToolTip = "close (Esc)",
        };
        button.Click += (_, _) => onClick();
        System.Windows.Automation.AutomationProperties.SetName(button, "close");
        return button;
    }

    /// <summary>A caption above a value in the second voice: one line of a details block.</summary>
    public static StackPanel Field(string label, string value, string? aside = null)
    {
        var stack = new StackPanel { Margin = new Thickness(0, 0, 0, 12) };
        TextBlock l = Label(label);
        l.Margin = new Thickness(0, 0, 0, 3);
        stack.Children.Add(l);
        stack.Children.Add(Text(value, Text1, 12));
        if (!string.IsNullOrEmpty(aside))
        {
            stack.Children.Add(Text(aside, Text2, FsLabel));
        }
        return stack;
    }
}
