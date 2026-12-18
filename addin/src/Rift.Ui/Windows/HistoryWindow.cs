// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;

using Rift.Core.Activity;
using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// The History window (UI gate 3, tranches 4 and 6; design J): a card "This session" with the number of calls, the summary
/// and the status forms of the last 49 calls, then a card with one line per call — time, tool, result, code, duration and,
/// for a change, what it added, modified or deleted. A long job is one line that turns from the running square to its final
/// state. Never script text, never model values.
/// </summary>
public sealed class HistoryWindow : RiftWindow
{
    private static readonly string[] s_headers = { "Time", "Tool", "Result", "Code", "Duration", "Changes" };
    private readonly IUiHost _host;

    public HistoryWindow(IUiHost host, IntPtr owner)
        : base("history", Look.KitHistory, "Every call of the assistant in this Revit session, newest first.", owner, 1060, 740,
            TimeSpan.FromMilliseconds(500))
    {
        _host = host ?? throw new ArgumentNullException(nameof(host));
        MinWidth = 720;
    }

    protected override object Fingerprint() => _host.Activity().Version;

    protected override UIElement Build()
    {
        ActivitySnapshot s = _host.Activity();
        var heading = new StackPanel();
        heading.Children.Add(Lu.Numeral(s.Total.ToString(CultureInfo.InvariantCulture)));
        TextBlock summary = Lu.Text(s.Total == 0 ? "No call yet · every call of the assistant appears here" : HistoryView.Summary(s), Lu.Text2, 14);
        summary.Margin = new Thickness(0, 6, 0, 0);
        heading.Children.Add(summary);
        if (s.Records.Count > 0)
        {
            Panel grid = StatusGrid(HistoryView.Grid(s));
            grid.Margin = new Thickness(0, 16, 0, 0);
            heading.Children.Add(grid);
        }
        var body = new StackPanel();
        body.Children.Add(Lu.Card(heading, "This session"));
        if (s.Records.Count > 0)
        {
            body.Children.Add(Table(HistoryView.Rows(s)));
        }
        return body;
    }

    protected override UIElement? FooterAside()
    {
        ActivitySnapshot s = _host.Activity();
        return s.Records.Count > HistoryView.RowsMax
            ? Lu.Aside("Showing the last " + HistoryView.RowsMax.ToString(CultureInfo.InvariantCulture) + " calls")
            : Lu.Aside("Hover a code for its message, a change for its detail by category");
    }

    /// <summary>The last calls as status forms, seven per row, oldest first.</summary>
    private static Panel StatusGrid(IReadOnlyList<PastilleState> states)
    {
        const double cell = 22;
        var grid = new WrapPanel { Width = 7 * cell, HorizontalAlignment = HorizontalAlignment.Left };
        foreach (PastilleState state in states)
        {
            grid.Children.Add(new Border { Width = cell, Height = cell, Child = Lu.Status(state, 13) });
        }
        return grid;
    }

    private static Border Table(IReadOnlyList<HistoryRow> rows)
    {
        var grid = new Grid();
        foreach (GridLength width in new[]
        {
            new GridLength(84), new GridLength(2, GridUnitType.Star), new GridLength(1, GridUnitType.Star),
            new GridLength(1.2, GridUnitType.Star), new GridLength(90), new GridLength(1.6, GridUnitType.Star),
        })
        {
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = width });
        }
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        for (int c = 0; c < s_headers.Length; c++)
        {
            TextBlock h = Lu.FieldLabel(s_headers[c]);
            h.Margin = new Thickness(0, 0, 8, 8);
            Place(grid, h, 0, c);
        }
        int r = 1;
        foreach (HistoryRow row in rows)
        {
            grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(36) });
            var rule = new Border { BorderThickness = new Thickness(0, 1, 0, 0) };
            rule.SetResourceReference(Border.BorderBrushProperty, Lu.Line1);
            Grid.SetColumnSpan(rule, s_headers.Length);
            Place(grid, rule, r, 0);

            Place(grid, Cell(row.Time, quiet: true), r, 0);
            var tool = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            var mark = Lu.Status(row.State, 11);
            mark.Margin = new Thickness(0, 0, 10, 0);
            tool.Children.Add(mark);
            tool.Children.Add(Cell(row.Tool));
            Place(grid, tool, r, 1);
            // The word of the status, in the colour of its form (form + word).
            TextBlock result = Cell(Lu.Sentence(row.Result));
            result.SetResourceReference(TextBlock.ForegroundProperty, Lu.StatusKey(row.State));
            Place(grid, result, r, 2);
            TextBlock code = Cell(row.Code ?? "", quiet: true);
            if (row.Message is not null)
            {
                code.ToolTip = string.IsNullOrEmpty(row.Code) ? row.Message : row.Code + " · " + row.Message;
            }
            Place(grid, code, r, 3);
            Place(grid, Cell(row.Duration, quiet: true), r, 4);
            TextBlock changes = Cell(row.Changes ?? "");
            if (row.ChangeDetail is not null)
            {
                changes.ToolTip = row.ChangeDetail;
                changes.TextDecorations = TextDecorations.Underline;
            }
            Place(grid, changes, r, 5);
            r++;
        }
        return Lu.Card(grid, "Calls");
    }

    private static TextBlock Cell(string text, bool quiet = false)
    {
        TextBlock t = Lu.Text(text, quiet ? Lu.Text3 : Lu.Text1, 13, wrap: false);
        t.Margin = new Thickness(0, 0, 8, 0);
        t.VerticalAlignment = VerticalAlignment.Center;
        if (text.Length > 0)
        {
            // A cell cut by its column still shows its whole text under the pointer.
            t.ToolTip = text;
        }
        return t;
    }

    private static void Place(Grid grid, UIElement e, int row, int column)
    {
        Grid.SetRow(e, row);
        Grid.SetColumn(e, column);
        grid.Children.Add(e);
    }
}
