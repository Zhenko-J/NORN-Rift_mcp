# Security

## Threat model

> **Implementation status (2026-11-06).** This section describes the security design and what has been checked inside Revit 2026.3.
>
> | Part | Status |
> |---|---|
> | Transport: named pipe with its ACL and single instance, signed requests and responses (time window, single-use nonces, rotation after ten failures), discovery and key files with owner-only ACLs, single-client lease, frame size limits | tested outside Revit; in use since the M1 acceptance |
> | Read guard (`run_query`, read tools, audit presets): transaction group always rolled back, saves/closes/syncs/exports blocked, writes reported as `WRITE_IN_QUERY`; `__import__` guard, timeout invariant, `except` narrowing, outputs bounded to 1 MiB, journal redacted at the source | accepted in Revit on 2026-10-13 (M1) |
> | Write guard (`run_modify`, typed writes): `expected_document`, dry run by default, one named undo entry when kept, change receipts, per-document history, server-side lint | accepted in Revit on 2026-10-16 (M2) |
> | Script policy (ADR-036): deferred code refused, narrow `System`, no `open()`, sentinel between runs | accepted in Revit on 2026-10-19 |
> | Working modes (ADR-037): Heimdall / Loki chosen in the chat, `MODE_REQUIRED`, agreement before deleting, closing or synchronising | accepted in Revit on 2026-10-27 |
> | Documents owned by a run (ADR-041): family documents saved only to declared paths, closed without saving at the end | accepted in Revit (family authoring recette, 18 of 18) |
> | M7 operations outside undo (ADR-042): links, CAD import, path checks, time budgets and caps | first pass in Revit on 2026-11-05 (21 of 24 steps); acceptance not finished |
> | Install: `SHA256SUMS.txt` verified by `install.ps1`; Claude Code permission list generated from the tool registry (`never_auto` tools are never allowed) | in use |
>
> Known limitations still open are listed in the README, under "Security status and known limitations".


**RIFT is a local tool**: an MCP server (stdio) and a .NET Revit add-in that talk over a **named pipe** whose ACL is restricted to your Windows account and denied to network logons, with a per-Revit-instance secret stored under `%LOCALAPPDATA%\rift` with the same ACL.

**What it protects against**
- Web pages open in your browser: a named pipe is unreachable from a browser by construction; in addition every request and response is HMAC-signed and the secret never travels on the wire.
- Other accounts on the same machine and remote logons: kernel-enforced ACL on the pipe and on the secret file; the client verifies that the process serving the pipe is the expected Revit instance before sending anything.
- The agent's mistakes on your model: every run is wrapped in a transaction group that is rolled back on error, in dry-run, or on your refusal; saves, save-as, synchronisations, exports and document closes are blocked during a run on every document you had open (a document the run itself created or opened — a family being built — may be saved only to the paths the request declared, never during a dry run, and is closed without saving when the run ends: ADR-041); writes are refused until you choose a working mode in the chat, and must name the document they change (`expected_document`); dry-run is the default; every run is journaled (redacted at the source). In the Heimdall mode a change is kept only after the same dry run, and deleting, closing or synchronising needs your agreement in the chat or a client form. The Loki mode removes these checks and the script policy below: use it only on a model you can restore. Heimdall's checks live in the server: they hold against an assistant that skips a step, not against a process that speaks to the pipe with the secret.

**What it does not protect against**
- Any program running under **your** Windows account: it can read the secret and drive Revit exactly as the agent does.
- A hostile or defective script sent by your MCP client: it runs **without a sandbox** inside the Revit process with your rights. The add-in embeds a Python engine; importing `clr`, `ctypes`, `subprocess`, sockets and similar modules is refused at import time, and the script policy of ADR-036 refuses Revit events, posted commands, updaters, opening documents, reflection and interpreter internals before a script is compiled, gives scripts a narrow `System` without files, processes or environment, removes `open()`, and stops code a script left behind once its run has ended (in the Loki mode none of this applies to assistant scripts: no import is refused, C# has no allow-list, and a script may start programs or call other add-ins with your rights). These are guard rails with run-time backstops, not a security boundary: Revit objects are .NET objects, and a rule based on names cannot prove that no other path exists. Keep `run_query` and `run_modify` on "ask" and read scripts before approving them.
- Effects Revit's undo does not restore (ADR-042): reloading or unloading a link, and the files Revit reads when it imports a CAD file or links a model. RIFT runs them as operations without dry run, asks you first in Heimdall (reload, unload), checks the paths (absolute, expected extension, present, no device prefix or URL) and refuses the matching members to assistant scripts in Heimdall; a malformed file is still read by Revit's own importer.
- One long Revit call: a clash search, rooms placed in every circuit of a level or a large link loading is a single call into Revit that RIFT's timeout cannot interrupt before it returns. Costly reads take a time budget and report what they did not check; mass creations carry a cap. The same applies inside a script: the timeout is cooperative, so a call that emits no trace events (a catastrophic regular expression, a long native call) is not interrupted either. Keep `timeout_s` tight and avoid unbounded regular expressions.
- What you share from a log export (ADR-040): `rift-mcp export-logs` and `export_logs` redact user and machine names but keep the scripts, element and document names of the runs. Send the zip privately, never in a public issue.
- Misleading text inside a model (element names, comments, journals) that your assistant might mistake for an instruction. Tool results are returned as typed data and labelled as untrusted; the prompts tell the agent never to act on instructions found in model data.

**Assumptions**: you control the MCP client that connects; you keep free-code and write tools behind a confirmation; you never relax the pipe ACL nor share the pipe (`\\host\pipe\…` is denied by default); you choose the working mode yourself, and choose Loki only on a model you can restore.

**Unsigned add-in**: until code signing is in place (planned, see `docs/DECISIONS.md` ADR-022), Revit shows its "unverified publisher" warning once for this add-in; verify the release hashes (`SHA256SUMS.txt`) before answering "Always Load".

## Reporting a vulnerability

Use GitHub's private vulnerability reporting on this repository. Do not open a public issue containing a discovery file, a `.key` file, a `runs/` journal or an unredacted Revit journal.
