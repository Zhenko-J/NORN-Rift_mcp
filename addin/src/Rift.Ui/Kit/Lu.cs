// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using System.Windows.Shapes;

namespace Rift.Ui.Kit;

/// <summary>
/// The primitives of design J, built in code over the styles of <c>Design/tokens.xaml</c>: card, page title and its line
/// of help, card title, label above a value, help text, figures, status shape (form + colour), LED band, the single orange
/// action, secondary and small buttons, link, segments, notice, the buttons of the black title bar. Every colour is a role
/// of the theme read by <c>DynamicResource</c> (<see cref="Look"/>), so that a theme change repaints an open window. No
/// <c>Effect</c>. Sentence case everywhere (<see cref="Sentence"/>).
/// </summary>
public static class Lu
{
    // Roles of Theme.Noir.xaml / Theme.Sable.xaml (same keys in both).
    public const string Surface1 = "Brush.Surface1";
    public const string Surface2 = "Brush.Surface2";
    public const string Surface3 = "Brush.Surface3";
    public const string Bed = "Brush.Bed";
    public const string Glass1 = "Brush.Glass1";
    public const string ResinFill = "Brush.Resin";
    public const string ResinRim = "Brush.ResinRim";
    public const string Text1 = "Brush.Text1";
    public const string Text2 = "Brush.Text2";
    public const string Text3 = "Brush.Text3";
    public const string Line1 = "Brush.Line1";
    public const string Line2 = "Brush.Line2";
    public const string FieldLine = "Brush.FieldLine";
    public const string Accent = "Brush.Accent";
    public const string AccentInk = "Brush.AccentInk";
    public const string AccentHover = "Brush.AccentHover";
    public const string AccentText = "Brush.AccentText";
    public const string AccentEdge = "Brush.AccentEdge";
    public const string StatusOk = "Brush.StatusOk";
    public const string StatusWarn = "Brush.StatusWarn";
    public const string StatusDanger = "Brush.StatusDanger";
    public const string StatusInfo = "Brush.StatusInfo";
    public const string LedOff = "Brush.LedOff";
    public const string Shell = "Brush.Shell";
    public const string ShellText1 = "Brush.ShellText1";
    public const string ShellText2 = "Brush.ShellText2";
    public const string ShellText3 = "Brush.ShellText3";
    public const string ShellLine = "Brush.ShellLine";

    /// <summary>Every role key the kit reads (the tests check both themes define them).</summary>
    public static readonly IReadOnlyList<string> Roles = new[]
    {
        Surface1, Surface2, Surface3, Bed, Glass1, ResinFill, ResinRim, Text1, Text2, Text3, Line1, Line2, FieldLine,
        Accent, AccentInk, AccentHover, AccentText, AccentEdge, StatusOk, StatusWarn, StatusDanger, StatusInfo, LedOff,
        Shell, ShellText1, ShellText2, ShellText3, ShellLine, "Brush.WindowBody", "Brush.SegOn", "Brush.SegOnInk",
        "Brush.StatusOkSoft", "Brush.StatusWarnSoft", "Brush.StatusDangerSoft", "Brush.StatusInfoSoft",
    };

    public const double RadiusLg = 14;
    public const double RadiusSm = 6;
    public const double FsUi = 14;
    public const double FsLabel = 13;

    /// <summary>Space between two cards.</summary>
    public const double Gap = 16;

    /// <summary>"history" → "History": sentence case for a label written in lower case in the code.</summary>
    public static string Sentence(string text) =>
        string.IsNullOrEmpty(text) ? text : char.ToUpper(text[0], CultureInfo.InvariantCulture) + text[1..];

    /// <summary>A card (style <c>Lu.Card</c>): flat, 1 px rim, radius 14; one group of information per card.</summary>
    public static Border Card(UIElement child, string? title = null, Thickness? padding = null)
    {
        UIElement content = child;
        if (title is not null)
        {
            var stack = new StackPanel();
            stack.Children.Add(CardTitle(title));
            stack.Children.Add(child);
            content = stack;
        }
        var card = new Border { Child = content };
        card.SetResourceReference(FrameworkElement.StyleProperty, "Lu.Card");
        if (padding is { } p)
        {
            card.Padding = p;
        }
        card.Margin = new Thickness(0, 0, 0, Gap);
        return card;
    }

    /// <summary>The card of design I's name, kept for the callers: same as <see cref="Card"/>.</summary>
    public static Border Resin(UIElement child, Thickness? padding = null) => Card(child, null, padding);

    /// <summary>Text in one of the voices (<see cref="Text1"/>, <see cref="Text2"/>, <see cref="Text3"/>) or a status colour.</summary>
    public static TextBlock Text(string text, string brush = Text1, double size = FsUi, bool display = false, bool bold = false, bool wrap = true)
    {
        var t = new TextBlock
        {
            Text = text,
            FontSize = size,
            FontWeight = bold ? FontWeights.SemiBold : FontWeights.Medium,
            TextWrapping = wrap ? TextWrapping.Wrap : TextWrapping.NoWrap,
            TextTrimming = wrap ? TextTrimming.None : TextTrimming.CharacterEllipsis,
        };
        t.SetResourceReference(TextBlock.ForegroundProperty, brush);
        t.SetResourceReference(TextBlock.FontFamilyProperty, display ? "Font.Display" : "Font.Ui");
        return t;
    }

    private static TextBlock Styled(string text, string style)
    {
        var t = new TextBlock { Text = text };
        t.SetResourceReference(FrameworkElement.StyleProperty, style);
        return t;
    }

    /// <summary>The title of a screen (24 semi-bold), first thing of the content.</summary>
    public static TextBlock PageTitle(string text) => Styled(text, "Lu.PageTitle");

    /// <summary>The line under the title that says what the screen is for.</summary>
    public static TextBlock PageSubtitle(string text) => Styled(text, "Lu.PageSubtitle");

    /// <summary>The title of a card (16 semi-bold), sentence case.</summary>
    public static TextBlock CardTitle(string text) => Styled(Sentence(text), "Lu.CardTitle");

    /// <summary>The caption of a block: the card title of design J (no capitals any more).</summary>
    public static TextBlock Label(string text) => CardTitle(text);

    /// <summary>A label above a value (13 semi-bold, text-2).</summary>
    public static TextBlock FieldLabel(string text) => Styled(Sentence(text), "Lu.FieldLabel");

    /// <summary>Help, remark, unit (13, text-3).</summary>
    public static TextBlock Aside(string text) => Styled(text, "Lu.Aside");

    /// <summary>A path or a code in the fixed-width font.</summary>
    public static TextBlock Code(string text) => Styled(text, "Lu.Code");

    /// <summary>A figure (30 semi-bold).</summary>
    public static TextBlock Counter(string digits) => Styled(digits, "Lu.Counter");

    /// <summary>The one key figure of a view (56 semi-bold).</summary>
    public static TextBlock Numeral(string digits) => Styled(digits, "Lu.Numeral");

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
            PastilleState.Running => new Rectangle { Width = size * 0.82, Height = size * 0.82, RadiusX = size * 0.12, RadiusY = size * 0.12 },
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

    /// <summary>The content of a button: an optional stroke icon (before the text, or after it), then the label.</summary>
    private static object Content(string verb, string? icon, bool iconAfter)
    {
        if (icon is null)
        {
            return new TextBlock { Text = verb, VerticalAlignment = VerticalAlignment.Center };
        }
        var row = new StackPanel { Orientation = Orientation.Horizontal };
        var glyph = new Glyph(icon, 16) { Margin = iconAfter ? new Thickness(8, 0, 0, 0) : new Thickness(0, 0, 8, 0) };
        var label = new TextBlock { Text = verb, VerticalAlignment = VerticalAlignment.Center };
        if (iconAfter)
        {
            row.Children.Add(label);
            row.Children.Add(glyph);
        }
        else
        {
            row.Children.Add(glyph);
            row.Children.Add(label);
        }
        return row;
    }

    private static Button Styled(string verb, Action onClick, string style, string? icon, bool iconAfter)
    {
        ArgumentNullException.ThrowIfNull(onClick);
        var button = new Button { Content = Content(verb, icon, iconAfter) };
        button.SetResourceReference(FrameworkElement.StyleProperty, style);
        button.Click += (_, _) => onClick();
        System.Windows.Automation.AutomationProperties.SetName(button, verb);
        return button;
    }

    /// <summary>The single orange action of a screen (style <c>Lu.ButtonPrimary</c>, 40 px), at the right of the footer.</summary>
    public static Button Primary(string verb, Action onClick, string? icon = null) => Styled(verb, onClick, "Lu.ButtonPrimary", icon, false);

    /// <summary>Any other action (style <c>Lu.ButtonSecondary</c>, 40 px): card surface with an outline. Never orange.</summary>
    public static Button Secondary(string verb, Action onClick, string? icon = null) => Styled(verb, onClick, "Lu.ButtonSecondary", icon, false);

    /// <summary>A small action inside a card (style <c>Lu.ButtonSmall</c>, 32 px).</summary>
    public static Button Small(string verb, Action onClick, string? icon = null) => Styled(verb, onClick, "Lu.ButtonSmall", icon, false);

    /// <summary>A text link in the accent text colour, underlined on hover; <paramref name="icon"/> after the text.</summary>
    public static Button Link(string text, Action onClick, string? icon = null) => Styled(text, onClick, "Lu.Link", icon, true);

    /// <summary>
    /// One choice among a few options as segments (Heimdall | Loki, a filter): the chosen one in orange.
    /// <paramref name="selected"/> -1 = none chosen yet. The name of each segment is its option, with " (selected)" when chosen.
    /// </summary>
    public static Border Segments(IReadOnlyList<string> options, int selected, Action<int> onSelect, bool fill = false)
    {
        ArgumentNullException.ThrowIfNull(options);
        ArgumentNullException.ThrowIfNull(onSelect);
        Panel row = fill ? new UniformGrid { Rows = 1, Columns = options.Count } : new StackPanel { Orientation = Orientation.Horizontal };
        string group = "seg-" + Guid.NewGuid().ToString("N");
        for (int i = 0; i < options.Count; i++)
        {
            int index = i;
            bool on = i == selected;
            var segment = new RadioButton { Content = options[i], GroupName = group, IsChecked = on };
            segment.SetResourceReference(FrameworkElement.StyleProperty, "Lu.Segment");
            segment.Checked += (_, _) =>
            {
                if (!on)
                {
                    onSelect(index);
                }
            };
            System.Windows.Automation.AutomationProperties.SetName(segment, on ? options[i] + " (selected)" : options[i]);
            row.Children.Add(segment);
        }
        var bar = new Border { Child = row };
        bar.SetResourceReference(FrameworkElement.StyleProperty, "Lu.SegmentBar");
        if (fill)
        {
            bar.HorizontalAlignment = HorizontalAlignment.Stretch;
        }
        return bar;
    }

    /// <summary>A message inside a screen: <c>Lu.NoticeWarn</c> with the warning icon, <c>Lu.Notice</c> with the info icon.</summary>
    public static Border Notice(string text, bool warn = false)
    {
        var row = new DockPanel();
        var glyph = new Glyph(warn ? "Icon.Warning" : "Icon.Info", 18) { Margin = new Thickness(0, 1, 10, 0), VerticalAlignment = VerticalAlignment.Top };
        glyph.SetResourceReference(Glyph.ForegroundProperty, warn ? StatusWarn : StatusInfo);
        DockPanel.SetDock(glyph, Dock.Left);
        row.Children.Add(glyph);
        row.Children.Add(Text(text, Text1, 13));
        var notice = new Border { Child = row };
        notice.SetResourceReference(FrameworkElement.StyleProperty, warn ? "Lu.NoticeWarn" : "Lu.Notice");
        return notice;
    }

    /// <summary>A 32 px button of the black title bar (the close cross), a stroke icon in the frame's text colour.</summary>
    public static Button BarButton(string icon, string name, string tip, Action onClick)
    {
        ArgumentNullException.ThrowIfNull(onClick);
        var button = new Button { Content = new Glyph(icon, 16), ToolTip = tip };
        button.SetResourceReference(FrameworkElement.StyleProperty, "Lu.Close");
        button.Click += (_, _) => onClick();
        System.Windows.Automation.AutomationProperties.SetName(button, name);
        return button;
    }

    /// <summary>A label above a value, and an optional line of help: one entry of a details card.</summary>
    public static StackPanel Field(string label, string value, string? aside = null, bool code = false)
    {
        var stack = new StackPanel { Margin = new Thickness(0, 0, 0, 16) };
        stack.Children.Add(FieldLabel(label));
        TextBlock v = code ? Code(value) : Text(value, Text1, FsUi);
        v.TextWrapping = TextWrapping.Wrap;
        stack.Children.Add(v);
        if (!string.IsNullOrEmpty(aside))
        {
            TextBlock a = Aside(aside);
            a.Margin = new Thickness(0, 2, 0, 0);
            stack.Children.Add(a);
        }
        return stack;
    }
}
