# Product: M1 — read-only end to end

## Problem

Today, when a BIM manager asks their assistant "show me all the view templates of this project" or "give me the inventory of the shared parameters", the assistant goes through a relay that was built as a stopgap: it accepts any request coming from any program on the machine, it has no way to prove that it really is the assistant speaking, and it does not distinguish a question ("list") from an action ("rename"). For a simple inventory, the BIM manager therefore takes the same risk as for a modification.

Moreover, the template inventories — the basis of the consolidation audits — are produced by six scripts to be run one by one, by hand, in a precise order, copy-pasting their content into the assistant for each project. If a script is run twice or forgotten, the comparison tables shift and nobody notices before the meeting.

What the BIM manager wants: ask a question about the project open in Revit and get the answer, with no risk to the model, without wondering who else might be talking to their Revit, and get their audit inventories in one request instead of six manipulations — with exactly the same tables as before, so that comparisons between projects remain valid.

## Who the end user is

- **The BIM manager** (the project's maintainer, then anyone who installs RIFT): they have Revit open on a model or a template and an assistant beside it; they want to read, inventory, compare. They do not want to read code.
- **The assistant** (Claude Code, Claude Desktop, Cursor…): it receives the question in everyday language and must be able to answer it by querying Revit, without being asked to guess how Revit is wired.

## Success criteria

1. **Same results as before, to the decimal point.** On the same project, the six inventories produced by RIFT and by the six current scripts, passed through the existing comparison tool, give **zero differences**. Measure: the comparison comes out empty. Clarification (approval of 2026-10-09): the comparison covers the tables per domain, that is the keys and values of the inventories; the generation time, which changes on every run, is not part of it.
2. **Only one program can talk to Revit, and it is the right one.** A program that tries to reach Revit without being the installed assistant is refused before having executed anything; a second assistant that arrives while a first one is working is answered "busy with X" rather than served silently. Measure: both scenarios are replayed and the refusal is explicit.
3. **A question cannot damage the model.** Any request passed through M1 leaves the model exactly as before: nothing to undo in Revit, file intact, and a write attempt disguised as a question is rolled back and reported. Measure: Revit's "Undo" stack is empty after each request; the file's size and date have not moved.
4. **Installed with one command.** A machine that has Revit 2026 and Claude Code goes from "nothing" to "the assistant answers about the open model" with one installation command on the Revit side and one on the assistant side, without editing any file by hand.
5. **A full audit takes no longer than before.** The six inventories on a typical template take at most the time of the current chain (measured on the same machine, same project).

## The announcement before the feature

> With RIFT M1, your assistant can finally look at your Revit model without being able to touch it. You ask it what is open, which view templates, schedules, line styles, filled regions or parameters exist, and it answers with the same tables as your current audits — identical, so comparable with everything you have already produced. Every request is signed: only the assistant you installed can talk to your Revit, and only one at a time. Every response is produced in a mode where nothing can be saved, modified or exported: if a request tries anyway, it is rolled back and you see it. Installation takes one command on each side. Kept modifications (with preview and Keep/Discard in Revit) arrive in the next milestone.

## What M1 does not do (on purpose)

- No modification of the model, not even as a preview: that is M2.
- No installation for assistants other than Claude Code; no Revit version other than 2026.
- No "library" of ready-to-use actions nor one-click audit report (`00_AUDIT`): only the six raw inventories, identical to the current scripts; the merge and the comparison tables are still done with the existing tools outside Revit.
- No sending to Notion or to a spreadsheet: M1 produces the data, not the workbooks.

## Screens

A single new element in Revit: an **activity card** (added on 2026-10-09). The rest has been in place since M0: the "RIFT" panel ("NORN" tab since ADR-028) with the **Status** button (which will now also say *who* is connected and since when) and **Probe Python**. On the assistant side: one installation command line and the answers as text/tables.

**Activity card.** When the assistant talks to Revit, the BIM manager has their eyes on Revit, not on the assistant's window. Today, if a request fails (no document open, Revit busy with a dialog box, request refused), they only see it in the assistant, sometimes too late. The activity card is a small non-modal window, in a corner of Revit, that appears on the event and disappears by itself:

- **What it shows**: "Assistant connected" when a client arrives; then, on each completed request, the tool name, the result in one word (succeeded / failed / refused) and, on failure, the reason as it is returned to the assistant (same code, same sentence). The same card is updated by successive requests instead of stacking several.
- **What it never does**: take keyboard focus, block Revit, show over a modal dialog box (it waits), show the content of a script or of model data (the log is already redacted at the source, ADR-005; the card only shows the tool name and the error code).
- **Configurable**: it can be turned off from the **Status** button and through the local configuration; it is on by default.
- **Measure**: on each refusal scenario of criterion 2 and on each rollback of criterion 3, the card shows the same code as the one received by the assistant; on a successful request, it disappears without user action.

Observed reference: rvt-mcp (bimwright) has shown a card of this kind in Revit since its v0.6; its behaviour on a "no document open" error is what motivated this addition.
