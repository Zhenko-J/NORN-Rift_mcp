# Product: M2 — guarded writes

Drafted on 2026-10-13 (autopilot, to be validated by the maintainer).

## Problem

With M1, the assistant can look at the model without being able to touch it. As soon as something has to be *done* — rename twenty view templates, create a filter, fix a parameter on a hundred sheets — the BIM manager goes back to the old tools: a relay that executes anything on any open document, with no preview, no trace of what changed, and whose errors leave the model in an intermediate state that nobody knows how to undo cleanly.

What the BIM manager wants: ask the assistant for a change, see **beforehand** what it would touch, decide whether to keep it or not, and then find in Revit **a single** "Undo" entry for everything the assistant did — and never on their real project by accident.

## Who the end user is

- **The BIM manager**: works on a SANDBOX copy of their template or project, asks for changes in plain language, stays in control of what is kept.
- **The assistant**: writes the script, runs it first as a "dry run", reads the change receipt, and only asks for validation once sure of the effect.

## Success criteria

1. **One change = one undo entry.** On a SANDBOX copy, a validated `run_modify` request leaves exactly **one** entry in Revit's Undo stack, named `Agent: <title of the request>`; undoing it puts the model back as before. Measure: the Undo stack is read before and after.
2. **Dry run by default.** The same request without the word "keep" (dry run, the default value) leaves **no** undo entry, but returns the same change receipt (added, modified, deleted, by category) as if it had been kept. Measure: Undo stack empty, identical receipt.
3. **Never outside SANDBOX by accident.** The same request on a document whose file name carries no SANDBOX marker is refused `SANDBOX_REQUIRED` before anything is executed; on an unsaved or reference document, it goes to "Keep / Discard" in Revit, never automatic. Measure: the three cases replayed.
4. **What breaks is rolled back entirely.** A script error, a timeout, a Revit failure (blocking warning) or a cancellation from the assistant leave nothing: the Undo stack is empty, the receipt says `rolled_back` and why. Measure: the four cases replayed.
5. **We know what the assistant did.** After a session, `get_change_records` lists each change (title, outcome, number of elements per category, reason given by the assistant) for the open document; nothing of this list is written into the model. Measure: the list matches the requests of the session.

## The announcement before the feature

> With RIFT M2, your assistant can change your model — but only a SANDBOX copy, only as a dry run until you have said "keep", and always as a single undo entry. Every change comes back with its receipt: what was added, modified, deleted, by category. On a document without a marker, the assistant is refused before doing anything; on an unsaved document, Revit asks you Keep or Discard, with the touched elements highlighted. An error, a timeout, a blocking warning: everything is rolled back, and you see it on the activity card.

## What M2 does not do (on purpose)

- No typed tools (`apply_view_template`, `set_element_parameters`…): M3. M2 provides the guarded free code that will make them safe.
- No C# (M4), no frozen commands, no saving or synchronising from the assistant (M4, `never_auto`).
- No temporary view isolation for the preview: selection is enough (ADR-009 leaves it optional).
- No "History" window in Revit (UI work, M5): the history is read from the assistant.

## Screens

- **Keep / Discard dialog** (`ask` policy only): a Revit `TaskDialog`, identifier `rift.ask`, title of the request, receipt in figures (added / modified / deleted), two command links "Keep" and "Discard", **Discard by default**; the touched elements are selected in Revit while the dialog is open.
- **Activity card** (already there): shows `run_modify · committed`, `· rolled_back (dry_run)`, `· refused SANDBOX_REQUIRED`… with the same code as the assistant.
