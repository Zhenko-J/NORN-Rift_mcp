# Field delivery — execution plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** deliver a `NORN-Setup.exe` that installs the whole NORN suite (six add-ins, fonts, RIFT server, Claude
skills, field folder) with a RIFT audited and acceptance-tested in Revit 2026.

**Architecture:** three batches. Batch 1 in RIFT (audit, acceptance, fixes, start-up file `agents/connect.md`).
Batch 2 in NORN_Core, NORN_Edda, NORN_Texture (bundle package without installation). Batch 3 in NORN_Forge
(`05_Source/scripts/build-installer.ps1`, `05_Source/installer/src/*.cs`) and in the vault skills.

**Tech Stack:** C# (.NET 8 add-ins, C# 5 / .NET Framework 4.8 for the installer, compiled by `csc.exe`),
PowerShell 7, Python 3.13 (RIFT server, uv), IronPython 3.4 (tool scripts), xUnit, pytest.

**Spec:** `docs/dev/plans/field-delivery/00-design.md` (approved on 2026-12-11).

## Global Constraints

- Revit 2026 mandatory; the 2025 builds stay as they are, 2027 out of scope.
- RIFT and NORN_Core are public repositories: no firm, client, country or template name nor workstation path;
  `tools/check_private_terms.ps1` must pass. NORN_Forge and the vault are private.
- Revit belongs to the maintainer: no `mcp__rift__*` call, no `rift-mcp` command that talks to Revit, no
  installation until they have written in the chat that they free Revit. Never close Revit nor a document.
- Delete nothing existing without the maintainer's consent (elements, files, skills, variables).
- The installing machine needs nothing other than Windows 10/11, Revit 2026 and Claude: no .NET, no uv, no Python,
  no PowerShell 7.
- End of each RIFT task: `Release R26` build without warnings, `Rift.Tests` green, `pytest`, `ruff`, `--check`
  listings, `CHANGELOG.md` line (section `Unreleased`).
- The embedded server is taken by `git archive` at the add-in's commit: everything that ships must be committed.
- The parent folder of the repositories contains square brackets: PowerShell with `-LiteralPath`, never a Bash `cd`
  into it.
- RIFT commits: local identity `Zhenko-J`, message ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Skills already present as junctions** (maintainer's machine: `~/.claude/skills/norn-trace` is a junction to the
   vault): the installer must neither write into it nor delete it on uninstall. Test: Task 12, case
   "existing folder without marker or reparse point → ignored".
2. **`RIFT_SHARE_DIR` already set and valid** (maintainer's machine, synchronised folder): kept as is, no folder
   created. Test: Task 12, case "valid variable → unchanged".
3. **Documents redirected to a synchronised folder**: the field folder follows `Environment.SpecialFolder.MyDocuments`,
   not `%USERPROFILE%\Documents`. Test: Task 12, path computed through `MyDocuments`.
4. **First launch of Claude Code without a `~/.claude/skills` folder**: the installer creates it. Test: Task 12.
5. **Revit open during installation**: refusal, code 3, nothing placed (existing behaviour to keep with the new
   lines). Test: Task 14, `/silent` in preview with a fake `Revit.exe` absent/present if the preview allows it,
   otherwise checked by hand and noted.

---

## Batch 1 — RIFT top-notch

### Task 1: Commit the design branch

**Files:** the 15 modified and 7 new files of `git status` (`addin/src/Rift.Ui/**`, `addin/src/Rift.Revit/**`,
`addin/tests/Rift.Tests/{DesignTests,RibbonIconTests,UiTests}.cs`, `addin/Directory.Build.props`, `CHANGELOG.md`,
`docs/DECISIONS.md`, `CLAUDE.md`); `docs/dev/plans/field-delivery/00-design.md`, `02-plan.md`.

- [ ] **Step 1:** `dotnet build addin/rift.sln -c "Release R26"` → `0 Warning(s)`, `0 Error(s)`.
- [ ] **Step 2:** `dotnet test addin/tests/Rift.Tests -c "Release R26"` → no failure.
- [ ] **Step 3:** `pwsh -File tools/check_private_terms.ps1` → no term. Read `CLAUDE.md` (new): it must contain no
  private term; otherwise report it, do not commit it.
- [ ] **Step 4:** check that `CHANGELOG.md` `Unreleased` describes the visual identity; otherwise add the line.
- [ ] **Step 5:** two commits on `design/identite-i`: "UI: design identity I (Noir / Sable)" (code + tests +
  changelog + ADR), "Plans: field delivery design and plan" (docs/dev/plans/field-delivery).
- [ ] **Step 6:** `git push -u origin design/identite-i`, `gh pr create --base main` (body: summary + line
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`). Do not merge (Task 7).

### Task 2: Automatic audit

**Files:** Create `docs/dev/plans/field-delivery/01-audit.md` (sections: Automatic, Reviews, Acceptance, Findings
— table `id | area | severity | finding | evidence | state`).

- [ ] **Step 1:** run each command and note its result: `dotnet build addin/rift.sln -c "Release R25"`,
  `uv run --directory server pytest -q`, `uv run --directory server ruff check .`,
  `uv run --directory server ruff format --check .`, `uv run --directory server rift-mcp tools --check`,
  `rift-mcp schemas --check`, `rift-mcp permissions --check`, `uv run --directory server python ../tools/gen_pamphlet.py --check`,
  `dotnet run --project tools/revit_api_years -- --check`.
- [ ] **Step 2:** each failure becomes a finding `A-n` (severity blocker) in `01-audit.md`.
- [ ] **Step 3:** commit "Field delivery: automatic audit".

### Task 3: Independent reviews

**Files:** Modify `docs/dev/plans/field-delivery/01-audit.md` (Reviews section, findings `R-n`).

- [ ] **Step 1:** launch in parallel, read-only, one `revit-api-reviewer` reviewer per area, each with the
  instruction "findings graded blocker / to fix / minor, with file:line and evidence; modify nothing; no Revit
  call":
  1. core: named pipe and secret, `WriteGuard`, modes (`server/src/rift_mcp/mode.py` and the add-in side), document
     policy, receipts;
  2. modelling: `server/src/rift_mcp/m8/modelling.py` and its scripts `addin/src/Rift.Scripting/Tools/**`;
  3. editing, annotation, views and sheets: `m8/editing_annotation_views.py` and scripts;
  4. families: `create_family`, `edit_family`, `rift_family`;
  5. interface of the design branch: `addin/src/Rift.Ui/**`, `addin/src/Rift.Revit/Ui/**` (UI thread, resource
     leaks, theme that follows Revit);
  6. server security (`general-purpose` reviewer): Heimdall script guard, file paths, model data treated as data.
- [ ] **Step 2:** carry each finding into `01-audit.md`. Dismiss a finding only with evidence that it is wrong
  (cite the code), noted "dismissed".
- [ ] **Step 3:** commit "Field delivery: review findings".

### Task 4: Fixes (loop per finding)

**Files:** depending on the finding; test in `addin/tests/Rift.Tests/` (C#) or `server/tests/unit/` (Python).

For each blocker or "to fix" finding, in order of severity:
- [ ] **Step 1:** write the test that reproduces the finding, named after it (e.g. `test_r3_heimdall_refuses_open`).
- [ ] **Step 2:** run it → expected failure.
- [ ] **Step 3:** fix in the shortest way.
- [ ] **Step 4:** test green, then the full suite of the language concerned.
- [ ] **Step 5:** `CHANGELOG.md` line, state "fixed" in `01-audit.md`, commit "Fix R-n: <summary>".
Minor ones stay "open" in `01-audit.md`.

### Task 5: Start-up file for Claude

**Files:** Create `agents/connect.md`; Modify `agents/README.md`, `AGENTS.md` (one line each);
Test `server/tests/unit/test_agents_connect.py`.

**Interfaces:** Produces `agents/connect.md`, read by Task 11 (copied as `rift-connect/SKILL.md` with a
`name: rift-connect` / `description:` header added at build time). The file therefore carries no YAML header.

- [ ] **Step 1: failing test**

```python
CONNECT = Path(__file__).parents[3] / "agents" / "connect.md"

def test_connect_guide_exists_and_is_short():
    text = CONNECT.read_text(encoding="utf-8")
    assert len(text) < 6000

def test_connect_guide_names_the_steps():
    text = CONNECT.read_text(encoding="utf-8")
    for word in ("get_context", "TARGET_LOST", "Always Load", "Heimdall", "Loki",
                 "choose_mode", "first-session.md", "user's language"):
        assert word in text

def test_connect_guide_codes_are_documented_in_readme():
    text = CONNECT.read_text(encoding="utf-8")
    readme = (CONNECT.parents[1] / "README.md").read_text(encoding="utf-8")
    for code in ("PAUSED", "LEASE_HELD", "REVIT_BUSY", "AGENT_CONFLICT", "MODE_REQUIRED"):
        assert code in text and code in readme
```

- [ ] **Step 2:** `uv run --directory server pytest tests/unit/test_agents_connect.py -q` → FAIL (file missing).
- [ ] **Step 3:** write `agents/connect.md` in English, in the order of the spec § Batch 1.6: check that the `rift`
  server is there (Claude Code: `/mcp`; otherwise restart Claude, then run NORN-Setup again); `get_context`;
  `TARGET_LOST` → open Revit, *Always Load*, call again once; ask for Heimdall or Loki (one line each, never chosen
  by Claude), `choose_mode`; pointer to `first-session.md`; table of the five codes with what to do; "answer in the
  user's language". Add a line pointing to it in `agents/README.md` and `AGENTS.md`.
- [ ] **Step 4:** test green; `check_private_terms.ps1` green.
- [ ] **Step 5:** commit "Agents: connect guide for a fresh Claude".

### Task 6: Acceptance in Revit — blocked until the maintainer's consent

**Files:** Modify `docs/dev/plans/m8-everything/acceptance/{core,reliability,see,know,modelling,editing_annotation_views,settings_schedules_worksharing_documents}.md`,
`docs/dev/plans/m8-everything/00-status.md`, `docs/dev/plans/field-delivery/01-audit.md`, `docs/dev/plans/family-authoring/05-acceptance.md`.

**List to play: `docs/dev/plans/field-delivery/03-delivery-acceptance.md`** (final review I4): M8 files above,
family acceptance (the two sections added after ADR-050 and R12/R18/R20), Heimdall script policy,
`audit_template(_write)`, and each "to check in acceptance" doubt of `01-audit.md`, R6 first. It is authoritative
for Step 3.

- [ ] **Step 0:** wait for the maintainer to write that they free Revit and designate a project. Ask them to make
  a copy named with `SANDBOX` and to open it (or make it through `save_document_as` with their consent).
- [ ] **Step 1:** `get_context`: active document = the SANDBOX copy, otherwise stop. Mode: asked of the maintainer.
- [ ] **Step 2:** `uv run --directory server rift-mcp selftest --tools` → note each failure as a finding `T-n`.
- [ ] **Step 3:** play `03-delivery-acceptance.md` in order: the points of the listed acceptance files (for
  `settings_schedules_worksharing_documents.md`: schedules and `save_document_as` only), a round trip
  `create_family` → `edit_family` and all of `family-authoring/05-acceptance.md` (sections ADR-050 and
  R12/R18/R20), the script policy, `audit_template` / `audit_template_write` to a temporary folder, then the audit
  doubts (R6 first). Tick each point: passed / failed (`T-n`) / known limitation (written down).
- [ ] **Step 4:** blocker or "to fix" `T-n` go through the Task 4 loop, then the point is replayed.
- [ ] **Step 5:** M8's `00-status.md`: slice 11, what is played; commit "M8 acceptance: field delivery scope".

### Task 7: Merge and delivery build

- [ ] **Step 1:** "top-notch" criterion of the spec checked in `01-audit.md` (no open blocker, acceptance played).
- [ ] **Step 2:** `addin/Directory.Build.props`: `<Version>1.1.0</Version>`; `CHANGELOG.md`: `Unreleased` → `1.1.0 —
  2026-12-<day>`. Commit, push.
- [ ] **Step 3:** merge the PR into `main` (`gh pr merge --merge`), `git checkout main`, `git pull`.
- [ ] **Step 4:** `dotnet build addin/rift.sln -c "Release R26"` and `-c "Release R25"` on a clean `main` → `addin/dist/2026`
  and `2025` with `SHA256SUMS.txt`; `Rift.Addin.dll` carries `1.1.0+<main commit>`.

## Batch 2 — The other plugins ready to ship

### Task 8: Package without installation in the NORN Core bundle tool

**Files:** Modify `NORN_Core/tools/Deploy-NornBundle.ps1`; Modify `NORN_Core/CHANGELOG.md`.

**Interfaces:** Produces `Deploy-NornBundle.ps1 -Manifest <psd1> -RevitVersions <years> -Package -OutDir <dir>`:
writes `<OutDir>\<BundleName>.bundle.zip` (root folder `<BundleName>.bundle`) and
`<OutDir>\<BundleName>.bundle.zip.meta.txt` (`name=<DisplayName>`, `version=<version>`), installs nothing, does not
check Revit, removes no old bundle. Non-zero exit code if tests or build fail.

- [ ] **Step 1:** failing manual test: `pwsh -File tools/Deploy-NornBundle.ps1 -Manifest samples/NornSample/norn.bundle.psd1 -Package -OutDir $env:TEMP\nb`
  → error "unknown parameter -Package".
- [ ] **Step 2:** add `[switch]$Package` and `[string]$OutDir` (mandatory with `-Package`); reuse the bundle
  preparation in a temporary folder, then zip instead of replacing the installed bundle.
- [ ] **Step 3:** rerun the Step 1 command → zip and meta present; `NornSample.bundle` absent from
  `%APPDATA%\Autodesk\ApplicationPlugins` (unchanged).
- [ ] **Step 4:** repository tests (`dotnet test NornCore.sln`) green; commit, push.

### Task 9: Bundle manifests for Edda and Texture, Trace checked

**Files:** Create `NORN_Edda/norn.bundle.psd1`, `NORN_Texture/norn.bundle.psd1` (fields of the Trace model, values
taken from their `scripts/deploy-revit-addin.ps1`: project, tests, binaries, `revit/*.addin`,
`revit/PackageContents.xml`, old bundles).

**Interfaces:** Consumes Task 8. Produces three manifests that Task 11 passes to `Deploy-NornBundle.ps1 -Package`.

- [ ] **Step 1:** for each of the three plugins: `Deploy-NornBundle.ps1 -Manifest <psd1> -RevitVersions 2026 -Package -OutDir $env:TEMP\nb`
  → tests and build green, zip produced.
- [ ] **Step 2:** compare the content of the zip with what the plugin's `deploy-revit-addin.ps1` script places
  (same list of files); a difference = fix the manifest.
- [ ] **Step 3:** commit in each repository "Bundle manifest for NORN-Setup", push. The existing deployment scripts
  stay in place.

## Batch 3 — The NORN-Setup installer

### Task 10: Claude skills ready for an installed machine

**Files:** Modify vault `norn-texture/SKILL.md` and `README.md`, `norn-trace/SKILL.md`.

- [ ] **Step 1:** `norn-texture`: add "On a machine installed by NORN-Setup, run the scripts with
  `%LOCALAPPDATA%\NORN\rift-server\python\python.exe` (pillow, numpy, openpyxl present); without access to the
  shared library, the local fallback applies."
- [ ] **Step 2:** `norn-trace`: check that the procedure depends on no path of the maintainer's machine; otherwise
  write the "installed machine" variant.
- [ ] **Step 3:** `CHANGELOG.md` line of each skill.

### Task 11: `build-installer.ps1` — three add-ins, Python for Texture, skills, field folder

**Files:** Modify `NORN_Forge/05_Source/scripts/build-installer.ps1`.

**Interfaces:**
- Consumes: Task 7 (RIFT dist), Task 8–9 (`-Package`), Task 5 (`agents/connect.md`), Task 10 (skills).
- Produces resources: `NornTrace.bundle.zip`, `NornEdda.bundle.zip`, `NornTexture.bundle.zip` (+ `.meta.txt`);
  `claude.skills.zip` (root: `rift-connect/`, `norn-trace/`, `norn-texture/`, each with a `.norn-setup` file
  containing `version=<stamp>`); server meta with `share_dir=` defaulting to
  `%DOCUMENTS%\NORN\RIFT-Terrain` (`%DOCUMENTS%` token resolved by the exe, Task 12).

- [ ] **Step 1:** parameters `-SkipTrace`, `-SkipEdda`, `-SkipTexture`, `-TraceDir`, `-EddaDir`, `-TextureDir`,
  `-CoreDir`, `-SkillsDir` (default: BIM skills folder of the private vault, read from an environment variable or
  parameter), `-SkipSkills`.
- [ ] **Step 2:** for Trace, Edda, Texture: call `Deploy-NornBundle.ps1 -Package -OutDir $stagingDir`, add zip
  and meta to the resources and to the summary.
- [ ] **Step 3:** after installing the server dependencies: `uv pip install --python $pyExe pillow numpy openpyxl`
  and check `& $pyExe -I -c "import PIL, numpy, openpyxl"`.
- [ ] **Step 4:** skills: copy `norn-trace` and `norn-texture` (without `CHANGELOG.md`), generate `rift-connect/SKILL.md` =
  YAML header (`name: rift-connect`, `description: Connect to RIFT (Revit) on this machine and start a session — use
  when the user asks to connect to RIFT, to Revit, or to work in their Revit model.`) + `agents/connect.md`; one
  `.norn-setup` per skill; zip as `claude.skills.zip`.
- [ ] **Step 5:** default `$RiftShareDir = '%DOCUMENTS%\NORN\RIFT-Terrain'`.
- [ ] **Step 6:** `pwsh -File 05_Source/scripts/build-installer.ps1 -Preview -SkipTests` → preview exe built,
  summary with six add-ins, skills, server.

### Task 12: The exe — field folder and skills

**Files:** Modify `NORN_Forge/05_Source/installer/src/RiftServer.cs`, `Program.cs`; Create
`NORN_Forge/05_Source/installer/src/ClaudeSkills.cs` (added to the `csc` list of `build-installer.ps1`).

**Interfaces:**
- `RiftServer.EnsureShareDir(string metaValue, string cliOverride) : string` (display note): value =
  `cliOverride` otherwise `metaValue`; `%DOCUMENTS%` → `Environment.GetFolderPath(SpecialFolder.MyDocuments)`;
  user variable absent **or** the folder it designates non-existent → creates the folder and sets the variable;
  variable set and folder existing → nothing.
- `ClaudeSkills.Install(string skillsRoot) : List<string>` and `ClaudeSkills.Uninstall(string skillsRoot)`;
  `skillsRoot` = `%USERPROFILE%\.claude\skills`. Install: creates `skillsRoot` if absent; for each skill of the zip,
  if the target folder does not exist → write it; if it exists **with** `.norn-setup` and is not a reparse point →
  replace it; otherwise (junction, link, folder without marker) → touch nothing, line "kept (not installed by
  NORN-Setup)". Uninstall: deletes only the folders with `.norn-setup` that are not reparse points.
- Command line: `/share-dir:"<path>"`, `/no-skills`.

- [ ] **Step 1:** in `UI_PREVIEW` mode (temporary folders), write a `-Preview` scenario that creates in the preview
  `skillsRoot`: `norn-trace` as a junction to a witness folder, `norn-texture` without marker; run the preview exe
  `/silent` → expected: the witness and `norn-texture` unchanged, `rift-connect` written with `.norn-setup`. Then
  `/silent /uninstall` → `rift-connect` removed, witness intact. This scenario is red first.
- [ ] **Step 2:** implement `ClaudeSkills` and call it from the installation and uninstallation of `Program.cs`,
  one line per skill in the card (`Ui.cs`) as for the fonts.
- [ ] **Step 3:** implement `EnsureShareDir` and `/share-dir:`; preview cases: variable absent → folder
  `…\NORN\RIFT-Terrain` created under the preview Documents folder; variable pointing to an existing folder →
  unchanged.
- [ ] **Step 4:** Step 1 scenario green; update `05_Source/installer/README.md` (six add-ins, skills, field folder,
  options); commit, push.

### Task 13: Workstation guide and text for Claude Desktop (English)

**Files:** Create `NORN_Forge/07_Outputs/deliverables/NORN-Setup-Guide.md` (+ PDF generated with the pdf skill,
sober design), `NORN_Forge/07_Outputs/deliverables/RIFT-for-Claude-Desktop.md` (= `agents/connect.md` + a line
"paste this into the instructions of a Claude project").

- [ ] **Step 1:** guide: sections Requirements, Install, First start, Troubleshooting, content of the spec
  § Workstation guide; entirely in English, including headings and captions.
- [ ] **Step 2:** review: no French word left (search for the accents `é è à ç`), no path of the maintainer's
  machine.

### Task 14: Final exe

- [ ] **Step 1:** `pwsh -File 05_Source/scripts/build-installer.ps1` (without `-Preview`) → `NORN-Setup-<date>.exe`,
  summary: FORGE, PRESS, RIFT 1.1.0, TRACE, EDDA, TEXTURE, server, skills, five fonts.
- [ ] **Step 2:** preview `/silent` then `/silent /uninstall` of this exe in `-Preview`: codes 0.
- [ ] **Step 3:** when the maintainer has closed Revit themselves and said so: `NORN-Setup-<date>.exe /silent` on
  their machine → code 0; check that a rerun gives "already there" everywhere and that their skill junctions and
  their `RIFT_SHARE_DIR` are intact.
- [ ] **Step 4:** `00-status.md` of the field-delivery workstream (Create, like the other workstreams): what is done,
  what was not played (clean machine, domains outside usage); RIFT commit.
