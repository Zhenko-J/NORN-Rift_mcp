# Installing RIFT

This guide is for a person installing RIFT on their own Windows machine. If you want an AI agent to do it for you, point it to [`agents/install.md`](agents/install.md); it follows the same steps with extra checks.

RIFT needs nothing but Revit: no pyRevit and no other add-in. In Revit it shows up as the `RIFT` panel of a ribbon tab named `NORN`, which RIFT creates when it is missing.

## 1. Before you start

| You need | Why | How to get it |
|---|---|---|
| Windows 11 | RIFT talks to Revit through a Windows named pipe | — |
| Autodesk Revit 2025, 2026 or 2027 | RIFT builds one add-in per year; only 2026 has been exercised inside Revit so far. Revit 2024 and earlier are not supported (.NET Framework 4.8) | — |
| PowerShell 7 (`pwsh`) | runs the setup script | `winget install Microsoft.PowerShell` |
| .NET SDK 8.0.400 or later (Revit 2025, 2026); .NET SDK 10 (Revit 2027) | builds the add-in (Revit does not need to be installed for the build); the newest SDK installed builds every year. Not needed when you install the add-in built by a release (`-FromRelease`, below) | `winget install Microsoft.DotNet.SDK.8` (or `.10`) |
| uv | installs Python 3.13 and the server dependencies, once | `winget install astral-sh.uv` |
| Git | to clone the repository | `winget install Git.Git` |
| An MCP client | the assistant that uses RIFT; Claude Code is set up automatically, any stdio client works | [Claude Code](https://docs.anthropic.com/claude-code) |

No administrator rights are needed: the add-in is installed for your Windows account only, and the server lives inside the repository folder. After installing PowerShell, .NET or uv, **open a new terminal** so that they are on your PATH.

## 2. Install in one command

Close Revit (save your work first), open PowerShell 7 and run:

```powershell
git clone <repository-url> RIFT
cd RIFT
pwsh -File setup.ps1
```

The script prints each step and stops at the first problem with what to do. It:

1. checks the requirements above and that Revit is closed (and AutoCAD, when AutoCAD 2026 is installed);
2. builds the add-in once for every supported Revit year installed on the machine (`dotnet build addin/rift.sln -c "Release R26"`, `"Release R25"`, `"Release R27"`), or for the years given with `-Year 2025,2026` (with `-FromRelease` it builds nothing and takes the add-in a release built, see below);
3. installs each year into its own `%APPDATA%\Autodesk\Revit\Addins\<year>\`, after checking every file of every year against that year's `SHA256SUMS.txt` (one mismatch and no year is installed); when AutoCAD 2026 is installed, also deploys the AutoCAD bundle to `%APPDATA%\Autodesk\ApplicationPlugins\RIFT.bundle\` from the same build (`tools\dev-deploy-acad.ps1`, which checks its `SHA256SUMS.txt` too);
4. sets up the server (`uv sync`);
5. registers it in Claude Code as `rift` (`claude mcp add … --scope user`), or prints a configuration block when Claude Code is not installed;
6. checks that the add-in files are in place and that the server starts;
7. tells you what to do next.

Useful options:

| Option | Effect |
|---|---|
| `-CheckOnly` | runs the checks only, changes nothing |
| `-Year 2025,2026` | builds and installs for these Revit years only (default: every supported year installed) |
| `-Scope local` or `-Scope project` | registers RIFT for this folder only, or in a shared `.mcp.json`, instead of for every project |
| `-NoRegister` | sets everything up but registers nothing; prints the block for any MCP client |
| `-SkipAddin` | server only (Revit may stay open) |
| `-SkipAcad` | leaves the AutoCAD bundle as it is (AutoCAD may stay open) |
| `-SkipServer` | add-in only |
| `-FromRelease`, `-FromRelease 1.1.0` | installs the add-in built by the latest release, or by that version, instead of building it (no .NET SDK) |
| `-ReleaseDir <folder>` | the same from a folder that already holds the files of a release (no network) |

Running `setup.ps1` again is safe: it rebuilds, reinstalls and registers again.

### Without the .NET SDK: the add-in built by a release

A release that carries built files has one zip per Revit year (`rift-<version>-revit-<year>.zip`), one for AutoCAD (`rift-<version>-autocad-2026.zip`) and one `SHA256SUMS.txt` that lists them. The first release, v1.0.0, carries none.

```powershell
pwsh -File setup.ps1 -FromRelease            # the latest release
pwsh -File setup.ps1 -FromRelease 1.1.0      # that version
```

Step 2 then downloads `SHA256SUMS.txt` and the zip of each Revit year to install (and the AutoCAD one when AutoCAD 2026 is installed), compares the SHA-256 of every zip with its line, and only then unpacks them into a temporary folder; step 3 installs from there exactly as it installs a local build, with the same check of every file against the `SHA256SUMS.txt` of the add-in folder. One zip whose hash differs stops the installation before anything is unpacked: nothing is installed. The check tells a damaged or altered download from the published one; the list and the zips come from the same release.

On a machine without network access, download the files of the release elsewhere, copy them into one folder and run `pwsh -File setup.ps1 -ReleaseDir <folder>`. With `-CheckOnly` the hashes of that folder are verified and nothing is unpacked.

The clone still provides `setup.ps1` and the server. Check out the tag of the release you install (`git checkout v1.1.0`) when you want the server and the add-in at the same version.

## 3. Check that it works

1. **Start Revit.** The add-in is not code-signed yet, so Revit asks once whether to load it: answer **Always Load**.
2. Open the **NORN** tab, find the **RIFT** panel. Hover **server on** and **status** to read what they do, then click **status**: it shows the add-in version, the server state, the pipe and the script engine.
3. With Revit running, check the connection from the repository folder:

   ```powershell
   uv run --directory server rift-mcp doctor
   ```

   It lists the Revit instances it found and which one the server will use.

4. In Claude Code, ask: *"Use rift: get_context"*. The answer names the active document, its class (`sandbox`, `reference`, `unsaved` or `unmarked`, for information only) and the working mode of the session (Loki unless you set another default). A small card appears in the corner of Revit for each call.

## 4. Recommended settings

**Permission rules.** By default your client decides when to ask before a tool runs. RIFT ships a generated list that lets the 35 read tools run freely and asks before each of the 58 others (scripts, writes, history, job control). Merge it into your Claude Code settings:

```powershell
uv run --directory server rift-mcp permissions --install
```

`--install` adds RIFT's rules to `~/.claude/settings.json` (`--scope project` or `--scope local` for `.claude/settings.json` or `.claude/settings.local.json` in the current folder), moves a RIFT rule that sits in the wrong list, keeps every other rule, and writes a backup of the file first. `setup.ps1 -WithPermissions` does the same during installation. `rift-mcp doctor` reports, under `permissions`, whether scripts and writes ask first.

**Or rely on the working mode.** A session starts in **Loki** (minimum guards: changes kept at once, nothing asked, assistant scripts trusted; only on a model you can restore). Say "Heimdall" in the chat, or click the mode button of the RIFT panel, for **Heimdall** (almost full auto: every change is dry-run first, then kept; RIFT asks you before deleting, closing or synchronising). `rift-mcp default-mode heimdall` makes Heimdall the mode every session starts in; `rift-mcp default-mode ask` makes the assistant ask you at each session (`setup.ps1 -DefaultMode heimdall` or `ask` writes the same key during installation). Nothing is asked in Revit. If that is the confirmation you want, let Claude Code stop asking for each RIFT tool:

```powershell
uv run --directory server rift-mcp permissions --install --profile session
```

(`setup.ps1 -WithPermissions -PermissionProfile session` during installation; `--profile ask` to go back; `--profile loki` sits between the two: Claude Code asks only before deleting, purging, closing a document, synchronising and worksharing.) `doctor` then reports the profile `session`. The rules alone: `rift-mcp permissions --format claude` or [`docs/pamphlet/permissions.claude.json`](docs/pamphlet/permissions.claude.json).

**Where the assistant works.** In both modes the assistant works in the document shown in Revit, whatever its file name; every write names that document (`expected_document`). If you want it to work on a copy, ask it for a SANDBOX copy (a file name containing a marker such as `SANDBOX` as a separate word; see `sandbox_markers` in the [reference, Configuration](docs/REFERENCE.md#configuration)). A kept change is one undo entry named `Agent: <title>`.

**The pause.** The large **server on** button in the RIFT panel pauses RIFT at once: every call is refused with `PAUSED` until you click again. Use it whenever you want the assistant out of your model.

## 5. First session

Ask your assistant, for example:

- "With RIFT, tell me which document is active and which working mode is set." (Loki unless you set another default; say "Heimdall" when you want guard rails.)
- "List the view templates and the views that use each one."
- "Run the RIFT model audit prompt." (In Claude Code, MCP prompts are slash commands such as `/mcp__rift__model_audit`.)
- "Duplicate the view template *Floor Plan 1:100* as *Floor Plan 1:100 - draft*. Dry run first and show me the receipt, then keep it."

To check the whole installation, run `uv run --directory server rift-mcp selftest`. It only reads (and, when `default_mode` is `ask`, checks that a change without a working mode is refused), unless the active document is a SANDBOX copy and you add `--write` (write tools as dry runs). The selftest keeps this SANDBOX-only rule of its own.

## 6. Update

```powershell
git pull
pwsh -File setup.ps1          # or: pwsh -File setup.ps1 -FromRelease
```

with Revit closed.

## 7. Uninstall

With Revit closed:

```powershell
pwsh -File install.ps1 -Uninstall -Years 2026     # or -Years 2025,2026,2027
claude mcp remove rift
```

Add `-Purge` to the first command to delete `%LOCALAPPDATA%\rift` (logs, run journals, change history) as well. Then delete the repository folder.

## 8. Manual installation

The same steps without `setup.ps1`, from the repository folder, Revit closed:

```powershell
dotnet build addin/rift.sln -c "Release R26"      # one build per year: "Release R25", "Release R27" (.NET SDK 10)
pwsh -File install.ps1 -Years 2026                 # or -Years 2025,2026: each into Addins\<year>\
uv sync --directory server
uv run --directory server rift-mcp install claude
```

`install claude` runs `claude mcp add --transport stdio --scope user rift -- <server command>` and prints an `mcpServers` block for other clients; add `--print` to see the command without running it. It never edits a client configuration file itself.

**From the files of a release, by hand.** `pwsh -File tools/get_release.ps1 -Years 2026 -Destination <folder>` downloads, verifies and unpacks a release (`-Version 1.1.0` for a given one, `-Acad` for the AutoCAD bundle, `-ReleaseDir` for files already downloaded); `pwsh -File install.ps1 -Years 2026 -Source <folder>` then installs it. Without any script, a Revit zip unpacks into `%APPDATA%\Autodesk\Revit\Addins\<year>\` (it holds `rift.addin` and the `rift` folder) and the AutoCAD zip into `%APPDATA%\Autodesk\ApplicationPlugins\`; compare the SHA-256 of the zip with `SHA256SUMS.txt` yourself first (`Get-FileHash <zip>`), and unblock the zip before unpacking it (`Unblock-File <zip>`).

**Other MCP clients** (Claude Desktop, Cursor…): run `uv run --directory server rift-mcp install claude --print` and paste the printed `mcpServers` block into the client's configuration.

## 9. Troubleshooting

| Symptom | Cause | What to do |
|---|---|---|
| `setup.ps1` stops at "Revit is running" | the add-in files are in use | save, close Revit, run again; or `-SkipAddin` for the server only |
| `.NET SDK 8.0.400 or later not found` | no SDK, or only a runtime | `winget install Microsoft.DotNet.SDK.8`, new terminal; or `-FromRelease`, which builds nothing |
| `SHA-256 mismatch for rift-…zip` | the downloaded zip is not the one the release lists: incomplete download, or a changed file | run again; if it happens twice, do not install the files and open an issue |
| `… was not found in release …` | that release carries no built files (v1.0.0), or has none for that Revit year | pick another version, or build from the clone (`setup.ps1` without `-FromRelease`) |
| `.NET SDK 10.0.100 or later not found` | Revit 2027 runs on .NET 10 | `winget install Microsoft.DotNet.SDK.10`, new terminal; or `-Year` without 2027 |
| `Revit 2024 is not supported` | Revit 2024 and earlier run on .NET Framework 4.8 | use Revit 2025 or later |
| `uv not found` | uv not installed or not on PATH | `winget install astral-sh.uv`, new terminal |
| `claude mcp add failed` | a server named `rift` is already registered | `claude mcp remove rift --scope user`, run again |
| no `NORN` tab in Revit | the add-in did not load | check `%APPDATA%\Autodesk\Revit\Addins\<year>\rift.addin` (the year of the Revit you started) and the log in `%LOCALAPPDATA%\rift\logs\` |
| `NO_TARGET` in the assistant | Revit is not running, or not with the add-in | start Revit, then `rift-mcp doctor` |
| `TARGET_LOST` once after restarting Revit | the server remembered the previous Revit | ask again: the second call finds the new instance |
| `LEASE_HELD` | another assistant session holds RIFT | wait about a minute, or close the other session |
| `PAUSED` | you paused RIFT in Revit | click the button again in the RIFT panel |
| `MODE_REQUIRED` | `default_mode` is `ask` and no working mode is chosen yet | tell the assistant Heimdall or Loki; it calls `choose_mode` with your answer |
| `CONFIRM_IN_CHAT` | Heimdall: the assistant wants to delete, close or synchronise | answer yes or no in the chat; the assistant goes on only on your yes |
| `AGENT_CONFLICT` | another assistant add-in is loaded in Revit; RIFT does not keep changes while it is | unload it, or set `"coexist_with_other_agents": true` in `%LOCALAPPDATA%\rift\config.json` and restart Revit |
| `REVIT_BUSY` | a Revit dialog is open | close the dialog and ask again |

More codes and their meaning: [Troubleshooting](docs/TROUBLESHOOTING.md). Security model and known limitations: [SECURITY.md](SECURITY.md) and [docs/SAFETY.md](docs/SAFETY.md#security-status-and-known-limitations).
