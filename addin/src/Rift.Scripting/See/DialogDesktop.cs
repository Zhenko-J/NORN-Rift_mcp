// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;

namespace Rift.Scripting.See;

/// <summary>What a control of a dialog is, as far as answering it goes.</summary>
public enum DialogPart
{
    /// <summary>Static text: the message.</summary>
    Text,

    /// <summary>A push button or a command link: something that can be pressed.</summary>
    Button,

    /// <summary>Anything that takes input (edit box, list, combo box, check box, radio button, tree, grid…).</summary>
    Input,

    /// <summary>Anything else (images, progress bars…).</summary>
    Other,
}

/// <summary>One control of a dialog; <paramref name="Token"/> is the platform's own handle on it (opaque here).</summary>
public sealed record DialogControl(DialogPart Part, string Text, bool Enabled, object? Token = null);

/// <summary>
/// A top-level window of the add-in's own process (never another process): its handle, its owner (0 when none), its title,
/// its window class, and the facts that tell a modal dialog apart (visible, enabled, <c>WS_EX_NOACTIVATE</c>).
/// </summary>
public sealed record TopWindow(long Handle, long Owner, string Title, string ClassName, bool Visible, bool Enabled, bool NoActivate);

/// <summary>What a dialog shows, and how it was read: <c>uia</c> (UI Automation), <c>win32</c> (child windows) or <c>none</c>.</summary>
public sealed record DialogContent(IReadOnlyList<DialogControl> Controls, string Reader);

/// <summary>
/// The windows of Revit's own process, as the dialog tools see them (ADR-043, domain see). Implemented in the Revit add-in
/// with Win32 and UI Automation, and by a fake in the tests. It reads, and it presses a button: it never types text, never
/// sets a value, never touches a window of another process.
/// </summary>
public interface IDialogDesktop
{
    /// <summary>The top-level windows of this process only.</summary>
    IReadOnlyList<TopWindow> Windows();

    /// <summary>The window the user last activated among those owned by <paramref name="root"/> (Win32 <c>GetLastActivePopup</c>).</summary>
    long LastActivePopup(long root);

    /// <summary>The controls of <paramref name="dialog"/>, bounded (a few hundred at most).</summary>
    DialogContent Read(TopWindow dialog);

    /// <summary>Presses <paramref name="button"/> of <paramref name="dialog"/> (a button read by <see cref="Read"/>).</summary>
    void Press(TopWindow dialog, DialogControl button);

    /// <summary>Whether the window still exists and is visible.</summary>
    bool Exists(long handle);
}

/// <summary>A dialog Revit announced through <c>DialogBoxShowing</c>: its id, its kind and its message when Revit gives them.</summary>
public sealed record RecordedDialog(string Id, string Kind, string? Message, DateTimeOffset At);

/// <summary>
/// The last dialogs Revit announced through <c>UIApplication.DialogBoxShowing</c> (ADR-043, domain see), so that the
/// pipe thread can name the id of the dialog that blocks Revit. Thread-safe; keeps the last <see cref="Capacity"/>.
/// Recording only: the recorder never answers a dialog.
/// </summary>
public sealed class DialogRecorder
{
    public const int Capacity = 20;

    private readonly object _gate = new();
    private readonly LinkedList<RecordedDialog> _items = new();

    /// <summary>The recorder of the add-in (one per process).</summary>
    public static DialogRecorder Shared { get; } = new();

    /// <summary>Whether something subscribed it to Revit's event (the add-in does it on the API thread).</summary>
    public bool Armed { get; private set; }

    public void MarkArmed() => Armed = true;

    public void Record(string id, string kind, string? message, DateTimeOffset at)
    {
        lock (_gate)
        {
            _items.AddFirst(new RecordedDialog(id ?? string.Empty, kind ?? string.Empty, message, at));
            while (_items.Count > Capacity)
            {
                _items.RemoveLast();
            }
        }
    }

    /// <summary>The dialogs recorded after <paramref name="since"/>, newest first.</summary>
    public IReadOnlyList<RecordedDialog> Since(DateTimeOffset since)
    {
        lock (_gate)
        {
            return _items.Where(d => d.At >= since).ToArray();
        }
    }
}
