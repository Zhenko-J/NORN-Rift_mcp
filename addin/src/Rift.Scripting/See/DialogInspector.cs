// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;

using Rift.Core.Json;
using Rift.Core.Protocol;

namespace Rift.Scripting.See;

/// <summary>
/// ADR-043, domain see: reads the modal dialog that blocks Revit and answers it by pressing one of its buttons. Pure: every
/// window fact comes from an <see cref="IDialogDesktop"/>. Runs on the pipe thread (a modal dialog blocks the API thread),
/// so it never uses the Revit API.
/// <para>
/// Which dialogs are answered: a <c>message</c> (text and buttons) by any enabled button; a <c>form</c> (it asks for input)
/// and a <c>file_dialog</c> (open, save as, browse) only by a button that dismisses it (Cancel, Close, No and their usual
/// translations), never by OK, Open or Save, since nothing is ever typed; a <c>save_prompt</c> by any button, but only when
/// <c>confirm_button</c> repeats the very button the user chose (in Loki too); an <c>unreadable</c> dialog not at all.
/// </para>
/// </summary>
public sealed class DialogInspector
{
    public const string NoDialog = "NO_DIALOG";
    public const string DialogChanged = "DIALOG_CHANGED";
    public const string DialogRefused = "DIALOG_REFUSED";

    public const string KindMessage = "message";
    public const string KindForm = "form";
    public const string KindFileDialog = "file_dialog";
    public const string KindSavePrompt = "save_prompt";
    public const string KindUnreadable = "unreadable";

    /// <summary>How far back a <c>DialogBoxShowing</c> record may name the dialog shown.</summary>
    public static readonly TimeSpan RecordWindow = TimeSpan.FromMinutes(30);

    private const int MaxMessageChars = 4000;

    /// <summary>Buttons that dismiss a dialog without accepting anything, in the languages Revit ships in (normalised).</summary>
    private static readonly HashSet<string> s_dismiss = new(StringComparer.OrdinalIgnoreCase)
    {
        "cancel", "close", "no", "abort",
        "annuler", "fermer", "non",
        "abbrechen", "schließen", "schliessen", "nein",
        "cancelar", "cerrar", "no",
        "annulla", "chiudi",
        "zrušit", "zavřít", "ne",
        "anuluj", "zamknij", "nie",
        "cancelar", "fechar", "não",
        "отмена", "закрыть", "нет",
        "取消", "关闭", "否", "キャンセル", "閉じる", "いいえ", "취소", "닫기", "아니요",
    };

    /// <summary>Buttons that pick a file or a folder.</summary>
    private static readonly HashSet<string> s_fileButtons = new(StringComparer.OrdinalIgnoreCase)
    {
        "open", "save", "select folder", "ouvrir", "enregistrer", "sélectionner un dossier", "öffnen", "speichern",
        "ordner auswählen", "abrir", "guardar", "seleccionar carpeta", "apri", "salva", "seleziona cartella",
    };

    /// <summary>Text a file picker shows beside its file name box.</summary>
    private static readonly string[] s_fileLabels = { "file name", "nom du fichier", "dateiname", "nombre de archivo", "nome file", "folder:", "dossier :" };

    /// <summary>Buttons and words of a prompt to save a document.</summary>
    private static readonly HashSet<string> s_saveButtons = new(StringComparer.OrdinalIgnoreCase)
    {
        "save", "don't save", "do not save", "enregistrer", "ne pas enregistrer", "speichern", "nicht speichern", "guardar",
        "no guardar", "salva", "non salvare",
    };

    private static readonly string[] s_saveWords = { "save", "enregistr", "speicher", "guardar", "salva" };

    private readonly IDialogDesktop _desktop;
    private readonly DialogRecorder _recorder;
    private readonly Func<DateTimeOffset> _now;
    private readonly Action<int> _sleep;

    public DialogInspector(IDialogDesktop desktop, DialogRecorder recorder, Func<DateTimeOffset>? now = null, Action<int>? sleep = null)
    {
        _desktop = desktop ?? throw new ArgumentNullException(nameof(desktop));
        _recorder = recorder ?? throw new ArgumentNullException(nameof(recorder));
        _now = now ?? (() => DateTimeOffset.UtcNow);
        _sleep = sleep ?? System.Threading.Thread.Sleep;
    }

    /// <summary>
    /// The modal dialog among <paramref name="windows"/>: a visible, enabled window (not a no-activate overlay such as the
    /// activity card) whose owner is disabled; the one the user last activated when there are several, else the deepest
    /// in the owner chain. Also returns the root owner (Revit's main window). Null when no window qualifies.
    /// </summary>
    public static (TopWindow Dialog, TopWindow Main)? FindModal(IReadOnlyList<TopWindow> windows, Func<long, long> lastActivePopup)
    {
        ArgumentNullException.ThrowIfNull(windows);
        ArgumentNullException.ThrowIfNull(lastActivePopup);
        var byHandle = new Dictionary<long, TopWindow>();
        foreach (TopWindow w in windows)
        {
            byHandle[w.Handle] = w;
        }
        var candidates = windows
            .Where(w => w.Visible && w.Enabled && !w.NoActivate && w.Owner != 0
                && byHandle.TryGetValue(w.Owner, out TopWindow? owner) && !owner.Enabled)
            .ToList();
        if (candidates.Count == 0)
        {
            // A modal window shown without an owner: Revit's main window (visible, unowned) is disabled and exactly one other
            // visible, enabled, unowned window of the process is there.
            var disabledMains = windows.Where(w => w.Visible && !w.Enabled && w.Owner == 0).ToList();
            var unowned = windows.Where(w => w.Visible && w.Enabled && !w.NoActivate && w.Owner == 0).ToList();
            return disabledMains.Count == 1 && unowned.Count == 1 ? (unowned[0], disabledMains[0]) : null;
        }
        TopWindow Root(TopWindow w)
        {
            TopWindow current = w;
            for (int i = 0; i < 32 && current.Owner != 0 && byHandle.TryGetValue(current.Owner, out TopWindow? up); i++)
            {
                current = up;
            }
            return current;
        }
        int Depth(TopWindow w)
        {
            int depth = 0;
            TopWindow current = w;
            for (; depth < 32 && current.Owner != 0 && byHandle.TryGetValue(current.Owner, out TopWindow? up); depth++)
            {
                current = up;
            }
            return depth;
        }
        TopWindow root = Root(candidates[0]);
        long active = lastActivePopup(root.Handle);
        TopWindow dialog = candidates.FirstOrDefault(c => c.Handle == active)
            ?? candidates.OrderByDescending(Depth).ThenBy(c => c.Handle).First();
        return (dialog, Root(dialog));
    }

    /// <summary>Removes mnemonic ampersands, collapses white space and trims (button texts are compared this way).</summary>
    public static string Normalize(string? text)
    {
        if (string.IsNullOrEmpty(text))
        {
            return string.Empty;
        }
        var sb = new StringBuilder(text.Length);
        for (int i = 0; i < text.Length; i++)
        {
            char c = text[i];
            if (c == '&')
            {
                if (i + 1 < text.Length && text[i + 1] == '&')
                {
                    sb.Append('&');
                    i++;
                }
                continue;
            }
            sb.Append(char.IsWhiteSpace(c) ? ' ' : c);
        }
        string collapsed = string.Join(' ', sb.ToString().Split(' ', StringSplitOptions.RemoveEmptyEntries));
        return collapsed.Replace('’', '\'');
    }

    /// <summary>What kind of dialog this is, which decides which buttons may be pressed (see the class remarks).</summary>
    public static string Classify(TopWindow dialog, DialogContent content)
    {
        ArgumentNullException.ThrowIfNull(dialog);
        ArgumentNullException.ThrowIfNull(content);
        var buttons = content.Controls.Where(c => c.Part == DialogPart.Button).Select(c => Normalize(c.Text)).ToList();
        if (buttons.Count == 0)
        {
            return KindUnreadable;
        }
        bool hasInput = content.Controls.Any(c => c.Part == DialogPart.Input);
        string texts = string.Join(" ", content.Controls.Where(c => c.Part is DialogPart.Text or DialogPart.Input).Select(c => Normalize(c.Text)))
            .ToLowerInvariant();
        if (hasInput && (buttons.Any(s_fileButtons.Contains) || s_fileLabels.Any(texts.Contains)))
        {
            return KindFileDialog;
        }
        string title = Normalize(dialog.Title).ToLowerInvariant();
        bool mentionsSaving = s_saveWords.Any(w => texts.Contains(w, StringComparison.Ordinal) || title.Contains(w, StringComparison.Ordinal));
        if (!hasInput && (buttons.Any(s_saveButtons.Contains) || mentionsSaving))
        {
            return KindSavePrompt;
        }
        return hasInput ? KindForm : KindMessage;
    }

    /// <summary>Why <paramref name="button"/> cannot be pressed in a dialog of <paramref name="kind"/>, or null when it can.</summary>
    public static string? WhyNot(string kind, DialogControl button)
    {
        ArgumentNullException.ThrowIfNull(button);
        if (!button.Enabled)
        {
            return "the button is disabled";
        }
        return kind switch
        {
            KindMessage or KindSavePrompt => null,
            KindForm => s_dismiss.Contains(Normalize(button.Text)) ? null
                : "this dialog asks for input and RIFT never types: only its Cancel, Close or No button is pressed",
            KindFileDialog => s_dismiss.Contains(Normalize(button.Text)) ? null
                : "a file or folder picker: RIFT never chooses a path, only its Cancel button is pressed",
            _ => "RIFT could not read this dialog's buttons",
        };
    }

    /// <summary>A short key of the dialog as read (window, title, buttons): an answer names it, so that a dialog that changed in between is never answered.</summary>
    public static string Key(TopWindow dialog, DialogContent content)
    {
        ArgumentNullException.ThrowIfNull(dialog);
        ArgumentNullException.ThrowIfNull(content);
        string text = dialog.Handle.ToString(CultureInfo.InvariantCulture) + "\n" + Normalize(dialog.Title) + "\n"
            + string.Join("\n", content.Controls.Where(c => c.Part == DialogPart.Button).Select(c => Normalize(c.Text)));
        byte[] hash = SHA256.HashData(Encoding.UTF8.GetBytes(text));
        return Convert.ToHexString(hash, 0, 6).ToLowerInvariant();
    }

    /// <summary>
    /// Whether Revit's main window caption names the expected document: its title, or the file name of its path, with or
    /// without extension (the caption reads like <c>Autodesk Revit 2026 - [Project - Floor Plan: Level 1]</c>).
    /// </summary>
    public static bool CaptionNames(string? caption, string? title, string? path)
    {
        if (string.IsNullOrWhiteSpace(caption))
        {
            return false;
        }
        var names = new List<string>();
        foreach (string? n in new[] { title, path is null ? null : Path.GetFileName(path) })
        {
            if (!string.IsNullOrWhiteSpace(n))
            {
                names.Add(n.Trim());
                string bare = Path.GetFileNameWithoutExtension(n.Trim());
                if (bare.Length > 0)
                {
                    names.Add(bare);
                }
            }
        }
        return names.Count > 0 && names.Any(n => caption.Contains(n, StringComparison.OrdinalIgnoreCase));
    }

    /// <summary><c>dialog.read</c>: the dialog blocking Revit, or <c>open: false</c>.</summary>
    public JsonObject Read()
    {
        (TopWindow Dialog, TopWindow Main)? found = FindModal(_desktop.Windows(), _desktop.LastActivePopup);
        if (found is null)
        {
            return new JsonObject
            {
                ["open"] = false,
                ["reason"] = "no modal dialog: no window of Revit is waiting for an answer",
                ["recent_dialogs"] = Recent(),
            };
        }
        (TopWindow dialog, TopWindow main) = found.Value;
        DialogContent content = _desktop.Read(dialog);
        string kind = Classify(dialog, content);
        string message = Message(content);
        var buttons = new JsonArray();
        foreach (DialogControl b in content.Controls.Where(c => c.Part == DialogPart.Button))
        {
            string? why = WhyNot(kind, b);
            var item = new JsonObject
            {
                ["text"] = Sanitizer.Sanitize(Normalize(b.Text), 120),
                ["enabled"] = b.Enabled,
                ["answerable"] = why is null,
            };
            if (why is not null)
            {
                item["why_not"] = why;
            }
            buttons.Add(item);
        }
        var result = new JsonObject
        {
            ["open"] = true,
            ["title"] = Sanitizer.Sanitize(Normalize(dialog.Title), 200),
            ["kind"] = kind,
            ["message"] = message,
            ["buttons"] = buttons,
            ["inputs"] = content.Controls.Count(c => c.Part == DialogPart.Input),
            ["dialog_key"] = Key(dialog, content),
            ["window_class"] = Sanitizer.Sanitize(dialog.ClassName, 120),
            ["revit_window"] = Sanitizer.Sanitize(Normalize(main.Title), 200),
            ["reader"] = content.Reader,
        };
        RecordedDialog? record = Match(message);
        if (record is not null)
        {
            result["dialog_id"] = Sanitizer.Sanitize(record.Id, 200);
            result["id_source"] = "DialogBoxShowing";
            result["dialog_event_kind"] = record.Kind;
        }
        else if (!_recorder.Armed)
        {
            result["dialog_id_note"] = "Revit's dialog events are not recorded in this Revit session (see the add-in log), so the dialog id is unknown";
        }
        if (kind == KindSavePrompt)
        {
            result["note"] = "a prompt to save: ask the user which button, then answer with confirm_button set to their choice";
        }
        result["recent_dialogs"] = Recent();
        return result;
    }

    /// <summary>
    /// <c>dialog.answer</c>: presses <paramref name="button"/> of the dialog read with <paramref name="dialogKey"/>. Refused
    /// (nothing pressed) when no dialog is open, when the dialog changed, when the caption does not name the expected
    /// document, when the button is not offered, is disabled, or is not answerable for the dialog's kind.
    /// </summary>
    public JsonObject Answer(string? button, string? dialogKey, string? confirmButton, string? expectedTitle, string? expectedPath)
    {
        if (string.IsNullOrWhiteSpace(button) || string.IsNullOrWhiteSpace(dialogKey))
        {
            throw new OperationException(ErrorCodes.BadRequest, "answer_dialog needs button and dialog_key (from get_dialog)", refused: true);
        }
        if (string.IsNullOrWhiteSpace(expectedTitle) && string.IsNullOrWhiteSpace(expectedPath))
        {
            throw new OperationException(ErrorCodes.ExpectedDocumentRequired, "answer_dialog acts on Revit: pass expected_document", refused: true);
        }
        (TopWindow Dialog, TopWindow Main)? found = FindModal(_desktop.Windows(), _desktop.LastActivePopup);
        if (found is null)
        {
            throw new OperationException(NoDialog, "no modal dialog is open in Revit: nothing was pressed", refused: true);
        }
        (TopWindow dialog, TopWindow main) = found.Value;
        if (!CaptionNames(main.Title, expectedTitle, expectedPath))
        {
            throw new OperationException(ErrorCodes.DocumentMismatch,
                "Revit's window does not show the expected document (" + Sanitizer.Sanitize(Normalize(main.Title), 200) + "): nothing was pressed",
                refused: true);
        }
        DialogContent content = _desktop.Read(dialog);
        string key = Key(dialog, content);
        if (!string.Equals(key, dialogKey.Trim(), StringComparison.OrdinalIgnoreCase))
        {
            throw new OperationException(DialogChanged, "the dialog is not the one read: call get_dialog again, nothing was pressed",
                new JsonObject { ["title"] = Sanitizer.Sanitize(Normalize(dialog.Title), 200), ["dialog_key"] = key }, refused: true);
        }
        string wanted = Normalize(button);
        var offered = content.Controls.Where(c => c.Part == DialogPart.Button).ToList();
        var matches = offered.Where(c => string.Equals(Normalize(c.Text), wanted, StringComparison.OrdinalIgnoreCase)).ToList();
        if (matches.Count == 0)
        {
            throw new OperationException(ErrorCodes.BadRequest, "no button '" + Sanitizer.Sanitize(wanted, 120) + "' in this dialog (offered: "
                + string.Join(", ", offered.Select(b => Sanitizer.Sanitize(Normalize(b.Text), 60))) + ")", refused: true);
        }
        if (matches.Count > 1)
        {
            throw new OperationException(DialogRefused, "two buttons read '" + Sanitizer.Sanitize(wanted, 120) + "': RIFT does not guess which", refused: true);
        }
        string kind = Classify(dialog, content);
        DialogControl target = matches[0];
        string? why = WhyNot(kind, target);
        if (why is not null)
        {
            throw new OperationException(DialogRefused, why + ": nothing was pressed", new JsonObject { ["kind"] = kind }, refused: true);
        }
        if (kind == KindSavePrompt && !string.Equals(Normalize(confirmButton), wanted, StringComparison.OrdinalIgnoreCase))
        {
            throw new OperationException(DialogRefused,
                "a prompt to save: ask the user which button, then pass confirm_button with exactly that button; nothing was pressed",
                new JsonObject { ["kind"] = kind }, refused: true);
        }
        _desktop.Press(dialog, target);
        bool closed = false;
        for (int waited = 0; waited <= 2000; waited += 100)
        {
            if (!_desktop.Exists(dialog.Handle))
            {
                closed = true;
                break;
            }
            _sleep(100);
        }
        return new JsonObject
        {
            ["answered"] = true,
            ["button"] = Sanitizer.Sanitize(Normalize(target.Text), 120),
            ["title"] = Sanitizer.Sanitize(Normalize(dialog.Title), 200),
            ["kind"] = kind,
            ["closed"] = closed,
            ["note"] = closed ? "the dialog closed" : "the button was pressed but the dialog is still open (another step, or Revit is busy): call get_dialog",
        };
    }

    private static string Message(DialogContent content)
    {
        string text = string.Join("\n", content.Controls.Where(c => c.Part == DialogPart.Text)
            .Select(c => Normalize(c.Text)).Where(t => t.Length > 0).Distinct(StringComparer.Ordinal));
        return Sanitizer.Sanitize(text, MaxMessageChars);
    }

    private RecordedDialog? Match(string message)
    {
        string flat = Normalize(message).ToLowerInvariant();
        if (flat.Length == 0)
        {
            return null;
        }
        foreach (RecordedDialog r in _recorder.Since(_now() - RecordWindow))
        {
            string recorded = Normalize(r.Message).ToLowerInvariant();
            if (recorded.Length > 0 && (flat.Contains(recorded, StringComparison.Ordinal) || recorded.Contains(flat, StringComparison.Ordinal)))
            {
                return r;
            }
        }
        return null;
    }

    private JsonArray Recent()
    {
        var list = new JsonArray();
        foreach (RecordedDialog r in _recorder.Since(_now() - RecordWindow).Take(3))
        {
            list.Add(new JsonObject
            {
                ["dialog_id"] = Sanitizer.Sanitize(r.Id, 200),
                ["kind"] = r.Kind,
                ["message"] = r.Message is null ? null : Sanitizer.Sanitize(r.Message, 500),
                ["at_utc"] = r.At.ToString("O", CultureInfo.InvariantCulture),
            });
        }
        return list;
    }
}
