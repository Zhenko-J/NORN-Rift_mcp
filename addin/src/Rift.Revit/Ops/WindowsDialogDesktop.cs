// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Automation;

using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Scripting.See;

namespace Rift.Revit.Ops;

/// <summary>
/// ADR-043, domain see: <see cref="IDialogDesktop"/> over the windows of Revit's own process, called from the pipe thread
/// while a modal dialog blocks the API thread. Finding the dialog sends no window message (enumeration, owner, enabled
/// state, <c>InternalGetWindowText</c>, like <see cref="Dispatch.BusyProbe"/>). Reading its controls uses UI Automation (Revit's
/// WPF dialogs and task dialogs have no child windows), and Win32 child windows when UI Automation finds no button, with
/// <c>SendMessageTimeout(WM_GETTEXT)</c> that gives up on a hung window. Pressing a button is UI Automation's Invoke, or
/// a posted <c>WM_COMMAND/BN_CLICKED</c> to the dialog. Every window and element is checked to belong to this process;
/// nothing types text or sets a value. Each UI Automation call is bounded by <see cref="UiaTimeout"/>.
/// </summary>
internal sealed partial class WindowsDialogDesktop : IDialogDesktop
{
    public static readonly TimeSpan UiaTimeout = TimeSpan.FromSeconds(5);

    private const int MaxControls = 400;
    private const int MaxDepth = 12;
    private const uint GwOwner = 4;
    private const int GwlStyle = -16;
    private const int GwlExStyle = -20;
    private const long WsExNoActivate = 0x08000000L;
    private const uint WmGetText = 0x000D;
    private const uint WmCommand = 0x0111;
    private const uint SmtoAbortIfHung = 0x0002;
    private const uint SmtoBlock = 0x0001;
    private const long EsReadOnly = 0x0800L;
    private const long BsTypeMask = 0x000FL;

    private readonly FileLog _log;
    private readonly int _pid = Environment.ProcessId;

    public WindowsDialogDesktop(FileLog log)
    {
        _log = log;
    }

    private sealed record UiaToken(AutomationElement Element);

    private sealed record Win32Token(IntPtr Hwnd, int ControlId);

    public IReadOnlyList<TopWindow> Windows()
    {
        var handles = new List<IntPtr>();
        GCHandle box = GCHandle.Alloc(handles);
        try
        {
            unsafe
            {
                EnumWindows(&CollectWindow, GCHandle.ToIntPtr(box));
            }
        }
        finally
        {
            box.Free();
        }
        var windows = new List<TopWindow>();
        foreach (IntPtr hwnd in handles)
        {
            if (!OwnProcess(hwnd))
            {
                continue;
            }
            long ex = GetWindowLongPtrW(hwnd, GwlExStyle).ToInt64();
            windows.Add(new TopWindow(hwnd.ToInt64(), GetWindow(hwnd, GwOwner).ToInt64(), Title(hwnd), ClassName(hwnd),
                IsWindowVisible(hwnd), IsWindowEnabled(hwnd), (ex & WsExNoActivate) != 0));
        }
        return windows;
    }

    public long LastActivePopup(long root) => GetLastActivePopup(new IntPtr(root)).ToInt64();

    public bool Exists(long handle)
    {
        var hwnd = new IntPtr(handle);
        return IsWindow(hwnd) && IsWindowVisible(hwnd);
    }

    public DialogContent Read(TopWindow dialog)
    {
        ArgumentNullException.ThrowIfNull(dialog);
        var hwnd = new IntPtr(dialog.Handle);
        if (!OwnProcess(hwnd))
        {
            throw new OperationException(DialogInspector.DialogChanged, "the dialog is no longer a window of Revit", refused: true);
        }
        IReadOnlyList<DialogControl> uia = Array.Empty<DialogControl>();
        try
        {
            Task<IReadOnlyList<DialogControl>> task = Task.Run(() => ReadUia(hwnd));
            if (task.Wait(UiaTimeout))
            {
                uia = task.Result;
            }
            else
            {
                _log.Write("dialog: UI Automation did not answer in " + UiaTimeout.TotalSeconds + " s");
            }
        }
        catch (AggregateException ex)
        {
            _log.Write("dialog: UI Automation read failed: " + ex.InnerException?.GetType().Name + " " + ex.InnerException?.Message);
        }
        foreach (DialogControl c in uia)
        {
            if (c.Part == DialogPart.Button)
            {
                return new DialogContent(uia, "uia");
            }
        }
        IReadOnlyList<DialogControl> win32 = ReadWin32(hwnd);
        foreach (DialogControl c in win32)
        {
            if (c.Part == DialogPart.Button)
            {
                return new DialogContent(win32, "win32");
            }
        }
        return new DialogContent(uia.Count > 0 ? uia : win32, "none");
    }

    public void Press(TopWindow dialog, DialogControl button)
    {
        ArgumentNullException.ThrowIfNull(dialog);
        ArgumentNullException.ThrowIfNull(button);
        var hwnd = new IntPtr(dialog.Handle);
        if (!OwnProcess(hwnd))
        {
            throw new OperationException(DialogInspector.DialogChanged, "the dialog is no longer a window of Revit: nothing was pressed", refused: true);
        }
        switch (button.Token)
        {
            case UiaToken uia:
                Task task = Task.Run(() =>
                {
                    if (uia.Element.Current.ProcessId != _pid)
                    {
                        throw new InvalidOperationException("the button is not in Revit's process");
                    }
                    ((InvokePattern)uia.Element.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
                });
                try
                {
                    if (!task.Wait(UiaTimeout))
                    {
                        _log.Write("dialog: Invoke still running after " + UiaTimeout.TotalSeconds + " s (the dialog's own work)");
                    }
                }
                catch (AggregateException ex)
                {
                    throw new OperationException(DialogInspector.DialogRefused, "the button could not be pressed: "
                        + (ex.InnerException?.Message ?? ex.Message), refused: true);
                }
                break;
            case Win32Token w32:
                if (!OwnProcess(w32.Hwnd) || !IsWindowEnabled(w32.Hwnd))
                {
                    throw new OperationException(DialogInspector.DialogRefused, "the button is gone or disabled: nothing was pressed", refused: true);
                }
                // WM_COMMAND with BN_CLICKED (high word 0) from the button: what a click sends its dialog; posted, so the
                // pipe thread never waits on the dialog's thread.
                var wParam = new IntPtr(w32.ControlId & 0xFFFF);
                if (!PostMessageW(hwnd, WmCommand, wParam, w32.Hwnd))
                {
                    throw new OperationException(DialogInspector.DialogRefused, "Windows refused the click (error "
                        + Marshal.GetLastPInvokeError() + "): nothing was pressed", refused: true);
                }
                break;
            default:
                throw new OperationException(DialogInspector.DialogRefused, "this button cannot be pressed", refused: true);
        }
    }

    private IReadOnlyList<DialogControl> ReadUia(IntPtr hwnd)
    {
        var controls = new List<DialogControl>();
        AutomationElement root = AutomationElement.FromHandle(hwnd);
        if (root.Current.ProcessId != _pid)
        {
            return controls;
        }
        Walk(TreeWalker.ControlViewWalker, root, 0, controls);
        return controls;
    }

    private void Walk(TreeWalker walker, AutomationElement parent, int depth, List<DialogControl> controls)
    {
        if (depth > MaxDepth)
        {
            return;
        }
        AutomationElement? child = walker.GetFirstChild(parent);
        while (child is not null && controls.Count < MaxControls)
        {
            AutomationElement.AutomationElementInformation info = child.Current;
            ControlType type = info.ControlType;
            if (info.ProcessId != _pid || type == ControlType.TitleBar || type == ControlType.MenuBar || type == ControlType.ScrollBar)
            {
                child = walker.GetNextSibling(child);
                continue;
            }
            if (type == ControlType.Button || type == ControlType.SplitButton)
            {
                bool invokable = child.TryGetCurrentPattern(InvokePattern.Pattern, out _);
                controls.Add(new DialogControl(DialogPart.Button, info.Name ?? string.Empty, info.IsEnabled && invokable, new UiaToken(child)));
            }
            else if (type == ControlType.Text)
            {
                controls.Add(new DialogControl(DialogPart.Text, info.Name ?? string.Empty, info.IsEnabled));
            }
            else if (type == ControlType.Edit || type == ControlType.Document || type == ControlType.ComboBox || type == ControlType.Spinner)
            {
                // A read-only box shows text (some dialogs put their message there); an editable one asks for input.
                if (child.TryGetCurrentPattern(ValuePattern.Pattern, out object? value) && value is ValuePattern vp && vp.Current.IsReadOnly)
                {
                    controls.Add(new DialogControl(DialogPart.Text, vp.Current.Value ?? string.Empty, info.IsEnabled));
                }
                else if (type == ControlType.ComboBox && !child.TryGetCurrentPattern(ValuePattern.Pattern, out _))
                {
                    controls.Add(new DialogControl(DialogPart.Other, info.Name ?? string.Empty, info.IsEnabled));
                }
                else
                {
                    controls.Add(new DialogControl(DialogPart.Input, info.Name ?? string.Empty, info.IsEnabled));
                }
                if (type == ControlType.ComboBox)
                {
                    child = walker.GetNextSibling(child);
                    continue;
                }
            }
            else if (type == ControlType.Hyperlink)
            {
                // A link opens a page or a help topic: shown as text, never pressed.
                controls.Add(new DialogControl(DialogPart.Text, info.Name ?? string.Empty, info.IsEnabled));
            }
            if (type != ControlType.Button && type != ControlType.SplitButton)
            {
                Walk(walker, child, depth + 1, controls);
            }
            child = walker.GetNextSibling(child);
        }
    }

    private IReadOnlyList<DialogControl> ReadWin32(IntPtr dialog)
    {
        var handles = new List<IntPtr>();
        GCHandle box = GCHandle.Alloc(handles);
        try
        {
            unsafe
            {
                EnumChildWindows(dialog, &CollectWindow, GCHandle.ToIntPtr(box));
            }
        }
        finally
        {
            box.Free();
        }
        var controls = new List<DialogControl>();
        foreach (IntPtr hwnd in handles)
        {
            if (controls.Count >= MaxControls || !IsWindowVisible(hwnd) || !OwnProcess(hwnd))
            {
                continue;
            }
            string cls = ClassName(hwnd);
            long style = GetWindowLongPtrW(hwnd, GwlStyle).ToInt64();
            bool enabled = IsWindowEnabled(hwnd);
            string text = Text(hwnd);
            if (string.Equals(cls, "Button", StringComparison.OrdinalIgnoreCase))
            {
                long kind = style & BsTypeMask;
                if (kind is 0 or 1 or 0xE or 0xF)
                {
                    controls.Add(new DialogControl(DialogPart.Button, text, enabled, new Win32Token(hwnd, GetDlgCtrlID(hwnd))));
                }
                else if (kind != 7)
                {
                    controls.Add(new DialogControl(DialogPart.Other, text, enabled));
                }
            }
            else if (string.Equals(cls, "Static", StringComparison.OrdinalIgnoreCase))
            {
                controls.Add(new DialogControl(DialogPart.Text, text, enabled));
            }
            else if (cls.StartsWith("Edit", StringComparison.OrdinalIgnoreCase) || cls.StartsWith("RichEdit", StringComparison.OrdinalIgnoreCase))
            {
                controls.Add(new DialogControl((style & EsReadOnly) != 0 ? DialogPart.Text : DialogPart.Input, text, enabled));
            }
            else if (string.Equals(cls, "ComboBox", StringComparison.OrdinalIgnoreCase) || string.Equals(cls, "ComboBoxEx32", StringComparison.OrdinalIgnoreCase))
            {
                controls.Add(new DialogControl((style & 3) == 3 ? DialogPart.Other : DialogPart.Input, text, enabled));
            }
            else
            {
                controls.Add(new DialogControl(DialogPart.Other, text, enabled));
            }
        }
        return controls;
    }

    private bool OwnProcess(IntPtr hwnd)
    {
        if (hwnd == IntPtr.Zero || !IsWindow(hwnd))
        {
            return false;
        }
        _ = GetWindowThreadProcessId(hwnd, out uint pid);
        return pid == (uint)_pid;
    }

    private static string Title(IntPtr hwnd)
    {
        char[] buffer = new char[512];
        int n = InternalGetWindowText(hwnd, buffer, buffer.Length);
        return n <= 0 ? string.Empty : new string(buffer, 0, Math.Min(n, buffer.Length));
    }

    private static string ClassName(IntPtr hwnd)
    {
        char[] buffer = new char[256];
        int n = GetClassNameW(hwnd, buffer, buffer.Length);
        return n <= 0 ? string.Empty : new string(buffer, 0, Math.Min(n, buffer.Length));
    }

    /// <summary>A control's text by WM_GETTEXT, abandoned after 500 ms or at once when the window is hung.</summary>
    private static string Text(IntPtr hwnd)
    {
        char[] buffer = new char[2048];
        IntPtr ok = SendMessageTimeoutW(hwnd, WmGetText, new IntPtr(buffer.Length), buffer, SmtoAbortIfHung | SmtoBlock, 500, out IntPtr copied);
        if (ok == IntPtr.Zero)
        {
            return string.Empty;
        }
        int n = (int)Math.Clamp(copied.ToInt64(), 0, buffer.Length);
        return new string(buffer, 0, n);
    }

    [UnmanagedCallersOnly]
    private static int CollectWindow(IntPtr hwnd, IntPtr state)
    {
        if (GCHandle.FromIntPtr(state).Target is List<IntPtr> list && list.Count < 4096)
        {
            list.Add(hwnd);
        }
        return 1;
    }

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static unsafe partial bool EnumWindows(delegate* unmanaged<IntPtr, IntPtr, int> callback, IntPtr state);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static unsafe partial bool EnumChildWindows(IntPtr parent, delegate* unmanaged<IntPtr, IntPtr, int> callback, IntPtr state);

    [LibraryImport("user32.dll")]
    private static partial uint GetWindowThreadProcessId(IntPtr hwnd, out uint processId);

    [LibraryImport("user32.dll")]
    private static partial IntPtr GetWindow(IntPtr hwnd, uint cmd);

    [LibraryImport("user32.dll")]
    private static partial IntPtr GetLastActivePopup(IntPtr hwnd);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool IsWindow(IntPtr hwnd);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool IsWindowVisible(IntPtr hwnd);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool IsWindowEnabled(IntPtr hwnd);

    [LibraryImport("user32.dll")]
    private static partial IntPtr GetWindowLongPtrW(IntPtr hwnd, int index);

    [LibraryImport("user32.dll")]
    private static partial int GetDlgCtrlID(IntPtr hwnd);

    [LibraryImport("user32.dll", StringMarshalling = StringMarshalling.Utf16)]
    private static partial int InternalGetWindowText(IntPtr hwnd, [Out] char[] text, int maxCount);

    [LibraryImport("user32.dll", StringMarshalling = StringMarshalling.Utf16)]
    private static partial int GetClassNameW(IntPtr hwnd, [Out] char[] name, int maxCount);

    [LibraryImport("user32.dll", StringMarshalling = StringMarshalling.Utf16)]
    private static partial IntPtr SendMessageTimeoutW(IntPtr hwnd, uint msg, IntPtr wParam, [Out] char[] lParam, uint flags, uint timeoutMs, out IntPtr result);

    [LibraryImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool PostMessageW(IntPtr hwnd, uint msg, IntPtr wParam, IntPtr lParam);
}
