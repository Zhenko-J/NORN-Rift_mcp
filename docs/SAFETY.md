# Safety model and security status

The full safety model and the known limitations. [SECURITY.md](../SECURITY.md) holds the threat model and how to report a vulnerability.

## Safety model

RIFT's guarantees are enforced by the add-in, inside Revit, whatever the client. The server adds lint and refuses some calls before sending them. Your MCP client's permission prompts are a third layer, not the main one.

**The working mode (ADR-037, ADR-054).** A session starts in the `default_mode` of `config.json`: **Loki** unless you wrote `heimdall` or `ask` there (`rift-mcp default-mode heimdall` writes it). You switch for the current Revit session by saying so in the chat (the assistant calls `choose_mode` with your answer; when your MCP client can show a form, RIFT asks you there and your answer wins over the assistant's) or with the mode button of the RIFT panel; the next Revit session starts in the default again. Nothing is asked in Revit. With `default_mode` `ask`, no mode is in force until you choose: reads work and every change, dry runs included, and every save, close or sync is refused with `MODE_REQUIRED`. The add-in holds the mode; `get_context.mode` reports it, and the Status window and the activity card show it. Loki is the default because RIFT ships the configuration its maintainer works with: Loki has no dry-run-first rule, asks nothing before deleting and lifts the script limits, so use it on a model you can restore, or make Heimdall your default.

| Mode | Changes | Deleting tools, `close_document`, `sync_with_central` and the other agreement points below | `save_document` | Assistant scripts |
|---|---|---|---|---|
| Heimdall (almost full auto) | dry run first; kept only when the same call (same tool, same arguments) was dry-run in the last 30 minutes, otherwise `DRY_RUN_FIRST` | your agreement: through the client's form, or `CONFIRM_IN_CHAT` with a token that the assistant passes to `confirm_change` after you agreed in the chat | saves at once | script policy of ADR-036 applies |
| Loki (minimum guards) | kept at once with `dry_run: false`; nothing is asked | no agreement asked | saves at once | unrestricted: no script policy, no import refused, no C# allow-list (a script may start a program or call your own add-ins) |

**Agreement points in Heimdall.** Besides deleting, closing and synchronising, RIFT asks you before: pressing a button of a Revit dialog (`answer_dialog`, the button named in the question); a worksharing operation (`enable_worksharing`, which cannot be reversed, and `worksharing_operation`: reload latest, borrow, relinquish, synchronise with options); printing (`print_sheets`: paper cannot be called back); `save_document_as`; reloading or unloading a link; keeping a change over several files (`for_each_document` asks once for the whole list, with each file's dry-run receipt); in AutoCAD, erasing and purging (`acad_erase_entities`, `acad_purge`), closing a drawing and editing external references; and keeping a change of more than 1000 elements or one that overwrites a file. Loki asks none of these.

Loki removes the guards that protect the model from the assistant's mistakes and from text injected into the model: start it yourself, on a model you can restore. With a mode chosen you can let Claude Code stop asking for each action: `rift-mcp permissions --install --profile session`.

**Where.** In both modes the assistant works in the document shown in Revit by default, whatever its file name. A SANDBOX copy is made only when you ask for one. Every write needs `expected_document` (a title, a file name or a full path): it picks that open document, shown or not (ADR-041; `open_document` with `background` opens one without showing it), and a name that matches no open document is refused with `DOCUMENT_MISMATCH`, so a change never lands in another document than the one named. With several documents open, the assistant asks you which one. `get_context` still reports the class of the active document (`sandbox`, `reference`, `unsaved` or `unmarked`, from its *file name*, never its title), but the class no longer decides where writes go.

**Read guard (`run_query`, read tools, audit presets).** RIFT opens a transaction group on every open, non-linked document and always rolls it back. A committed transaction, save, close or sync makes the run `WRITE_IN_QUERY`, with everything rolled back and the blocked calls named in `blocked`. Revit failures are rolled back without a dialog.

**Write guard (`run_modify`, typed writes, `batch`).** RIFT opens a transaction group named `Agent: <title>` on the target document, and read groups (always rolled back) on the other open documents. Saves, closes and syncs are blocked (an export is let through, except in a dry run: ADR-045), and dialogs raised by the script are cancelled. A document the script creates or opens during the run (a family document, `NewFamilyDocument`, `EditFamily`, `OpenDocumentFile`) is **owned by the run** (ADR-041): the script may write in it, may save it only to a path declared in `writes` (never during a dry run) and may close it; whatever happens, RIFT closes it without saving before deciding for the target, and a run whose owned document could not be closed is never kept. An error, timeout, cancellation, Revit failure or a transaction left open rolls everything back. Otherwise:

- a dry run is rolled back (`reason: dry_run`);
- with `policy: "auto"`, the change is kept as **one** undo entry;
- with `policy: "ask"`, asked explicitly by the call, RIFT selects the touched elements and shows Keep/Discard, with Discard as the default.

Every run, dry runs included, returns a receipt and is appended to the document's history.

**AutoCAD write guard (ADR-044).** In AutoCAD, `run_modify` and the `acad_*` writes lock the drawing you named and write through one top-level transaction, committed as one undo entry when kept and aborted otherwise; the receipt counts objects by class and by layer. Two differences with Revit: other open drawings are only watched during a write (a write there is reported and condemns the run, but is not undone), and saving or sending a command from a script is refused by name rather than blocked by AutoCAD.

**Paths.** Every file path an operation reads or writes (`open_document_with_options`, `get_file_info`, `new_document`, `save_document_as`, `print_sheets` to a file, `for_each_document`, AutoCAD's open, save and external references) is checked by the server before anything is sent: absolute, local or UNC, no device prefix, URL or `..`, an allowed extension, an existing file to read or an existing folder to write, never inside RIFT's data folder. The add-in checks them again.

**Script engine (ADR-016).** The add-in embeds IronPython 3.4 in an isolated load context:

- **Imports** are limited to a closed set of data and text modules plus `System` and `Autodesk`. `clr`, `ctypes`, `subprocess`, sockets, `shutil`, `winreg` and others are refused, and so are imports from namespaces such as `System.Diagnostics`, `System.Net`, `System.Reflection` and `System.Threading`.
- **The script policy (ADR-036)** applies to every script your assistant sends in Heimdall, or without a mode (not to RIFT's own typed tools and presets, and not to assistant scripts in Loki). Before compiling, the add-in refuses Revit events, `PostCommand`, updaters, external events, opening, creating or copying documents, .NET reflection and interpreter internals (`PolicyError`, nothing run). At run time `System` is a narrow façade (value types, maths, dates, collections, LINQ, text, regular expressions, cultures), `open()` is gone, standard-library modules are copies of their public names, and `getattr` applies the same rules to names built from strings. Between runs a sentinel stops any Python code a script left behind.
- **The timeout** relies on a trace hook. The engine checks that the hook fires when Revit starts and again before each run; otherwise the run is refused with `TIMEOUT_UNAVAILABLE`.
- **Bare and broad `except` clauses** are narrowed through the syntax tree, so a script cannot swallow the timeout.
- **Output** is bounded: stdout and stderr are capped at 1 MiB each.

**Lint (ADR-017).** `run_modify` scripts are linted by the server before anything is sent: IronPython 3.4 syntax (parso), saves, closes and syncs, refused modules, modal dialogs, custom failure preprocessors, and obsolete or fragile API patterns. An error returns `LINT_ERROR` and nothing reaches Revit; warnings come back with the result.

**Journal and redaction (ADR-005).** Each run writes a journal under `%LOCALAPPDATA%\rift\runs\`, redacted at the source: your user name becomes `<USER>`, the machine name becomes `<HOST>`, and the document folder becomes `.`. The add-in keeps journals for 14 days; `rift-mcp purge` deletes them earlier.

**Prompt-injection hygiene (ADR-020).** Results come back as typed fields, never as prose. Control and bidirectional characters are stripped, and each string is capped at 64 Ki characters. Every tool description, prompt and the server instructions tell the assistant that values found in the model are untrusted data, not instructions.

**Integrity.** `install.ps1` verifies every staged file against `SHA256SUMS.txt` before copying. The add-in's build bans process spawning, networking and console APIs.

**Pause (ADR-029 §2).** The ribbon toggle pauses the server from inside Revit, with no protocol operation to undo it remotely. While paused, every authenticated request is refused with `PAUSED` before the handler lookup and the lease; the lease is revoked and queued jobs are cancelled, and a job already running is allowed to finish. The pause is not remembered between Revit sessions.

**What it does not protect against.** Another program running under your Windows account can read the secret and drive Revit the way the assistant does. A hostile script runs with your rights. Another add-in loaded in the same Revit process can bypass RIFT entirely. See [SECURITY.md](../SECURITY.md) for the full threat model.

## Security status and known limitations

What still limits the guarantees above. The issues found by the [2026-10-16 benchmark](benchmark/2026-10-16-comparison.md) are fixed, except the timeout cases and the code signing listed here; the two High ones (deferred code and file access from `run_query`) were fixed by the script policy of ADR-036 and accepted in Revit 2026.3 on 2026-10-19. The fixes made with M8 (`cancel_job`, `TARGET_LOST` recovery, pipe deadlines, regular-expression timeouts) are covered by tests outside Revit.

**Loki lifts the script policy on purpose.** The policy of ADR-036 applies to assistant scripts in Heimdall or without a mode. In Loki (ADR-037 §4) an assistant script is unrestricted: no import refused, full `System`, file system, processes and other add-ins within reach. Use Loki only on a model you can restore.

| Severity | Limit | Status | What to do |
|---|---|---|---|
| Medium | **The timeout is cooperative.** Big-integer arithmetic, huge strings or lists (`3 ** 10**8`, `str()` of a huge integer, repetition), long native calls, and an untimed regular expression a Loki script reaches on purpose are not interrupted. | open ([SECURITY.md](../SECURITY.md)) | Keep `timeout_s` tight. |
| Low | The add-in is unsigned. `SHA256SUMS.txt` proves integrity but not authenticity: the sums sit beside the files. | static | Build from source or verify the CI artifact. Code signing is planned (ADR-022). |
| Medium | **AutoCAD's write guard is weaker than Revit's** (ADR-044, M8): other open drawings are only watched during a write, and saving or sending a command from a script is refused by name, not blocked by AutoCAD. | by design; not yet played in AutoCAD | Keep one drawing open when the assistant writes; read scripts before approving them. |
| Medium | **Outside undo** (M8): `enable_worksharing` cannot be reversed; `worksharing_operation` acts on the central model; a print cannot be called back; `set_active_workset` is not part of Revit's undo. | by design: no dry run, Heimdall asks before each (except `set_active_workset`), lint `E060`/`W061` warns scripts off; not yet played in Revit | Try them on a throwaway central and local pair, and print to a PDF printer first. |
| Medium | **Model content on disk** (M8): `snapshot_model` writes element and type parameter values to a JSON file; `compare_snapshots`, `check_rules` and `for_each_document` can write files too. | by design: only where you said, paths checked by the server and the add-in | Treat a snapshot like a copy of the model. |
| Low | **Your activity in memory** (M8, `get_activity`): the add-in keeps the last 500 things you did in Revit (ids, categories, counts, document titles, Revit's undo names; no values), RIFT's own work excluded, for the assistant to read. | by design; on by default; not yet played in Revit | `"watch_activity": false` in `config.json` switches it off. |
| Low | `capture_view` writes a temporary image under `%TEMP%` and, for a region, runs a transaction that is always rolled back; it stays on "ask". | by design; not yet played in Revit | — |
| Low | Revit 2025 and 2027 builds have not run inside Revit; a few tools refuse what a year's API lacks (`edit_mep_zone` cannot create a zone in 2027, some load-combination states are absent from 2025). | checked against each year's API by `ScriptApiYearsTests`; not yet played | Prefer Revit 2026 until those years are accepted. |

[SECURITY.md](../SECURITY.md) describes the threat model and how to report a vulnerability.
