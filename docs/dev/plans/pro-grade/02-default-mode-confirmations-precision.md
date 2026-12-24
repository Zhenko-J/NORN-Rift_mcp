# Pro grade: default mode, confirmations, precision

Opened 2026-12-17. Phases 6, 7 and 8 were carried out the same day, outside Revit only (ADR-054, ADR-056,
ADR-057); each phase has its status below. Complements
`01-audit-and-plan.md` (phases 0 to 5); the actions below are numbered 6.x to 8.x so both files can be read
together.

Three requests: start in Loki without being asked, and switch to Heimdall when guidance is wanted; ask the user
as rarely as possible; make the assistant's calls more precise.

## 1. Measurements

Source: the assistant transcripts of one workstation modified in the last 14 days (2026-12-03 to 2026-12-17),
read by script; counts only. The period includes an acceptance session, which raises the expected refusals.
Nothing was run in Revit.

| Measure | Value |
|---|---|
| RIFT calls | 2,804 over 207 distinct tools (of 344) |
| Free code share | 1,058 calls (38 %): `run_query` 403, `run_modify` 339, `create_family` 179, `edit_family` 137 |
| Next most called | `capture_view` 193, `save_document` 126, `get_context` 116, `load_family` 116, `create_wall` 53 |
| Calls answering `ok: false` | 343 (12.2 %) |
| By code | `SCRIPT_ERROR` 228, `BAD_REQUEST` 24, `WRITE_IN_QUERY` 19, `TARGET_BUSY` 17, `REVIT_BUSY` 15, `SESSION_PENDING` 6, `TIMEOUT` 5, others 29 |
| `SCRIPT_ERROR` from free code | 149: `run_modify` 54 of 339 (16 %), `create_family` 42 of 179 (23 %), `run_query` 39 of 403 (10 %), `edit_family` 12 of 137 (9 %), `batch` 2 |
| `SCRIPT_ERROR` from typed tools | 79 calls over 36 tools |
| `choose_mode` | 21 calls: Loki 19, Heimdall 2 |
| `DRY_RUN_FIRST` | 0 (the sessions ran in Loki) |
| Calls to tools the client is set to confirm | 55: `close_background_document` 23, `close_document` 12, `delete_elements` 8, `answer_dialog` 4, `remove_filter_from_view` 4, `worksharing_operation` 3, `remove_schedule_field` 1 |
| `run_modify` scripts a client-side guard stops for a confirmation (deletion patterns) | 26 |
| Questions put to the user in 14 days | about 102 (21 mode, 55 tool, 26 script) |

## 2. Findings

| # | Finding | Evidence | Severity |
|---|---|---|---|
| M1 | The mode is asked at every Revit session although the answer is the same nine times out of ten. | 19 Loki of 21; `ModeGate`: "never remembered between Revit sessions" | major |
| M2 | Heimdall's rules are explained to every session in `INSTRUCTIONS`, including the sessions that never use it. | `server.py`, mode paragraph of `INSTRUCTIONS` | minor |
| C1 | Half of the tool confirmations protect nothing the user cares about: `close_background_document` closes only a document RIFT opened itself. | 23 of 55; the tool's own refusal: "RIFT closes only the documents it opened" | major |
| C2 | Confirmations stack: a client rule, a client hook and Heimdall can each ask for the same deletion. | three layers listed in section 4 | minor |
| A1 | A typed tool answers `SCRIPT_ERROR` for four different things: a bad argument, a name not found or ambiguous, a limit of Revit's API, and a real failure. The assistant cannot tell which, so it retries blindly. | 79 calls; samples: "view is ambiguous (3 elements share the name; pass the id)", "argument 'template' is required", "Revit's API cannot write a schedule formula", "Failed to commit the edit scope" | major |
| A2 | Two tools promise what Revit's API cannot do, and fail most of the time for that reason. | `add_schedule_calculated_field` 9 failures of 13 calls (formula), `create_spot_dimension` 3 of 5 (slope) | major |
| A3 | A view named by the assistant is often not found or ambiguous, and the answer gives no candidate. | `capture_view` 15 `BAD_REQUEST` of 193; `set_view_crop_shape` 8 of 13 | major |
| A4 | The same failing script is sent again and again. | one `run_modify` message ("Copying one or more elements failed") 30 times | major |
| A5 | Transaction rules of free code are broken about 30 times: `LoadFamily` inside an open transaction (10), closing a document with one open (9), writing outside one (8), others. | messages of `run_modify`, `create_family`, `edit_family` | major |
| A6 | API names are guessed: missing attribute (23), name not defined (8: `math`, `List`, `FilteredElementCollector`), `ElementId.IntegerValue` (6). | `AttributeError`, `NameError` messages | major |
| A7 | A write is tried in `run_query` and undone. | `WRITE_IN_QUERY` 19 of 403 | minor |
| A8 | Busy answers give no delay to wait. | `TARGET_BUSY` 17, `REVIT_BUSY` 15, `SESSION_PENDING` 6 | minor |
| A9 | Nobody tracks the failure rate: the field report groups failures, it gives no rate per tool. | `field-report` output | major |

Suppositions: the 30 identical failures come from one session (to check in the run journal); part of A5 comes
from workshop scripts written before the current script contract (already noted in the field analysis of
2026-12-11).

## 3. What works and stays

- Refusal messages of typed tools are already precise and tell what to do next: only their code is wrong.
- `WRITE_IN_QUERY`, `DOCUMENT_MISMATCH` and the document policy did their job; no finding asks to loosen them.
- Lint `W001` and `W040` exist, and `run_query` lints since 2026-12-11.
- The ribbon switch and `choose_mode` already allow changing mode during a session: the request needs a default,
  not a new mechanism.
- `rift-mcp install --profile session` already allows every RIFT tool in the client and leaves changes to the mode.

## 4. Plan

### Phase 6: Loki by default, Heimdall on request

**Status (2026-12-17): implemented, ADR-054. Played in Revit 2026.3 on 2026-12-17 (add-in 1.1.0+3edb4f0, commit f14373c): a session starts in Loki, nothing is asked.** What was built differs from the table below on four points, after the maintainer's decision on point 1 of section 5:

| Row | Planned | Built |
|---|---|---|
| 6.1 | key absent: ask as today; source `config` | key absent: `loki`; `ask` is a value of the key; source `default`. The server reads the same key at start (`ModeState.starting`), which also serves AutoCAD, whose add-in holds no mode. `AcadHost.cs` is unchanged |
| 6.2 | `setup.ps1 -DefaultMode` | done, plus the command `rift-mcp default-mode` (`loki`, `heimdall` or `ask`), which `setup.ps1` calls |
| 6.4 | `choose_mode loki` refused after a ribbon Heimdall | no new refusal: the server cannot tell whose words reach `choose_mode` when the client shows no form. The rule is carried by the instructions, by `rules` in the `MODE_CHANGED` details and by the client form where there is one |
| 6.5 | rules in the answers of `choose_mode` and `get_context` | done, and also in the details of `MODE_CHANGED`; `INSTRUCTIONS` went to 4,145 characters |

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 6.1 | New key `default_mode` in `config.json` (`"loki"`, `"heimdall"`, absent: ask as today). The add-in sets it at start-up with source `config`; the server follows through `target.mode` as it does for the ribbon | `RiftConfig.cs`, `Host.cs`, `AcadHost.cs`, `ModeGate` | M1 | no mode question; `get_context` shows `mode: loki, chosen_by: config` | unit tests on `RiftConfig` and `ModeGate`; self-test: a change kept without `choose_mode` | M | medium: see point 1 |
| 6.2 | `setup.ps1 -DefaultMode loki\|heimdall\|ask` writes the key; the ribbon tooltip shows the default | `setup.ps1`, `Ribbon.cs` | M1 | the choice is the user's, made once, visible in Revit | run `setup.ps1 -CheckOnly`; read the tooltip | S | none |
| 6.3 | Heimdall on request, unchanged path: the ribbon switch or "Heimdall" said in the chat (`choose_mode`). It lasts for the Revit session; the default returns at the next start | `ModeGate` (no change), `agents/first-session.md` | M1 | guidance when wanted, never by surprise | acceptance: switch, change refused with `DRY_RUN_FIRST`, restart, Loki again | S | none |
| 6.4 | The assistant never leaves Heimdall by itself: only the ribbon or the user's words do (`MODE_CHANGED` kept) | `mode.py`, test | M1 | a default cannot be used to drop the guards mid-session | test: `choose_mode loki` after a ribbon Heimdall is refused without the user's answer | S | low |
| 6.5 | Move Heimdall's rules out of `INSTRUCTIONS` into the answer of `choose_mode` and of `get_context` when the mode is Heimdall; `INSTRUCTIONS` keeps two lines | `server.py`, `mode.py` (`MODE_TEXT`) | M2 | shorter instructions for every session; the rules arrive when they apply | `INSTRUCTIONS` length test; a Heimdall session receives the rules | M | low |
| 6.6 | New ADR revising ADR-037 ("never remembered"): a default written by the user in `config.json` is a choice of the user | `docs/DECISIONS.md`, `README.md`, `docs/SAFETY.md` | M1 | the docs say what the code does | docs read | S | none |

### Phase 7: fewer questions

**Status (2026-12-17): 7.1 and 7.2 done (ADR-056), 7.3 not done** (no reliable signal from the client). The `loki`
profile asks before 12 tools. The expected drop in questions is not measured yet.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 7.1 | Generated permission list: `close_background_document` moves from "ask" to "allow" in every profile (it cannot close a document the user opened) | registry risk of the tool, `permissions --write` | C1 | minus 23 questions in 14 days | `permissions --check`; the tool still refuses a foreign handle (existing test) | S | low |
| 7.2 | New profile `--profile loki`: asks only for what Revit cannot undo or the user loses (delete, purge, close, synchronise, worksharing); everything else allowed | `settings.py`, `agents/install.md` | C1, C2 | one documented way to the shortest list | `permissions --profile loki --format claude` | M | low |
| 7.3 | One layer per question: when the client already confirms a tool, Heimdall does not ask again for the same call (the client's answer is the user's) | `mode.py` | C2 | a deletion is confirmed once | test with an elicitation-capable client | L | medium: needs a reliable signal from the client; otherwise not done |

Expected: about 102 questions become at most 49 (minus 52 %): 21 mode questions and 32 tool confirmations go;
20 deletions and closings, 3 worksharing operations and 26 scripts that delete stay, by choice.

### Phase 8: precision

**Status (2026-12-17): done (ADR-057). Played in Revit 2026.3 the same day on a throw-away project from the stock metric template (four walls, a room, a sheet, a schedule, a 3D view): `selftest --tools` passes 191 tools, skips 72 (AutoCAD, MEP, structure and worksharing content the model lacks) and reports 14 refusals, each a sentence about that model. Of the 36 tool scripts changed, 25 pass, 9 are skipped and 2 refuse with a sentence (`set_filter_overrides`, `remove_parameter_binding`). Refusals read in Revit: `kind: ambiguous` with its candidates, `kind: api_limit` with its alternative. Eight of the nine skipped scripts were then played one by one on the same project: `select_elements`, `add_schedule_calculated_field` (combined), `transfer_standards` between two documents, `create_assembly_views` on a kept assembly, `edit_worksets` and `set_element_workset` after `enable_worksharing` (`kind: not_found` on an unknown workset), `edit_key_schedule` (two rows added to a key schedule of rooms) and `create_spot_dimension` (a spot elevation on a floor in a plan; Revit refuses one on a wall seen in plan). `edit_circuit` was played last, on a circuit made from a fixture family built for the test (`set` as a dry run, `kind: not_found` on an unknown panel): 34 of the 36 changed scripts answer green, the other two refuse with a sentence. `remove_parameter_binding` on a parameter Revit will not unbind answers without a `kind`, as ADR-057 has it for a failure that is Revit's.** Differences with the table: 8.2 adds a `kind` field, no new
error code (point 4); 8.4 keeps the arguments and states the limit; 8.6 for `run_modify` says the script opens its own
transactions (the run holds only a group); 8.7 is warnings only (point 5), and writing outside a transaction has no rule.
About 1,300 refusals written directly in tool scripts still have no `kind`. The failure rate after the change is not
measured: run `field-report` after two weeks of use.

| # | Action | Element touched | Finding | Expected effect | How to verify | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 8.1 | Failure rate in the field report: per tool and per code, share of first-try successes, the ten worst tools | `field.py`, `rift-mcp field-report` | A9 | one number to drive this phase (today 12.2 %) | report on the current journal | M | none |
| 8.2 | Typed tools stop answering `SCRIPT_ERROR` for refusals: `BAD_ARGUMENT` (with the argument), `NOT_FOUND` and `AMBIGUOUS` (with candidates), `API_LIMIT` (Revit cannot, with the alternative), `SCRIPT_ERROR` kept for real failures | tool script helper raising typed refusals, `ErrorCodes.cs`, `errors.py`, `docs/PROTOCOL.md` | A1 | the assistant knows whether to fix an argument, pick a candidate or stop | tests per code; the 36 tools of the measurement reclassified | L | medium: protocol change, versioned |
| 8.3 | One shared resolver for views, levels, types and families: on a miss it returns up to five close names with ids; on a tie it returns the tied ids | script helpers of `Rift.Scripting` | A3 | a second call that succeeds instead of a guess | tests: miss, tie, exact | M | low |
| 8.4 | Say the API limits before the call: remove the `formula` argument from `add_schedule_calculated_field` or state the limit in its description; same for the slope kind of `create_spot_dimension` | two tool specs and scripts | A2 | no call for something impossible | `tools --check`; the two tools leave the worst-ten list | S | none |
| 8.5 | Same failure twice: the server recognises the fingerprint of a call that just failed with the same message and adds "same failure as run X: change the approach, do not resend" | `mode.py` fingerprints, `client.py` | A4 | no loop of identical failures | test: third identical call carries the note | M | low |
| 8.6 | Script contract in three lines in the descriptions of `run_modify`, `create_family`, `edit_family`: the run holds the transaction; never open, commit or close one; never close or load a document from the body | tool descriptions | A5 | fewer transaction errors | rate of A5 messages in the next report | S | none |
| 8.7 | Lint rules before anything reaches Revit: `LoadFamily(` or `.Close(` in a body that the run wraps in a transaction; a name used and never defined or imported (parso is already a dependency); an instance member called on a class | `lint.py`, tests | A5, A6 | the errors of A5 and A6 are refused in milliseconds with the fix | one test per rule, built from the measured messages | L | low: warnings first, errors once false positives are known |
| 8.8 | `run_query`: when the lint sees a write call, the answer says "use run_modify" without calling Revit | `lint.py`, `run_query` | A7 | no round trip for a write that will be undone | test; `WRITE_IN_QUERY` rate in the next report | S | low |
| 8.9 | Busy answers carry `retry_after_s`, and the server waits a few seconds for the lease before answering `TARGET_BUSY` | `client.py`, `transport` | A8 | fewer failed calls when two agents share Revit | test with two clients | M | low |

Target for phase 8: failure rate under 5 %, free-code `SCRIPT_ERROR` under 8 %, measured by 8.1 over two weeks.

Phases 1 and 2 of the first file also serve precision: fewer tools listed means fewer wrong picks, and refusing
unknown argument keys (1.5) removes silent mistakes.

## 5. Points to decide

| # | Point | Options | Recommendation | Reason | Blocks |
|---|---|---|---|---|---|
| 1 | Default shipped to every user. **Decided 2026-12-17 by the maintainer: Loki for everyone** (RIFT is shared, not sold: it ships the configuration its maintainer uses), ADR-054. The recommendation in the next columns was not followed | ask (today); Loki; Heimdall | ask stays the shipped default, `default_mode` is set per machine | Loki lifts the script limits (a script may start a program); a public project whose claim is its guard rails should not remove them silently, and one key gives the maintainer Loki | 6.1, 6.6 |
| 2 | Tools the Loki profile still confirms | none; undoable-only; today's list | delete, purge, close, synchronise, enable and run worksharing | these are what Revit's undo does not bring back | 7.2 |
| 3 | Scripts that delete | confirm always; confirm except on a SANDBOX copy; never | except on a document whose name carries a SANDBOX marker | acceptance work on throwaway copies is where most of the 26 came from (supposition to check) | client-side guard |
| 4 | New error codes | add four codes; keep `SCRIPT_ERROR` with a `kind` field | a `kind` field first (no protocol break), codes at the next protocol version | same information for the assistant, no client breaks | 8.2 |
| 5 | Lint severity | warnings; errors | warnings for two weeks, then errors for the rules with no false positive | a wrong refusal costs more than a late one | 8.7 |

## 6. Not verified

- Counts come from transcripts, not from the run journal: a call made outside an assistant session is missing.
- The causes of `SCRIPT_ERROR` were classified by message pattern; 46 free-code failures stay unclassified.
- The share of the 26 script confirmations that ran on throwaway copies is not measured.
- Nothing was played in Revit.
