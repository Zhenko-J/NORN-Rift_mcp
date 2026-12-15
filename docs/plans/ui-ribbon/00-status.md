# Status: UI workstream — ribbon and visual identity (M5)

Separate workstream opened on 2026-10-12 in application of ADR-026 §5. It has its own gates and never blocks M1-M2: **design only** as long as M2 is not delivered. Only the activity card (ADR-023) is delivered with M1.

- Gate 1 — Product: APPROVED 2026-10-13 (`01-product.md`) — names (RIFT in the NORN tab), Z_D01 everywhere, card without numeral, red dot for failures: open questions all decided
- Gate 2 — Architecture: APPROVED 2026-10-13 (`02-architecture.md`) — the 8 points kept as proposed (option (a) for point 5); gate 1 adjusted accordingly (`THIS SESSION`, `copy log path`); → ADR-029
- Gate 3 — Design: APPROVED 2026-10-13 (`03-design.md`) — `Rift.Ui` project kept, empty dot for `PAUSED` confirmed; → amendment of ADR-029 (§9-10)
- Gate 4 — Slice plan: APPROVED 2026-10-13 (`04-slices.md`) — 6 slices, tracer bullet = end-to-end pause; none opens before the delivery of M2 (next step of the workstream: slice 1, after M2)

## Slices
- [x] Slice 1 — tracer bullet: a click pauses the assistant, the card says so (`Rift.Ui`, `PauseGate`, ribbon in `Rift.Revit`, `PAUSED` on the client side)
- [x] Slice 2 — the complete panel, with its icons (Lucide, `developer`, remembered card)
- [x] Slice 3 — the Z_D01 kit and the Status window
- [x] Slice 4 — History: what the assistant did during the session
- [x] Slice 5 — Tools, full acceptance and closure (excluding receipts)
- [x] Slice 6 — change receipts in History (after M2)

## Target (starting point of gate 1)

`RIFT` panel in the `NORN` tab shared by the maintainer's suite of plugins (ADR-028), experience modelled on the rvt-mcp ribbon (ON/OFF, state, history, card, inbox of baked commands), restyled according to the maintainer's "Z#D01" design charter.

| Panel | Button | Action | When |
|---|---|---|---|
| Server | ON / OFF | `Host.Pause()` / `Resume()`: revokes the lease, the listener answers `PAUSED`; `PushButton` whose text and icon are swapped at run time (the API has no toggle button) | M5 (no protocol op: the pause is commanded from Revit, gate 2) |
| Server | Status | TaskDialog with links "Activity card on/off" and "copy log path" (no process launched, gate 2 point 5) | M1 T6 |
| Activity | History | WPF window built in code (`Ui/HistoryWindow.cs`): job table + log | M5 |
| Activity | Card | switch persisted in `config.json` (`activity_card`) | Status link in M1 T6, button in M5 |
| Bake | Inbox | proposed baked commands, awaiting human acceptance (ADR-020) | M5, after M4 |
| Help | Tools | catalogue window reading the embedded `tools.json` (same source as the pamphlet); no browser launch from `Rift.Revit` | M5 |

## Constraints already known
- Every `IExternalCommand` lives in the bootstrap assembly `Rift.Addin` (`App.cs`) and relays by reflection through a single entry point `Host.Invoke(string command, object? arg)`; the ribbon itself is built in `Rift.Revit` (gate 2 point 1).
- Windows built in code, without XAML (ADR-021/023), created on the API thread via `EnqueueUi`.
- Lucide icons (ISC licence → `THIRD_PARTY.md`): paths copied into the code and rendered at run time in 16/32 px at the monitor's scale (gate 2 point 4); fallback: PNGs generated at build time.
- Colours, radii and font in a single `Ui/Theme.cs` that replaces the literals of `ActivityCard.cs`.
- Interface texts in English (language of the repository).

## What can go early (M1 T6, without a gate)

- 2026-10-13, at the maintainer's request (buttons without icons, duplicate tab): **done ahead of time** — ribbon built in `Rift.Revit` (`Ui/Ribbon.cs`, ADR-029 §1; `Host.Start(app, bootstrapPath)`), Lucide icons rendered at start-up at the monitor's scale (`Ui/Icons.cs`, `gauge` for Status, `flask-conical` for Probe Python), "Probe Python" hidden unless `developer: true` in `config.json`. `Icons.cs` lives in `Rift.Revit` until `Rift.Ui` is created (slice 1 of the workstream), compiled as a link in `Rift.Tests` to be tested. Duplicate: the old `zenrvt` add-in is removed by `install.ps1 -RemoveLegacy`, Revit closed.

Status with card switch, `Ui/Theme.cs` applied to the card, PNG icons for the existing buttons, "Probe Python" hidden behind `config.json` `developer: true`.

## Slice 1 — tracer bullet (code, 2026-10-16)

- **Done, outside Revit.** Core: `Rift.Core/Control/PauseGate.cs` (`Pause`/`Resume`/`Toggle`, lease revocation, cancellation of jobs not started in `PAUSED` refused, `Changed`), `Job.Finished`, `JobTable.CancelNotStarted`, pause gate of the `RequestRouter` before the handler lookup and before the lease (second check just before a job is created). New project **`Rift.Ui`** (without Revit API): `Theme.cs` (13 colours of gate 1, sizes, radii, Consolas, frozen brushes), `CardContent` (connected, result, paused, resumed; a `PAUSED` refusal = empty dot), `ActivityCard` moved and brought to the Z_D01 minimum (card `#EAE9E6`, 20 px corners, 22 px dot, micro-label `RIFT · TOOL`, aside, code and message only on failure; no more border strip). Ribbon: large `server on` / `paused` button (Lucide icon `power` in accent while the server runs, `pause` in ink when paused), `status` and `probe python` in lower case; **tooltips and long descriptions** on each button (texts from the interface review of 2026-10-16, Z_D01 voice); `AvailabilityClassName`: `server` and `status` usable without an open document. Bootstrap: `App.Invoke` (single entry point by reflection), `RelayCommand`, `ServerToggleCommand`, `AlwaysAvailable`. Host: `PauseGate` created with the lease and the job table, `Host.Invoke("server.toggle")`, `server:` line in Status. Python client: `PAUSED` forgets the lease, without retry. PipeHost: `RIFT_PIPEHOST_PAUSED=1`. `PROTOCOL.md` (semantics of `PAUSED`), ADR-021 amended, `THIRD_PARTY.md` (Lucide, ISC).
- **Tests.** 1 to 4 (`PauseGateTests`), 10 (palette), 15 in part (card: `WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`, never activated nor brought to the foreground, a single accent dot for an ongoing call, card disabled = invisible; asides in lower case without a full stop), 20 in part (`Rift.Ui` without Revit API, no `Topmost = true`), 21 and 22 (pytest). 352 xUnit, 137 pytest.
- **Deviations.** `Icons.cs` stays in `Rift.Revit` (moved in slice 2); the card does not yet have the shadow nor the letter spacing (slice 3); the button label spans two lines (`server` / `on`) to stay within the width of a large button; the ribbon is refreshed both directly in the command and through `Changed` (uncertainty 4: we keep both).
- **Still to do: acceptance 23 in Revit** (SANDBOX copy) — click `server on` → `paused`, ten `get_context` → ten `PAUSED`, no `execute op=` line during the pause, second click → the next call goes through; card served from `Rift.Ui` (uncertainty 1); tooltips read on hover.
- **2026-10-16 — acceptance 23 in Revit 2026.3** (add-in `0.1.0+fa54c72`, SANDBOX copy, a single client). Start-up: `alc=rift`, `NORN/RIFT` ribbon built, **card created from `Rift.Ui` without error** (uncertainty 1 lifted: a second WPF assembly of the `rift` context loads in Revit). Maintainer's click on `server on` → log `server paused by you`; ten `get_context` sent immediately → **ten `PAUSED`** (3 to 7 ms each, 44 ms in total); **no `execute op=` line** between the pause and the resume; second click → `server resumed`, the next call takes the lease back and goes through (`ok`, 23 ms). Product criterion 1 met. Still to be recorded by the maintainer: look of the button (swapped label and icon), tooltips and long descriptions on hover, "paused by you" card with an empty dot then "resumed".

## Slices 2 to 6 — code (2026-10-16)

- **Done, outside Revit.** Ribbon: `history` (Lucide `history`) and `tools` (Lucide `list`) buttons, tooltips and long descriptions, usable without a document; commands `StatusCommand`, `HistoryCommand`, `ToolsCommand` relayed by `App.Invoke` (`status.open`, `history.open`, `tools.open`), reflections that became useless removed from `App`. Core: `Rift.Core/Activity/ActivityLog.cs` (`RequestRecord`, `ChangeSummary` read from `result.changes.by_category`, ring of 500, in-place update by key, a finished line never goes back to running), `RequestRouter.Recorded` (one record per request, none for `op: job`, second record under the same key at `Job.Finished`). `Rift.Ui`: kit `Kit/Z.cs` (card, numeral, micro-label letter-spaced at 0.2 em, aside, value, dot and grid of 7, recessed tile, 44 px ghost button), `Views.cs` (`StatusSnapshot`, `IUiHost`, `HistoryView`, `ToolCatalog` read from the embedded `tools.json`), `Windows/` (`RiftWindow`: modeless, owned by Revit, Esc closes, refreshed only when the fingerprint changes; `UiWindows`: one instance per window; `StatusWindow`, `HistoryWindow`, `ToolsWindow`). Host: implements `IUiHost`, activity log fed by the router and by authentication refusals (under the same 2 s limit as the card), windows closed on shutdown; Status falls back to text if the window does not open.
- **Tests.** `ActivityTests`: unique key updated in place, ring, receipts per category, router (one line per request, never the polling, long job accepted then finished under the same key), History formats, embedded catalogue = pamphlet file, the three windows build their body without Revit. 386 xUnit.
- **Deviations.** No `card` button in the ribbon: the switch stays in Status; `Icons.cs` stays in `Rift.Revit`; card shadow and `ReduceMotion` not done; no automatic Z_D01 capture (ZAudit).
- **Still to do: acceptances 24 to 28 in Revit** (SANDBOX copy) — open Status, History and Tools; a kept `run_modify` → the History line shows the same counts as the response; a long `run_query` that finishes without being polled; burst of 20 calls; captures.

## Code closure (2026-10-16)

- **Done.** Ribbon `card` button (Lucide `message-square`, label `card on`/`card off`, remembered in `config.json`), single shadow under the activity card (`Theme.CardShadow`), `inbox` button and window for baked commands (ADR-034, the whole script is shown, only the user accepts), session window (ADR-033); the chosen option of the session window and of the Tools filter is filled with the accent (feedback from the acceptance of 2026-10-16). The six slices are coded; `Icons.cs` stays in `Rift.Revit` (accepted deviation: nothing uses it outside the ribbon).
- **Acceptance of 2026-10-16 (session).** Pending session → `SESSION_PENDING` (17 ms, nothing executed); answer "sandbox · supervised" then "full auto" via `change session`, read by `get_context`; dry run without dialog in supervised mode; kept writes refused by `AGENT_CONFLICT` (pyRevit MCP and BIMWright loaded) — `coexist_with_other_agents` enabled by the maintainer for the next acceptance.
- **Still to do: acceptances 24 to 28 in Revit** with the up-to-date add-in (Status, History, Tools, inbox, card, Keep/Cancel in supervised mode, full auto).

## M4 and M5 acceptance in Revit 2026.3 (2026-10-16 evening)

Add-in `962109b`, SANDBOX copy, pyRevit MCP and BIMWright loaded, `coexist_with_other_agents: true`, a single MCP session.

| Point | Result |
|---|---|
| Pending session → write refused | `SESSION_PENDING`, nothing executed |
| "sandbox · supervised" | dry run without dialog; kept write → Keep/Cancel in Revit, **Keep** → `committed`, `policy_reason: supervised_session` |
| `change session` → "full auto" | write kept without dialog, `policy_applied: auto` |
| C# `run_query` | 64 views read, `print` in stdout, 67 ms |
| C# outside the allow-list (`System.IO.File`) | refused at compilation, nothing executed |
| C# infinite loop with `catch {}`, 3 s timeout | `TIMEOUT` at 3 s, Revit responds immediately after |
| C# `run_modify` (rename a sheet, `Transaction` in the script) | kept, receipt "Sheets: 1 modified" |
| Baked command | refused before acceptance; accepted in the inbox; executed under a verified fingerprint (the test script itself had a name error) |
| Exports | PDF, DWG (+ .pcp), PNG, IFC written; second PDF without `overwrite` → `FILE_EXISTS`; NWC → `EXPORTER_UNAVAILABLE`; RIFT folder → refused; schedule CSV written |
| `save_document` | confirmation in Revit, **no** → `USER_DECLINED`, nothing saved |
| `close_document` on the active document / `sync_with_central` outside worksharing | refused with the reason |
| Cleanup in full auto | test sheets deleted |

Fixed after the acceptance: the C# refusal was displayed as "SyntaxError at line 1" and a `run_query` error as "NameError at line 1"; the script's message (or the refused symbols) is now the one the assistant receives.

**Visual check by the maintainer (2026-10-16):** status, history, tools and inbox windows, card button, chosen options in orange in the session window — everything displays correctly. UI workstream (M5) accepted.
