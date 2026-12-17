# Troubleshooting

Start with `rift-mcp doctor`. Every failed call returns `{"ok": false, "error": {"code", "message", "details"}}`. The codes below are the ones you are likely to meet; [docs/PROTOCOL.md](PROTOCOL.md) lists them all.

| Code or symptom | Meaning | What to do |
|---|---|---|
| `NO_TARGET` | No live Revit with the RIFT add-in was found | Start Revit and check that the `NORN` tab shows the `RIFT` panel. Run `doctor`. |
| `AMBIGUOUS_TARGET` | Several Revit instances run the add-in | Pin one with `switch_target` (pids from `list_targets`), or pass `pid` to each tool |
| `WRONG_HOST` | The `pid` given is an AutoCAD instance for a Revit tool, or the reverse | Drop `pid`, or pass one of the right host (`list_targets`) |
| `TARGET_LOST` | The instance went away (Revit restarted). Since M8 the same call rediscovers the new instance when nothing of it had reached the add-in | Call again if it still comes back |
| `TARGET_CHANGED` | The pid was reused, or the pipe is served by another process, or the response proof failed | Call again. If it persists, run `doctor` and restart Revit. |
| `TARGET_BUSY` | The add-in's pipe stayed busy (another client or another call is being served). The server waits for it, about 6 s, before answering; nothing was sent | Call again after `details.retry_after_s` seconds |
| `LEASE_HELD` | Another client holds the 60-second lease (another assistant session, or `selftest` running alongside your client) | Close the other client or wait 60 s. **Status** shows the holder. |
| `AGENT_CONFLICT` | Another assistant add-in is loaded in this Revit (listed in `other_agents`); RIFT does not keep changes while it is (ADR-019) | Unload it, or set `coexist_with_other_agents: true` in `config.json`. Dry runs still work. |
| `UNAUTHORIZED` | The signature was refused (wrong secret, clock outside ±120 s, replayed nonce) | Restart the MCP server. After ten failures the add-in rotates its secret, and the client re-reads it once. |
| `PROTOCOL_MISMATCH` | Server and add-in speak different major protocol versions | Rebuild both from the same commit |
| `REVIT_BUSY` | Revit did not start the job within `start_timeout_s`; the message names the modal dialog when there is one | Close the dialog and call again (`details.retry_after_s` says after how long). The cancelled job never runs later. |
| `MODE_REQUIRED` | No working mode is in force (`default_mode` is `ask` and you have not chosen yet); reads work, changes, saves, closes and syncs do not (ADR-037) | The assistant asks you, in the chat, Heimdall or Loki, and calls `choose_mode` with your answer |
| `DRY_RUN_FIRST` | Heimdall: a change was asked with `dry_run: false` without the same dry run in the last 30 minutes | Dry-run the call, read the receipt, then call again with the same arguments |
| `CONFIRM_IN_CHAT` | Heimdall: the call deletes, closes or synchronises, and the client cannot show a form | The assistant asks you in the chat and, only on your yes, calls `confirm_change` with the token, then the call again |
| `USER_DECLINED` | You declined the agreement form of a Heimdall call | Nothing was done. Ask again only if you change your mind. |
| `NO_DOCUMENT` | No active document | Open one |
| `DOCUMENT_MISMATCH` | `expected_document` names no open document, or not the one the tool acts on | Fix the title, file name or full path (`get_context` lists them) |
| `EXPECTED_DOCUMENT_REQUIRED` | A write was sent without `expected_document` | Pass the path or title from `get_context` |
| `LINT_ERROR` | The server lint found an error; nothing was sent | Fix the line given in `details` |
| `WRITE_IN_QUERY` | A read tried to write; everything was rolled back | Use `run_modify` (dry run first) for changes |
| `READ_ONLY_MODE` | `run_query` was called with a mode other than `query`, or with a script that commits a transaction (lint `E019`); nothing was sent | Use `run_modify` (dry run first). To only measure, roll the transaction back instead of committing it. |
| `SCRIPT_ERROR` | The script raised an exception, or a typed tool could not resolve an argument | Read `error.line` and `error.message`. For typed tools, line numbers include the shared prelude. |
| `details.same_failure` on an error | The same call (same tool, same arguments, same document) already failed with the same message in this session; `run_id` names the first run, `times` counts them | Change the script, the arguments or the tool. Sending it again unchanged fails again. |
| `lint.warnings` with `W012`, `W013` or `W014` | Before anything runs, the lint saw a family loaded (`W012`) or a document closed (`W013`) while a transaction is open, or a name the script never defines or imports (`W014`). The call is sent all the same | Apply the fix the warning gives; when the script then fails, the error message repeats it |
| `TIMEOUT` | The script passed `timeout_s`; everything was rolled back | Narrow the script, or raise `timeout_s` (up to 3600) |
| `TIMEOUT_UNAVAILABLE` | The engine's trace hook did not fire, so RIFT refused to run anything without a working timeout | Restart Revit. The add-in log should show `timeout_available=True` at start-up, and **Status** shows the engine state. |
| `PAYLOAD_TOO_LARGE` | The answer exceeded the 1 MiB frame | Return less. Results above 700 KiB come back through `result_ref`. |
| `LISTENER_DEAD` | Revit refused or lost the add-in's external event | Restart Revit |
| `JOB_NOT_FOUND` | Unknown job, or it expired after 10 minutes | Run the call again |
| `WRITE_FAILED` | `audit_template_write` could not write to `write_to` | Check the folder and your rights |
| `install.ps1`: "Revit is running" | The installer never touches a running Revit | Close Revit and run it again |
| `install.ps1`: SHA256SUMS mismatch | The staged folder differs from its sums | Rebuild. `-SkipHashCheck` exists but defeats the check. |
| `setup.ps1 -FromRelease`: "SHA-256 mismatch" | A downloaded zip differs from the line of the release's `SHA256SUMS.txt`: the download is incomplete, or the file was changed. Nothing was unpacked or installed. | Run it again. If it happens twice, do not install the files and open an issue. |
| `setup.ps1 -FromRelease`: "was not found in release" | That release carries no built files (v1.0.0), or none for that Revit year | Pick another version, or build from the clone (`setup.ps1` without `-FromRelease`) |
| `install claude` fails | The `claude` CLI is missing, or a server named `rift` is already registered | Run `claude mcp remove rift` and retry, or paste the printed config block |
| No `NORN` tab in Revit | The add-in did not load | Check `%APPDATA%\Autodesk\Revit\Addins\2026\rift.addin` and the log under `%LOCALAPPDATA%\rift\logs\` |

When you open an issue, attach the (redacted) output of `rift-mcp doctor` and, if relevant, the `run_id`. Never post a `.key` file, a discovery file or an unredacted journal.

To have RIFT's behaviour on a machine looked at, run `rift-mcp export-logs` there (or ask its assistant to call `export_logs`) and send the zip privately; to have it done by itself on every machine, set a private shared folder with `rift-mcp share --dir` and read them all with `rift-mcp field-report`. It holds the scripts, element and document names of the runs: user and machine names are redacted, project content is not, so never attach it to a public issue.
