// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;

using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// The Tools window (UI gate 3, tranche 5; design I): numeral = number of tools, full circle = shipped, hollow = planned, a
/// filter by risk; the same catalogue as docs/TOOLS.md and the pamphlet (embedded <c>tools.json</c>).
/// </summary>
public sealed class ToolsWindow : RiftWindow
{
    private readonly ToolCatalog _catalog;
    private string? _risk;

    public ToolsWindow(ToolCatalog catalog, IntPtr owner)
        : base("tools", owner, 900, 720, TimeSpan.FromSeconds(30))
    {
        _catalog = catalog ?? throw new ArgumentNullException(nameof(catalog));
    }

    protected override object Fingerprint() => _risk ?? "*";

    protected override UIElement Build()
    {
        StackPanel heading = Heading("tools", _catalog.Tools.Count.ToString(CultureInfo.InvariantCulture),
            N(_catalog.Shipped) + " shipped · " + N(_catalog.Tools.Count - _catalog.Shipped) + " planned · current wave " + _catalog.CurrentWave);

        var filters = new WrapPanel { Margin = new Thickness(0, 18, 0, 4) };
        filters.Children.Add(Filter("all", null));
        foreach (string risk in _catalog.Risks)
        {
            filters.Children.Add(Filter(risk.Replace('_', ' '), risk));
        }
        heading.Children.Add(filters);
        heading.Children.Add(Lu.Text("auto: reads only · ask: your approval in the assistant · never auto: always asked, writes the model", Lu.Text3, 11));
        var body = new StackPanel();
        body.Children.Add(Lu.Resin(heading, new Thickness(26, 22, 26, 22)));

        var list = new StackPanel();
        foreach (ToolEntry t in _catalog.Filter(_risk))
        {
            var row = new Grid { Margin = new Thickness(0, 0, 0, 12) };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(26) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            FrameworkElement dot = t.Shipped ? Lu.Status(PastilleState.Done, 11) : Lu.Hollow(11);
            dot.VerticalAlignment = VerticalAlignment.Top;
            dot.HorizontalAlignment = HorizontalAlignment.Left;
            dot.Margin = new Thickness(0, 4, 0, 0);
            row.Children.Add(dot);
            var text = new StackPanel();
            text.Children.Add(Lu.Text(t.Name, Lu.Text1, 13, display: true));
            text.Children.Add(Lu.Text(t.Wave + " · " + t.Toolset + " · " + t.Risk.Replace('_', ' ') + (t.Shipped ? "" : " · planned"), Lu.Text3, 11));
            text.Children.Add(Lu.Text(t.Description, Lu.Text2, 12));
            Grid.SetColumn(text, 1);
            row.Children.Add(text);
            list.Children.Add(row);
        }
        body.Children.Add(Lu.Resin(list, new Thickness(22, 18, 22, 8)));
        return body;
    }

    private Button Filter(string verb, string? risk) => Lu.Secondary(verb, () =>
    {
        _risk = risk;
        Refresh(true);
    }, _risk == risk);

    private static string N(int n) => n.ToString(CultureInfo.InvariantCulture);
}
