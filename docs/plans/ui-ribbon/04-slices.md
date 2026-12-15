# Slices: UI workstream — ribbon, windows and activity card (M5)

Gate 4, written on 2026-10-13 after the approval of gate 3. Each slice is vertical (click in Revit or call from the assistant → add-in → screen), executable, and ends with a commit with its tests. The numbers refer to the test plan of gate 3 (1-22 automatic, 23-28 acceptances in Revit). Every acceptance is done on a `SANDBOX` copy; the Revit session is the maintainer's.

**When.** No slice opens before the delivery of M2 (ADR-026 §5). If M1 slice 6 has already delivered the "early" items (theme, restyled card, icons for the existing buttons, "Probe Python" hidden), slices 1 and 2 only take on what is missing and note it in `00-status.md`.

## Slice 1 — tracer bullet: a click pauses the assistant, the card says so

**What becomes true.** Product criterion 1, end to end: in Revit, a click on the button of the `RIFT` panel pauses the server; every call from the assistant receives `PAUSED` without executing anything, the client forgets its lease; the card, served from the new `Rift.Ui` project, shows the empty dot `paused by you`; second click → the next call goes through.

**Content.** `Rift.Ui` project (csproj, added to `rift.sln`, `deps.json`, `Stage` target) with a minimal `Theme.cs` and `ActivityCard` moved + `CardContent` (states connected, result, paused, resumed); `PauseGate`, `JobTable.CancelNotStarted`, `Job.Finished`, pause gate in `RequestRouter`; bootstrap: `App.Invoke`, `RelayCommand`, `ServerToggleCommand` (+ `StatusCommand`, `ProbePythonCommand` relayed); `Ribbon.Build` in `Rift.Revit` with the on/off button (swapped labels `server on` / `paused`); `Host.Start(app, bootstrapPath)`, `Host.Invoke`; Python client: `PAUSED`; PipeHost: `RIFT_PIPEHOST_PAUSED`; `docs/PROTOCOL.md` (`PAUSED`), ADR-021 referred to ADR-029 §9.

**Stubbed.** Buttons without icons; Status stays the current text dialog box (with a line "server: paused since …"); no activity log nor windows; the card keeps its Z_D01 minimum (background, dot, font) without the full kit.

**Evidence.** Tests 1, 2, 3, 4, 10, 15 (non-activated window part and empty dot), 20 (`Rift.Ui` without Revit API part and bootstrap), 21, 22. In Revit: acceptance 23; start-up line `alc=rift` and card created from `Rift.Ui` (lifts uncertainty 1); button change just after the click (uncertainty 4). If uncertainty 1 falls: gate 3 fallback (merge into `Rift.Revit`) **before** slice 2.

## Slice 2 — the complete panel, with its icons

**What becomes true.** The `RIFT` panel of the `NORN` tab has its final shape: on/off (large), status, history, card (stack of three), tools (large), "Probe Python" only with `developer: true`; Lucide icons sharp at 100 % and 150 %; the "on" icon is the only orange element of the ribbon; `card` toggles the card and `config.json` remembers it from one session to the next; history and tools open, for now, a text box "coming in this work stream" (no hidden action).

**Content.** `Icons.cs` (Lucide paths + rendering), complete `Ribbon` (`SetPaused`, `SetCard`, stack, separators, monitor scale), `CardCommand`, `HistoryCommand`, `ToolsCommand`, `RiftConfig.Developer` + `WithActivityCard`, persistent `Host.SetActivityCard`, `THIRD_PARTY.md` (Lucide, ISC).

**Stubbed.** History and Tools (text box); Status still as text.

**Evidence.** Tests 9, 16, 19, 20 (complete). In Revit: acceptance 28 (shared tab); "icons" part of acceptance 25 at 100 % and 150 % (uncertainty 3; PNG-at-build fallback applied in this slice if needed); room in the tab (uncertainty 8).

## Slice 3 — the Z_D01 kit and the Status window

**What becomes true.** Status becomes a real Z_D01 window (modeless, owned by Revit, a single instance): numeral `CALLS SERVED`, tiles client and since when / server state / pipe / log, `activity card` switch, `pause` buttons (same effect as the ribbon) and `copy log path`; the card moves to the full kit (letter-spaced micro-label, aside, code on failure). The text dialog box disappears.

**Content.** `Tracked`, `Z` (all primitives), `ZTable`, `ZAudit`, complete `Theme` (shadow, motion, `ReduceMotion`), `RiftWindow`, `UiWindows`, `StatusWindow`, `StatusSnapshot` (replaces `StatusReport`), `IUiHost` implemented by `Host`, clipboard with one retry.

**Stubbed.** History and Tools still as text boxes.

**Evidence.** Tests 11, 12, 13 (Status and card), 15 (complete), 18. In Revit: Z_D01 capture of Status and of the card in its four states (part of acceptance 25); shadow and placement of the card (uncertainty 7); letter spacing on screen (uncertainty 2).

## Slice 4 — History: what the assistant did during the session

**What becomes true.** Criterion 2 (without receipts) and criterion 4: the History window lists each request of the session — time, tool, result, code, duration — with the numeral `THIS SESSION` and the dot grid (7 per row); a long job takes only one line, moved from orange to its final state even if the assistant does not come and fetch the result; authentication refusals appear in it; card and History say the same thing because they read the same results table.

**Content.** `RequestRecord`, `ActivityLog`, `Outcome`, `RequestRouter.Completed(RequestRecord)` (no event for `op: job`, second record at `Job.Finished`), `Host.OnCompleted`/`OnUnauthorized` to the log, `CardContent.From(record)`, `HistoryView`, `HistoryWindow`.

**Evidence.** Tests 5, 6, 7, 13 (History), 14. In Revit: acceptance 24 (scenarios 3, 8, 9, 10, 11, 12 — each code identical to the one received by the assistant), acceptance 26 (burst of 20 calls while typing; modal box open), long `run_query` that finishes without being polled (uncertainty 6).

## Slice 5 — Tools, full acceptance and closure of the workstream (excluding receipts)

**What becomes true.** The catalogue opens from the ribbon: numeral = number of tools, solid dot = delivered, empty = planned, filter by risk level, same content as the pamphlet; the five product criteria are acceptance-tested and recorded with their measures and captures.

**Content.** `ToolCatalog` (linked `tools.json` resource), `ToolsWindow`, README (captures), `SECURITY.md` (pause on the add-in side), `CHANGELOG.md`, `addin/README.md`.

**Evidence.** Tests 13 (Tools), 17. In Revit: full acceptance 25 (five-point grid for card, Status, History, Tools), acceptance 27 (name changed in one constant). The five criteria ticked in `00-status.md`.

## Slice 6 — change receipts in History (after M2)

**What becomes true.** Complete criterion 2: each call that writes into the model shows in History what it changed — added, modified, deleted per category — and the reason recorded by `record_change`.

**Content.** `ChangeSummary.From` aligned on the `changes` format that M2 will have fixed, column and detail in `HistoryView`/`HistoryWindow`.

**Stubbed.** Nothing; only opens once M2 has delivered `changes` and `record_change`. If M2 is delivered before the workstream opens, this slice merges into slice 4.

**Evidence.** Test 8; in Revit: a `run_modify` on the `SANDBOX` copy → the History line shows the same counts as the response received by the assistant.

## Out of scope

- **Inbox of baked commands**: screen designed in gate 1, built with M4 (its storage format does not exist yet); the button only appears then.
- Dark theme, interface translation, logo (Z_D01 has none).
- Pause remembered between two sessions; history kept between two sessions (the durable trace remains `runs\` and the add-in's log).
- Opening Explorer or any other program from the add-in.
- Revit 2027 (`net10.0-windows`) and earlier years: when the first configuration is added, an acceptance of slices 1 and 2 is enough.
- Any pause command from the assistant (no protocol op).
