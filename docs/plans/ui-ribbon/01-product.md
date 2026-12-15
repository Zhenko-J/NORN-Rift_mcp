# Product: UI workstream — ribbon, windows and activity card (M5)

Gate 1 of the workstream opened by ADR-026 §5. Approved on 2026-10-13; two labels adjusted at the approval of gate 2 (`THIS SESSION`, `copy log path`). Design only: no code of this workstream is written before the delivery of M2, except the "early" items listed at the end.

**Names (maintainer's decision, 2026-10-13).** The MCP server is called **RIFT** (code, packages, pipe and data folder renamed the same day, ADR-028; only the repository folder remains to be renamed). Its buttons live in the **NORN** ribbon tab, shared by the maintainer's whole suite of Revit plugins: RIFT places its panel there, next to those of the other plugins, and creates the tab if it does not exist yet. **The whole suite, NORN as well as RIFT, follows Z_D01**; no other palette.

## Problem

The BIM manager has their eyes on Revit, not on the assistant's window. Today, in Revit, the add-in boils down to two buttons without icons ("Status", which opens a plain-text Windows dialog box, and "Probe Python", a development tool left visible) and a dark activity card with hard-coded colours. They cannot:

- **cut the assistant off with one click** when they take back control of their model (today: close the assistant or Revit);
- **see what the assistant has done** without leaving Revit: which requests, when, with what result, and what they changed (from M2 on);
- **know what the assistant can do** and with what level of risk;
- **accept or reject** a repeated script that the assistant proposes to bake into a command (M4).

rvt-mcp already offers part of this experience (ON/OFF button, history, card). The BIM manager wants the same thing, but under **their own visual identity**, the one they use for all their deliverables: the **Z_D01** design system. A tool interface that looks like their reports and inventory pages is an interface they recognise and trust; a "default" interface looks like one more add-in.

## Who the end user is

- **The BIM manager in Revit** (the maintainer, then anyone who installs the add-in). They work in Revit while the assistant works alongside. They want neither to be interrupted, nor to read code, nor to lose keyboard focus.
- **The reviewer** (the same BIM manager, later): they want to find out what happened during a session, for example before a synchronisation.

## Success criteria

1. **Cut the assistant off in one click.** A ribbon button pauses the server; within the following second, every call receives `PAUSED` and nothing runs. The button shows its state (active / paused) without opening a window. Measure: call launched just after the click → `PAUSED`, replayed 10 times.
2. **See the activity without leaving Revit.** A "History" window lists the session's requests (tool, result, error code, duration) and, from M2 on, the change receipts (elements added, modified, deleted per category). Measure: each call of the acceptance scenarios appears in it with the same code as the one received by the assistant.
3. **Everything is Z_D01.** Each screen of the workstream (activity card, Status, History, catalogue, inbox) passes the Z_D01 five-point self-check: exactly one orange `#D93611` element per view (or none if nothing is "in progress"); all corners rounded, no stacked shadows; labels in letter-spaced capitals and sentences in lower case; no pure white, no gradient, no emoji; a giant numeral on each window (exception: the activity card, see Screens). Measure: check grid filled in screen by screen, with a capture, by the maintainer.
4. **Never in the way.** No window of the workstream takes keyboard focus without a click from the user; none opens on top of a Revit modal dialog box; only the windows the user opens themselves may be modal. Measure: keyboard typing in Revit during a burst of 20 calls, no character lost.
5. **The product name is in a single place.** The displayed name (tab, titles, card) comes from a single constant; renaming the product touches no interface string. Measure: change the constant, rebuild, no other visible occurrence.

## The announcement before the feature

> Your assistant now has its dashboard in Revit. One tab, four panels: a button to pause the assistant with one click when you take back control; a status window that tells who is connected and since when; a history of the session — each request, its result and, as soon as it can write, what it changed; and the catalogue of what it can do, with the risk level of each tool. The small card that appears in a corner at each request never steals your keyboard. Everything is drawn in the same language as your reports: warm paper, a single font, a single orange dot for what is happening now.

## What this workstream does not do (on purpose)

- It changes nothing in what the assistant is allowed to do: risk levels, document policy and receipts are decided on the server side (ADR-012, ADR-026 §2). The interface shows them, it does not set them.
- No dark theme: Z_D01 has none (known gap of the system). No translation: the interface is in English, the language of the repository.
- No customisation of Revit's native ribbon beyond icons and labels: the API allows neither colour nor font on buttons.
- No logo: Z_D01 has none; the name is written out in full.
- No renaming of the code in this workstream: it is handled separately (criterion 5 makes it have no effect on the interface).

## Screens

### Common visual language (Z_D01 applied to WPF)

Values taken as is from the Z_D01 system, grouped in a single theme file of the add-in (`Ui/Theme.cs`):

| Role | Value |
|---|---|
| Window background (the "floor") | `#CFCDC7` |
| Card, main panel | `#EAE9E6`, 28 px corners (window) or 20 px (floating card, panel) |
| Recessed area (tables, tiles) | `#E0DFDB`, 20 px corners, no shadow |
| Ink: text, subtext, discreet | `#191918`, `#3C3C39`, `#64635E` |
| Rules | 1 px `#C6C5BF`; 2 px `#1F1F1E` reserved for dots and ghost buttons |
| Single "now" accent | `#D93611`; white text on it only |
| Real states | success `#3E7A5E`, warning `#B98A22`, failure `#B2452E` — never decorative |
| Font | Consolas everywhere; numeral 900, letter spacing −5 %; labels 11 px capitals letter-spaced 0.2 em |
| Shadow | a single one, warm and wide: `rgba(25,25,24,.16)`, blur 34 px, offset 14 px |
| Motion | appearance 220 ms with a 4 px rise; no lateral slide; nothing if "reduce animations" |

Three text voices, no more: the **numeral** (bare figures), the **micro-label** (`CALLS TODAY`, two words maximum) and the **lower-case aside** without a final full stop (`paused by you · 2 min ago`). Buttons are lower-case verbs that name what they do (`pause`, `copy log path`, `reject script`). Failures give the cause (`refused — another assistant holds the lease`).

### Ribbon (NORN tab, RIFT panel)

In the shared tab, RIFT occupies a single `RIFT` panel (the sub-groups below become separators or a drop-down button if space runs short):

| Group | Button | Behaviour |
|---|---|---|
| Server | **on / off** | one click pauses or restarts; label and icon swapped (`server on` / `paused`); the "on" icon is the only orange element of the ribbon |
| Server | **status** | opens the Status window |
| Activity | **history** | opens the History window |
| Activity | **card** | shows or hides the activity card; the state is remembered from one session to the next |
| Bake | **inbox** | opens the inbox (M4); greyed out while it is empty |
| Help | **tools** | opens the tool catalogue |

Icons: Lucide set, 1.75 px stroke, ink `#191918`, never filled, rendered as 16 and 32 px images. "Probe Python" leaves the ribbon (development tool, reserved for a `developer` configuration).

### Activity card (the "tooltip")

Small floating window in the bottom-right corner of Revit, which appears on the event and disappears on its own after 6 s. It follows the rules of ADR-023 (never focus, never on top of a modal box, never script content nor model data) and takes on the Z_D01 look:

- **Shape**: card `#EAE9E6`, 20 px corners, one warm shadow, 20 px inner margin, width 260 to 420 px. No more colour strip at the bottom.
- **Line 1**: a 22 px dot, then the micro-label `RIFT · GET_CONTEXT` (product name and tool name in letter-spaced capitals, `#64635E`).
- **Line 2**: the lower-case aside, `#191918`, 15 px: `get_context succeeded`, `run_query still running`, `assistant connected — claude code 2.x`.
- **Line 3 (on failure only)**: the code as is (`LEASE_HELD`) as a micro-label, then the sentence received by the assistant, in `#3C3C39`.
- **Dot**: solid ink = succeeded or connected; **orange = in progress** (the only accent of the view); solid `#B2452E` = failed or refused; empty (2 px outline) = paused.
- **Deliberate exception**: no giant numeral. The card is a transient surface lasting a few seconds; a 96 px figure would hide Revit. Approved by the maintainer on 2026-10-13.

### Status

Window opened by the user (so it may take focus), replacing the current Windows dialog box, which cannot be styled.

- Numeral: number of calls served during the session; micro-label `CALLS SERVED`; aside: `claude code connected since 09:24`.
- Recessed tiles: client and since when; server state; pipe; log.
- Controls: `activity card` switch; `pause`, `copy log path` buttons (the path of the log folder is copied and displayed: the add-in never launches a process, gate 2 point 5).

### History

- Numeral: requests of the Revit session; micro-label `THIS SESSION` (gate 2 point 3: the session, not the day).
- Grid of dots, 7 per row, last row left incomplete: one dot per request (solid = succeeded, red = failure or refusal, orange = in progress).
- Table: time, tool, result, code, duration; from M2 on, the change receipt (added, modified, deleted per category) and the reason recorded by `record_change`.
- Nothing of the scripts' content nor of the model's values (ADR-005, ADR-023).

### Catalogue

Same content as the pamphlet `docs/pamphlet/index.html`, read from the same embedded `tools.json`: numeral = number of tools, solid dot = delivered, empty = planned, filter by risk level. No browser is launched from Revit.

### Inbox of baked commands (M4)

Numeral = pending proposals. For each: proposed name, number of identical executions observed, targeted ribbon location; `accept script` and `reject script` buttons. Nothing is ever accepted automatically (ADR-020).

## What can go early (M1 slice 6, without gates 2 and 3)

- `Ui/Theme.cs` and the activity card restyled Z_D01 (same behaviour, new look).
- Single constant for the product name (criterion 5).
- Lucide icons for the existing buttons, "Probe Python" hidden.
- Card switch in Status (already planned in slice 6).

## Open questions (to decide before gate 2) — all decided on 2026-10-13

1. ~~New product name~~ — decided on 2026-10-13: RIFT, in the NORN tab; Z_D01 for the whole suite. The renaming of the repository, packages and pipe is handled separately (after slice 3 of M1): done on 2026-10-13 (ADR-028), the displayed name comes from `Brand.cs` (criterion 5).
2. ~~Card without numeral~~ — approved on 2026-10-13: no numeral on the card.
3. ~~Red for failures~~ — approved on 2026-10-13: solid dot `#B2452E` for a failure or a refusal, in the card and in History.
