## reliability — make what exists reliable

Nothing has been run in Revit (Revit and AutoCAD belong to the user during the work). Everything below is **unchecked in Revit**; what is proven outside Revit is proven by `test_m8_reliability.py` (fake add-in, real named pipe) and `ReliabilityTests.cs` (real `PipeListener`, real IronPython engine, real C# engine). To run on a SANDBOX copy of a project, with the add-in of this branch installed (no test build in the working Revit: distinct version, Revit restarted).

### 1. Cancel while waiting (`list_jobs`, `cancel_job`)

1. Heimdall mode. Call A: `run_query {script: "i = 0\nwhile True:\n    i += 1\n", timeout_s: 120}`.
2. While it runs (within 10 s), call B: `list_jobs`. Expected: `waiting` contains a line `tool: run_query`, a non-empty `job_id`, `state: running`, `age_s` growing from one call to the next; `jobs` (add-in side) contains the same `job_id`, `tool: run_query`.
3. Call C: `cancel_job {job_id}`. Expected: `cancel: requested` in under 3 s (the pipe is no longer held for 25 s by call A).
4. Expected on call A: it ends within the following 3 s, on a stop (`TIMEOUT`/`cancelled`, depending on the engine's current answer), Revit responsive.
5. Same thing with a `run_modify` that creates levels in a 30 s loop: after the cancellation, no `Agent: …` entry in the undo stack, no level created.
6. MCP client that shows progress (Claude Code): while waiting for call A, a notification of the kind `run_query: job <id> running; cancel_job <id> stops it`. To note if the client does not show it (not a blocker: `list_jobs` is enough).
7. Revit activity card: during a long job, no more `running` line every two seconds; the end of the job is shown once.

### 2. Rediscovery in the same call

1. `get_context` (without `pid`), note `target.pid`.
2. Close Revit (by the user), restart it, reopen the SANDBOX copy, wait for the RIFT ribbon.
3. `get_context` without `pid`: expected `ok: true` **on the first call**, with `rediscovered: {from_pid, to_pid, reason: TARGET_LOST}`; no more `TARGET_LOST` followed by a second call.
4. With `switch_target` pinned to the old pid: expected `TARGET_LOST` (rediscovery never moves a target chosen by the user).
5. A `run_modify` in progress when Revit is closed: expected an error, never a second run on the new instance (the history of the new instance does not contain that change).

### 3. Pipe timeouts and secret rotation

1. `rift-mcp doctor` answers as before (`health` probe capped at 10 s).
2. Rotation: send 25 badly signed frames in under a minute (test script outside Revit on the pipe name); expected a single rotation (`generation` +1 in the discovery file), the add-in log traces the hold-back; the MCP client keeps working. After 5 minutes, ten new failures rotate the secret a second time.
3. A client that connects to the pipe without sending anything is disconnected after 10 s (log: `the client stalled`); during those 10 s RIFT's calls wait then go through.

### 4. Regular expressions and other calls without a trace event

In `run_query`, Heimdall and Loki mode (ADR-052: the match timeout applies in Loki too; run points 1, 2 and 5 in both modes), `timeout_s: 60`:

1. `import re\nresult = re.match(r'^(a+)+$', 'a' * 40 + '!')` → error `RegexMatchTimeout` ("a regular expression ran longer than 5 s…") in about 5 s; Revit stays responsive.
2. `from System.Text.RegularExpressions import Regex\nresult = Regex.IsMatch('a' * 40 + '!', r'^(a+)+$')` → same error.
3. `import re\nresult = re.sub(r'\s+', ' ', 'a  b')` → `'a b'` (ordinary patterns work, with no visible cost on `audit_families`, which compiles many of them: compare its duration before and after).
4. `import time\ntime.sleep(600)` with `timeout_s: 3`, in Heimdall and in Loki (ADR-053) → `TIMEOUT` in 3 to 4 s; `cancel_job` also stops the script during the `sleep`. A call whose own job exceeds its timeout answers `TIMEOUT` with `details.job_id` and `own_job: true`, never `TARGET_BUSY`.
5. C#: `return System.Text.RegularExpressions.Regex.IsMatch("aaa", "a+");` → compilation refused "needs a match timeout"; with `TimeSpan.FromSeconds(1)` as last argument, the script runs.
6. Typed tool that compiles a pattern supplied by the assistant: `analyze_view_names {pattern: "^(a+)+$"}` on a project where a view is called `aaaa…a!` (40 a) → script error in about 5 s instead of a frozen Revit.

### 5. `rift-mcp selftest --tools`

1. On the SANDBOX copy, Heimdall or Loki mode held by the add-in: `rift-mcp selftest --tools`. Expected: one `probe` line (`n reference(s)`), then **one line per typed tool** (≈160), each `ok`, `refused`, `failed` (with the error) or `skipped` (with the reason: "the model has no link…", "changes the user's active view…").
2. Afterwards: Revit's undo stack is unchanged; `get_change_records` shows only `dry_run` receipts.
3. On a document that is not a SANDBOX copy: a single line `tools failed: needs a SANDBOX copy…`, no tool run.
4. Collect the `failed` ones: they are broken tools **or** minimal arguments to fix in `SELFTEST_ARGS` (`server/src/rift_mcp/selftest_tools.py`). The arguments that cannot be checked outside Revit, to confirm here: family template `Metric Generic Model` (name depending on the installed language), `set_material_assets {thermal: {conductivity}}`, `create_rebar` on the first floor (must be a concrete host), `create_dimension` on the first two walls (parallel or not), `create_mep_fitting` on the first two ducts.
5. `rift-mcp selftest --tools --only create_wall,list_levels`: two tool lines only.

### 6. The working mode only changes through the lease holder (audit R7)

Revit just opened (no mode held, ribbon `mode` button on "no mode"), two MCP clients on the same Revit: A (the assistant) and B (a second client, server started with a retained Loki mode, or a read-only `rift-mcp`).

1. A makes a write (dry run of a `create_text_note`) without having called `choose_mode`: `MODE_REQUIRED` on the server side, nothing changes in Revit.
2. B makes a read (`get_context`, `list_levels`) declaring Loki: the read goes through, the ribbon stays on "no mode", B's `get_context` shows `mode: null`; the add-in log traces no mode change.
3. A calls `choose_mode heimdall`: ribbon on Heimdall ("set by" A's name). B reads again in Loki: the read goes through, the ribbon stays Heimdall; a write by B answers `LEASE_HELD`, and so does a `choose_mode loki` by B.
4. A, its server restarted with its retained mode after a Revit restart: its first write (dry run) sets the mode on the add-in; its reads before that write do not set it.

### 7. Heimdall asks before keeping assistant code that deletes (audit R8, ADR-051)

On a SANDBOX copy, Heimdall mode:

1. `run_modify` that deletes two detail lines (`doc.Delete(...)`), as a dry run: receipt `deleted: 2`. The same call with `dry_run: false`: client form ("… deletes or cannot be undone from Revit. Go ahead? Dry run: 0 added, 0 modified, 2 deleted. First deleted ids: …") or `CONFIRM_IN_CHAT` with a token; the ids quoted are indeed those of the two lines; nothing is kept before `confirm_change`. After consent: kept, one undo entry `Agent: …`.
2. A `run_modify` that only renames (receipt `deleted: 0`) is kept after its dry run without a question. Same test with a baked command (`run_baked_tool`) that deletes: the guard asks.
3. `edit_curtain_grid {operation: remove_segments}`: asks for consent; `add_grid_lines`: kept without a question.
4. Typed tools whose receipt counts deletions caused by Revit, **without** an expected question: `edit_wall_profile` (old sketch lines), `change_element_type` on a curtain wall, `set_mep_size` / `connect_mep_elements` (fittings replaced), `edit_family` reloading a family; alone or in a `batch`. Flag any typed tool that deletes the user's elements without saying so by its name or its arguments: it must go into `DELETES` or `REMOVING_ARGUMENTS`.
5. Loki mode: the same `run_modify` is kept on the first request, without a question.

### 8. The interface never brings Revit down (audit R23, R24)

1. Leave the Status window and the activity window open for an hour during normal work: Revit reports no exception, the window updates; the add-in log contains no `ui: ... refresh failed` line, or at most an isolated one.
2. Toggle pause / resume then Heimdall / Loki about twenty times in a row (ribbon and chat): the three LEDs and the mode button's image follow every time, no `ribbon: toggle LEDs failed` line.
3. Switch Revit from the light theme to the dark theme and back, windows open: LEDs, ribbon icons and windows follow, with no failing `ui:` or `ribbon:` line.
4. If `ui: ... refresh failed (n in a row)` lines appear, the window refreshes more slowly (up to 30 s) but Revit stays up, and the normal pace comes back as soon as the cause disappears; note the cause given in the line.
