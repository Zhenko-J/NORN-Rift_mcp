// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

using Rift.Core;
using Rift.Core.Logging;
using Rift.Ui.Kit;

namespace Rift.Ui;

/// <summary>
/// The in-Revit activity card (ADR-023, UI gate 1): a small non-modal WPF window built in code (no compiled XAML, no BAML
/// lookup from the isolated load context), owned by Revit's main window, never activated, updated in place, hidden by a
/// timer. Design I: one resin block in the theme of Revit's interface (<see cref="Look"/>), Space Mono, the status as a
/// form and a colour, a caption, a lower-case aside; the code and the message only on failure. No shadow and no
/// <c>Effect</c>. Never script text, never model data.
/// </summary>
public sealed partial class ActivityCard : IDisposable
{
    private const int GwlExStyle = -20;
    internal const int WsExNoActivate = 0x08000000;
    internal const int WsExToolWindow = 0x00000080;

    private readonly Window _window;
    private readonly Border _mark;
    private readonly TextBlock _label;
    private readonly TextBlock _aside;
    private readonly TextBlock _code;
    private readonly TextBlock _message;
    private readonly DispatcherTimer _hide;
    private readonly FileLog _log;
    private readonly IntPtr _owner;

    public ActivityCard(IntPtr revitMainWindow, FileLog log)
    {
        _log = log;
        _owner = revitMainWindow;
        _mark = new Border { Width = 16, Height = 16, VerticalAlignment = VerticalAlignment.Center };
        _label = Lu.Text(string.Empty, Lu.Text2, Lu.FsLabel, display: true, bold: true, wrap: false);
        _label.Margin = new Thickness(10, 0, 0, 0);
        _label.VerticalAlignment = VerticalAlignment.Center;
        var head = new StackPanel { Orientation = Orientation.Horizontal };
        head.Children.Add(_mark);
        head.Children.Add(_label);

        _aside = Lu.Text(string.Empty, Lu.Text1, 14);
        _aside.Margin = new Thickness(0, 10, 0, 0);
        _code = Lu.Code(string.Empty);
        _code.SetResourceReference(TextBlock.ForegroundProperty, Lu.Text3);
        _code.TextTrimming = TextTrimming.CharacterEllipsis;
        _code.Margin = new Thickness(0, 10, 0, 0);
        _message = Lu.Text(string.Empty, Lu.Text2, 13);
        _message.Margin = new Thickness(0, 4, 0, 0);

        var stack = new StackPanel();
        stack.Children.Add(head);
        stack.Children.Add(_aside);
        stack.Children.Add(_code);
        stack.Children.Add(_message);
        Border card = Lu.Resin(stack);
        card.Margin = new Thickness(CardMargin);
        _window = new Window
        {
            WindowStyle = WindowStyle.None,
            ResizeMode = ResizeMode.NoResize,
            AllowsTransparency = true,
            Background = Brushes.Transparent,
            ShowInTaskbar = false,
            ShowActivated = false,
            Focusable = false,
            Topmost = false,
            SizeToContent = SizeToContent.WidthAndHeight,
            MinWidth = Theme.Size.CardMinWidth,
            MaxWidth = Theme.Size.CardMaxWidth,
            Content = card,
            Title = Brand.Product + " activity",
        };
        Look.Attach(_window);
        _window.SourceInitialized += (_, _) => ApplyNoActivate();
        _hide = new DispatcherTimer(DispatcherPriority.Background, _window.Dispatcher) { Interval = TimeSpan.FromSeconds(6) };
        _hide.Tick += (_, _) => UiGuard.Run("activity card hide", Hide);
        Enabled = true;
    }

    public bool Enabled { get; set; }

    /// <summary>For the tests: the window, the pastille and the texts as last shown.</summary>
    internal Window Window => _window;

    /// <summary>The status form now shown (circle, square, cross or triangle).</summary>
    internal Shape Pastille => (Shape)_mark.Child;

    /// <summary>Room left around the block inside the transparent window (no shadow to keep: design J has none).</summary>
    public const double CardMargin = 6;

    internal string Shown => _label.Text + "\n" + _aside.Text + "\n" + _code.Text + "\n" + _message.Text;

    public void Show(CardContent content)
    {
        ArgumentNullException.ThrowIfNull(content);
        if (!Enabled)
        {
            return;
        }
        try
        {
            Fill(content);
            if (!_window.IsVisible)
            {
                if (_owner != IntPtr.Zero && new WindowInteropHelper(_window).Owner == IntPtr.Zero)
                {
                    new WindowInteropHelper(_window).Owner = _owner;
                }
                _window.Show();
            }
            Place();
            _hide.Stop();
            _hide.Start();
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            _log.Write("card show failed: " + ex.GetType().Name + ": " + ex.Message);
        }
    }

    public void Hide()
    {
        try
        {
            _hide.Stop();
            if (_window.IsVisible)
            {
                _window.Hide();
            }
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            _log.Write("card hide failed: " + ex.GetType().Name + ": " + ex.Message);
        }
    }

    public void Dispose()
    {
        try
        {
            _hide.Stop();
            _window.Close();
        }
        catch (InvalidOperationException)
        {
        }
    }

    /// <summary>Puts <paramref name="content"/> in place without showing the window (used by <see cref="Show"/> and the tests).</summary>
    internal void Fill(CardContent content)
    {
        _mark.Child = Lu.Status(content.State, 14);
        // Design J: sentence case, no capitals.
        _label.Text = Brand.Product + " · " + Lu.Sentence(content.Label);
        _aside.Text = content.Aside;
        bool failed = content.Code is not null;
        _code.Text = content.Code ?? string.Empty;
        _code.Visibility = failed ? Visibility.Visible : Visibility.Collapsed;
        _message.Text = content.Message ?? string.Empty;
        _message.Visibility = failed && !string.IsNullOrEmpty(content.Message) ? Visibility.Visible : Visibility.Collapsed;
    }

    /// <summary>Creates the native window without showing it; returns its extended style (for the tests).</summary>
    internal int EnsureHandleAndReadStyle()
    {
        IntPtr hwnd = new WindowInteropHelper(_window).EnsureHandle();
        return GetWindowLongW(hwnd, GwlExStyle);
    }

    private void Place()
    {
        if (_owner == IntPtr.Zero || !GetWindowRect(_owner, out Rect r))
        {
            return;
        }
        _window.UpdateLayout();
        PresentationSource? source = PresentationSource.FromVisual(_window);
        double scale = source?.CompositionTarget?.TransformToDevice.M11 ?? 1.0;
        double width = _window.ActualWidth > 0 ? _window.ActualWidth : _window.MinWidth;
        double height = _window.ActualHeight > 0 ? _window.ActualHeight : 60;
        _window.Left = (r.Right / scale) - width - 24;
        _window.Top = (r.Bottom / scale) - height - 48;
    }

    private void ApplyNoActivate()
    {
        IntPtr hwnd = new WindowInteropHelper(_window).Handle;
        if (hwnd == IntPtr.Zero)
        {
            return;
        }
        int style = GetWindowLongW(hwnd, GwlExStyle);
        _ = SetWindowLongW(hwnd, GwlExStyle, style | WsExNoActivate | WsExToolWindow);
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Rect
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool GetWindowRect(IntPtr hwnd, out Rect rect);

    [LibraryImport("user32.dll")]
    private static partial int GetWindowLongW(IntPtr hwnd, int index);

    [LibraryImport("user32.dll")]
    private static partial int SetWindowLongW(IntPtr hwnd, int index, int value);
}
