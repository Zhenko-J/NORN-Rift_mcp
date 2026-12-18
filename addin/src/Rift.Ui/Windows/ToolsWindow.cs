// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

using Rift.Ui.Kit;

namespace Rift.Ui.Windows;

/// <summary>
/// The Tools window (UI gate 3, tranche 5; design J): the number of tools, full circle = shipped, hollow = planned, a filter
/// by risk (segments); the same catalogue as docs/TOOLS.md and the pamphlet (embedded <c>tools.json</c>).
/// </summary>
public sealed class ToolsWindow : RiftWindow
{
    private readonly ToolCatalog _catalog;
    private string? _risk;

    public ToolsWindow(ToolCatalog catalog, IntPtr owner)
        : base("tools", Look.KitRift, "The tools an assistant can call through RIFT, and what each one asks of you.", owner, 1040, 760,
            TimeSpan.FromSeconds(30))
    {
        _catalog = catalog ?? throw new ArgumentNullException(nameof(catalog));
        MinWidth = 620;
    }

    protected override object Fingerprint() => _risk ?? "*";

    protected override UIElement Build()
    {
        var heading = new StackPanel();
        heading.Children.Add(Lu.Numeral(N(_catalog.Tools.Count)));
        TextBlock counts = Lu.Text(N(_catalog.Shipped) + " shipped · " + N(_catalog.Tools.Count - _catalog.Shipped) + " planned · current wave "
            + _catalog.CurrentWave, Lu.Text2, 14);
        counts.Margin = new Thickness(0, 6, 0, 18);
        heading.Children.Add(counts);
        heading.Children.Add(Lu.FieldLabel("risk"));
        var risks = new List<string?> { null };
        risks.AddRange(_catalog.Risks);
        Border filter = Lu.Segments(risks.Select(r => r is null ? "All" : Lu.Sentence(r.Replace('_', ' '))).ToArray(), risks.IndexOf(_risk), i =>
        {
            _risk = risks[i];
            Refresh(true);
        });
        heading.Children.Add(filter);
        TextBlock legend = Lu.Aside("Auto: reads only · ask: your approval in the assistant · never auto: always asked, writes the model");
        legend.Margin = new Thickness(0, 10, 0, 0);
        heading.Children.Add(legend);
        var body = new StackPanel();
        body.Children.Add(Lu.Card(heading, "Catalogue"));

        var list = new StackPanel();
        foreach (ToolEntry t in _catalog.Filter(_risk))
        {
            var row = new Grid { Margin = new Thickness(0, 0, 0, 14) };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(26) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            FrameworkElement dot = t.Shipped ? Lu.Status(PastilleState.Done, 11) : Lu.Hollow(11);
            dot.VerticalAlignment = VerticalAlignment.Top;
            dot.HorizontalAlignment = HorizontalAlignment.Left;
            dot.Margin = new Thickness(0, 5, 0, 0);
            row.Children.Add(dot);
            var text = new StackPanel();
            text.Children.Add(Lu.Code(t.Name));
            TextBlock meta = Lu.Aside(t.Wave + " · " + t.Toolset + " · " + t.Risk.Replace('_', ' ') + (t.Shipped ? "" : " · planned"));
            meta.Margin = new Thickness(0, 2, 0, 2);
            text.Children.Add(meta);
            text.Children.Add(Lu.Text(t.Description, Lu.Text2, 14));
            Grid.SetColumn(text, 1);
            row.Children.Add(text);
            list.Children.Add(row);
        }
        string title = _risk is null ? "All tools" : Lu.Sentence(_risk.Replace('_', ' ')) + " tools";
        body.Children.Add(Lu.Card(list, title));
        return body;
    }

    protected override UIElement? FooterAside() => Lu.Aside("Full circle: shipped · hollow circle: planned");

    private static string N(int n) => n.ToString(CultureInfo.InvariantCulture);
}
