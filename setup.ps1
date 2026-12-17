# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
<#
.SYNOPSIS
  Installs RIFT in one command: builds and installs the Revit add-in, sets up the MCP server, registers it in Claude Code.
.DESCRIPTION
  Runs from a clone of the repository, in PowerShell 7, with Revit closed. Every step uses the repository's own tools
  (dotnet, install.ps1, uv, rift-mcp) and stops at the first failure with the reason and what to do. Nothing needs
  administrator rights: the add-in goes to %APPDATA%\Autodesk\Revit\Addins\<year>\, the server stays in server\.venv.
  Safe to run again: it rebuilds, reinstalls and re-registers.

  When AutoCAD 2026 is installed, step 3 also deploys the AutoCAD bundle (ADR-038) to
  %APPDATA%\Autodesk\ApplicationPlugins\RIFT.bundle, from the same build; AutoCAD must then be closed too.

  Steps: 1 checks, 2 build the add-in, 3 install the add-in (Revit, and AutoCAD when present), 4 set up the server,
  5 register in Claude Code, 6 verify, 7 next steps.

  With -FromRelease, step 2 does not build: it takes the built add-in of a release (one zip per Revit year, one for
  AutoCAD), checks each zip against the release's SHA256SUMS.txt (tools\get_release.ps1) and step 3 installs it as it
  installs a local build. The .NET SDK is then not needed.
.PARAMETER FromRelease
  Installs the add-in built by a release instead of building it: -FromRelease takes the latest release,
  -FromRelease 1.1.0 that version. A zip whose SHA-256 differs from SHA256SUMS.txt stops the installation.
.PARAMETER ReleaseVersion
  The version that follows -FromRelease (1.1.0 or v1.1.0). Not meant to be named: write -FromRelease 1.1.0.
.PARAMETER ReleaseDir
  A folder that already holds the files of a release (the zips and SHA256SUMS.txt), for a machine without network
  access: nothing is downloaded. Implies -FromRelease; with -CheckOnly the hashes are checked and nothing is unpacked.
.PARAMETER Year
  Revit version(s) to install for: 2025, 2026, 2027 (the years of RiftRevitYears in addin\Directory.Build.props). Default:
  every one of them installed on this machine. Each year is built in its own configuration ("Release R25", "Release R26",
  "Release R27") and installed in its own Addins folder. Revit 2024 and earlier are not supported (.NET Framework 4.8).
  Revit 2027 runs on .NET 10: building for it needs the .NET 10 SDK.
.PARAMETER Scope
  Claude Code registration scope: user (default, every project), local (this folder, you only) or project (.mcp.json).
.PARAMETER CheckOnly
  Runs the checks of step 1 and stops. Changes nothing.
.PARAMETER SkipAddin
  Does not build or install the add-in (server only; Revit may stay open).
.PARAMETER SkipAcad
  Does not deploy the AutoCAD bundle, even when AutoCAD 2026 is installed (AutoCAD may stay open).
.PARAMETER SkipServer
  Does not set up nor register the server (add-in only).
.PARAMETER NoRegister
  Sets up the server but does not run `claude mcp add`; prints the configuration block for any MCP client instead.
.PARAMETER WithPermissions
  Also merges RIFT's permission rules into the Claude Code settings of the same scope (reads allowed, scripts and
  writes asked first). A backup of the settings file is written first; other rules are kept.
.PARAMETER PermissionProfile
  With -WithPermissions: 'ask' (default) asks in Claude Code before scripts and writes; 'loki' asks
  only before deleting, purging, closing, synchronising and worksharing; 'session' asks nothing in Claude
  Code and relies on the working mode of the session (Loki by default, Heimdall on request, ADR-054): nothing is asked
  in Revit.
.PARAMETER DefaultMode
  Writes the working mode a session starts in (the default_mode key of the add-in's config.json, ADR-054): 'loki'
  (what RIFT uses when the key is absent: minimum guards), 'heimdall' (dry run first, your agreement before deleting)
  or 'ask' (no mode until you choose in the chat). Without this option the key is left as it is.
.EXAMPLE
  pwsh -File setup.ps1
  pwsh -File setup.ps1 -CheckOnly
  pwsh -File setup.ps1 -Year 2025,2026
  pwsh -File setup.ps1 -Scope local
  pwsh -File setup.ps1 -SkipAddin -NoRegister
  pwsh -File setup.ps1 -SkipAcad
  pwsh -File setup.ps1 -WithPermissions -PermissionProfile session
  pwsh -File setup.ps1 -DefaultMode heimdall
  pwsh -File setup.ps1 -FromRelease
  pwsh -File setup.ps1 -FromRelease 1.1.0 -Year 2026
  pwsh -File setup.ps1 -ReleaseDir D:\rift-1.1.0 -CheckOnly
#>
[CmdletBinding()]
param(
    # -FromRelease alone is the latest release; a version may follow it. PowerShell has no parameter with an optional
    # value, so the version is the one positional argument of the script: every other value is given by name.
    [switch]$FromRelease,
    [Parameter(Position = 0)][string]$ReleaseVersion,
    [string]$ReleaseDir,
    # string[]: "pwsh -File setup.ps1 -Year 2025,2026" passes one string "2025,2026", split below.
    [string[]]$Year,
    [ValidateSet('user', 'local', 'project')][string]$Scope = 'user',
    [switch]$CheckOnly,
    [switch]$SkipAddin,
    [switch]$SkipAcad,
    [switch]$SkipServer,
    [switch]$NoRegister,
    [switch]$WithPermissions,
    [ValidateSet('ask', 'loki', 'session')][string]$PermissionProfile = 'ask',
    [ValidateSet('loki', 'heimdall', 'ask')][string]$DefaultMode
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$server = Join-Path $root 'server'
$solution = Join-Path $root 'addin\rift.sln'

# The years RIFT builds for: <RiftRevitYears> of addin\Directory.Build.props (one source for the build, this script and the tests).
function Get-SupportedYears {
    $props = Join-Path $root 'addin\Directory.Build.props'
    $m = [regex]::Match([System.IO.File]::ReadAllText($props), '<RiftRevitYears>([^<]+)</RiftRevitYears>')
    if (-not $m.Success) { throw "RiftRevitYears not found in $props" }
    return @($m.Groups[1].Value.Split(';') | Where-Object { $_.Trim() } | ForEach-Object { [int]$_.Trim() })
}
function Get-InstalledRevitYears {
    $found = @()
    foreach ($key in Get-ChildItem 'HKLM:\SOFTWARE\Autodesk\Revit' -ErrorAction SilentlyContinue) {
        if ($key.PSChildName -match '^\d{4}$') { $found += [int]$key.PSChildName }
    }
    return @($found | Sort-Object -Unique)
}
function Get-Configuration([int]$y) { return 'Release R' + ($y % 100).ToString('00') }
# .NET SDK needed by a year: Revit 2025-2026 run on .NET 8, Revit 2027 on .NET 10 (addin\Directory.Build.props).
function Get-NeededSdk([int]$y) { if ($y -ge 2027) { return [version]'10.0.100' } else { return [version]'8.0.400' } }

# AutoCAD 2026 is release R25.1 (ADR-038); the bundle is built by every "Release R2x" configuration.
$acadKey = 'HKLM:\SOFTWARE\Autodesk\AutoCAD\R25.1'
$acadBundle = Join-Path $env:APPDATA 'Autodesk\ApplicationPlugins\RIFT.bundle'
$withAcad = (-not $SkipAddin) -and (-not $SkipAcad) -and (Test-Path -LiteralPath $acadKey)

$supportedYears = Get-SupportedYears
if ($Year) {
    $asked = @($Year | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ } | ForEach-Object {
            if ($_ -notmatch '^\d{4}$') { Write-Host "    !!  -Year takes four-digit Revit versions, not '$_'." -ForegroundColor Red; exit 1 }
            [int]$_ })
}
else {
    $asked = @(Get-InstalledRevitYears | Where-Object { $supportedYears -contains $_ })
}
# From here on $Year is a sorted list of int (the [string[]] parameter variable is replaced by an untyped one).
Remove-Variable -Name Year
$Year = @($asked | Sort-Object -Unique)
$buildYears = @($Year | Where-Object { $supportedYears -contains $_ })

# The add-in comes from a release (-FromRelease, or -ReleaseDir alone) instead of a local build.
$useRelease = $FromRelease -or [bool]$ReleaseDir
$wantedRelease = ("$ReleaseVersion").Trim() -replace '^[vV]', ''
if ($wantedRelease -eq 'latest') { $wantedRelease = '' }
$releaseLabel = if ($ReleaseDir) { "the release files in $ReleaseDir" } elseif ($wantedRelease) { "release $wantedRelease" } else { 'the latest release' }
$getRelease = Join-Path $root 'tools\get_release.ps1'
$releaseStage = $null   # temporary folder the release is unpacked into (step 2), removed after step 3
function Get-ReleaseArguments {
    # The arguments of tools\get_release.ps1 that say what to take: the years, the AutoCAD bundle, the release.
    $list = @('-NoProfile', '-File', $getRelease, '-Years', ($buildYears -join ','))
    if ($withAcad) { $list += '-Acad' }
    if ($wantedRelease) { $list += @('-Version', $wantedRelease) }
    if ($ReleaseDir) { $list += @('-ReleaseDir', $ReleaseDir) }
    return , $list
}
function Remove-ReleaseStage {
    if ($script:releaseStage -and (Test-Path -LiteralPath $script:releaseStage)) {
        Remove-Item -LiteralPath $script:releaseStage -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Write-Step([string]$n, [string]$text) { Write-Host ''; Write-Host "[$n] $text" -ForegroundColor Cyan }
function Write-Ok([string]$text) { Write-Host "    ok  $text" -ForegroundColor Green }
function Write-Note([string]$text) { Write-Host "    --  $text" -ForegroundColor DarkGray }
function Stop-Setup([string]$problem, [string]$fix) {
    Remove-ReleaseStage
    Write-Host "    !!  $problem" -ForegroundColor Red
    if ($fix) { Write-Host "        fix: $fix" -ForegroundColor Yellow }
    Write-Host ''
    Write-Host 'RIFT setup stopped. Nothing after this step was done.' -ForegroundColor Red
    exit 1
}

# ── 1. checks ──────────────────────────────────────────────────────────────────────────────
Write-Step '1/7' 'Checks'
$problems = @()

if (-not $IsWindows) { $problems += , @('RIFT runs on Windows only (named pipes, Windows ACLs).', 'Use a Windows 11 machine with Revit.') }
else { Write-Ok 'Windows' }

if ($PSVersionTable.PSVersion.Major -lt 7) { $problems += , @("PowerShell $($PSVersionTable.PSVersion) found; PowerShell 7 is needed.", 'winget install Microsoft.PowerShell, then run: pwsh -File setup.ps1') }
else { Write-Ok "PowerShell $($PSVersionTable.PSVersion)" }

if ($Year.Count -eq 0) {
    $problems += , @("No supported Revit version is installed on this machine (RIFT builds for Revit $($supportedYears -join ', ')).", 'Install one of them, or pass -Year for the version you have.')
}
foreach ($y in $Year) {
    if ($y -lt 2025) { $problems += , @("Revit $y is not supported: Revit 2024 and earlier run on .NET Framework 4.8, and RIFT needs .NET 8 (an isolated AssemblyLoadContext, ADR-021).", "Use Revit $($supportedYears -join ', ').") }
    elseif ($supportedYears -notcontains $y) { $problems += , @("Revit $y has no build configuration yet (supported: $($supportedYears -join ', ')).", 'Pass -Year with a supported version, or open an issue for another year.') }
    else {
        $revitKey = "HKLM:\SOFTWARE\Autodesk\Revit\$y"
        if (-not (Test-Path -LiteralPath $revitKey)) { $problems += , @("Revit $y is not installed on this machine (registry key $revitKey missing).", "Install Autodesk Revit $y, or pass -Year for the version you have.") }
        else { Write-Ok "Revit $y installed ($(Get-Configuration $y))" }
    }
}

$releaseAsked = $true   # false when the release arguments themselves are wrong
if ($ReleaseVersion -and -not $useRelease) {
    $releaseAsked = $false
    $problems += , @("Unexpected argument '$ReleaseVersion': the only value setup.ps1 takes without a name is the version that follows -FromRelease.", 'Give Revit years with -Year 2026, a release with -FromRelease 1.1.0.')
}
elseif ($wantedRelease -and $wantedRelease -notmatch '^\d+\.\d+\.\d+([-+.][0-9A-Za-z.+-]+)?$') {
    $releaseAsked = $false
    $problems += , @("'$ReleaseVersion' is not a release version.", 'Write -FromRelease 1.1.0, or -FromRelease alone for the latest release.')
}

if (-not $SkipAddin -and $buildYears.Count -gt 0) {
    if ($useRelease -and $releaseAsked) {
        # No build, so no .NET SDK. A folder given with -ReleaseDir is checked now (hashes only, nothing unpacked);
        # a release to download is checked in step 2, so that the checks need no network.
        if (-not (Test-Path -LiteralPath $getRelease)) {
            $problems += , @('tools\get_release.ps1 not found next to setup.ps1.', 'Run setup.ps1 from a complete clone of the repository.')
        }
        elseif ($ReleaseDir) {
            $releaseArguments = Get-ReleaseArguments
            $checked = @(& pwsh @releaseArguments -VerifyOnly 2>&1 | ForEach-Object { "$_" })
            if ($LASTEXITCODE -ne 0) {
                $problems += , @(($checked -join ' '), "$ReleaseDir must hold SHA256SUMS.txt and the zips of one release, unchanged (rift-<version>-revit-<year>.zip, rift-<version>-autocad-2026.zip); or use -FromRelease to download them.")
            }
            else { Write-Ok "$($checked[-1]): no .NET SDK needed" }
        }
        else { Write-Note "add-in: taken from $releaseLabel in step 2 (downloaded, then checked against its SHA256SUMS.txt); no .NET SDK needed" }
    }
    elseif (-not $useRelease) {
        # addin\global.json rolls forward to the newest SDK installed: that one builds every year, so it must be new enough for the newest year asked.
        $needed = ($buildYears | ForEach-Object { Get-NeededSdk $_ } | Sort-Object | Select-Object -Last 1)
        $dotnet = Get-Command dotnet -ErrorAction SilentlyContinue
        $newest = $null
        if ($dotnet) {
            foreach ($line in (& dotnet --list-sdks 2>$null)) {
                if ($line -match '^(\d+)\.(\d+)\.(\d+)') {
                    $v = [version]::new([int]$Matches[1], [int]$Matches[2], [int]$Matches[3])
                    if (-not $newest -or $v -gt $newest) { $newest = $v }
                }
            }
        }
        if (-not $newest -or $newest -lt $needed) {
            $winget = if ($needed.Major -ge 10) { 'winget install Microsoft.DotNet.SDK.10' } else { 'winget install Microsoft.DotNet.SDK.8' }
            $problems += , @(".NET SDK $needed or later not found (needed to build the add-in for Revit $($Year -join ', ')).", "$winget; or install the add-in built by a release, which needs no SDK: setup.ps1 -FromRelease")
        }
        else { Write-Ok ".NET SDK $newest (Revit $($Year -join ', ') needs $needed or later)" }
    }

    if (Get-Process -Name 'Revit' -ErrorAction SilentlyContinue) {
        $problems += , @('Revit is running: the add-in cannot be installed while Revit holds its files.', 'Save your work, close Revit, then run setup.ps1 again (or use -SkipAddin to set up the server only).')
    }
    else { Write-Ok 'Revit is closed' }

    if ($withAcad) {
        if (Get-Process -Name 'acad' -ErrorAction SilentlyContinue) {
            $problems += , @('AutoCAD is running: the AutoCAD bundle cannot be deployed while AutoCAD holds its files.', 'Save your work, close AutoCAD, then run setup.ps1 again (or use -SkipAcad to leave the AutoCAD bundle as it is).')
        }
        else { Write-Ok 'AutoCAD 2026 installed and closed (the AutoCAD bundle is deployed too)' }
    }
    elseif ($SkipAcad) { Write-Note 'AutoCAD bundle: skipped (-SkipAcad)' }
    else { Write-Note 'AutoCAD 2026 not installed: no AutoCAD bundle' }
}

if (-not $SkipServer) {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { $problems += , @('uv not found (it installs Python 3.13 and the server dependencies).', 'winget install astral-sh.uv, then open a new terminal') }
    else { Write-Ok "uv $((& uv --version) -replace '^uv\s+', '')" }

    if (-not $NoRegister) {
        if (Get-Command claude -ErrorAction SilentlyContinue) { Write-Ok 'Claude Code CLI (claude) found' }
        else { Write-Note 'Claude Code CLI (claude) not found: step 5 will print a configuration block for your MCP client instead' }
    }
}

if ($problems.Count -gt 0) {
    foreach ($p in $problems) {
        Write-Host "    !!  $($p[0])" -ForegroundColor Red
        Write-Host "        fix: $($p[1])" -ForegroundColor Yellow
    }
    Write-Host ''
    Write-Host "RIFT setup stopped at the checks: $($problems.Count) problem(s). Nothing was changed." -ForegroundColor Red
    exit 1
}
if ($CheckOnly) {
    Write-Host ''
    Write-Host 'All checks passed (-CheckOnly: nothing was changed).' -ForegroundColor Green
    exit 0
}

# ── 2. build the add-in ────────────────────────────────────────────────────────────────────
if ($SkipAddin) {
    Write-Step '2/7' 'Build the add-in: skipped (-SkipAddin)'
    Write-Step '3/7' 'Install the add-in: skipped (-SkipAddin)'
}
else {
    # What install.ps1 and tools\dev-deploy-acad.ps1 read: addin\dist of the local build, or the unpacked release.
    $installArguments = @{ Years = $Year }
    $acadArguments = @('-Target', $acadBundle)
    if ($useRelease) {
        Write-Step '2/7' "Get the add-in from $releaseLabel (Revit $($Year -join ', '))"
        $releaseStage = Join-Path ([System.IO.Path]::GetTempPath()) ('rift-setup-' + [guid]::NewGuid().ToString('N'))
        $releaseArguments = Get-ReleaseArguments
        & pwsh @releaseArguments -Destination $releaseStage
        if ($LASTEXITCODE -ne 0) { Stop-Setup 'the add-in could not be taken from the release; nothing was installed.' 'Read the message above. A hash mismatch means a damaged or changed file: run setup.ps1 again, and do not install the files if it happens twice.' }
        Write-Ok 'every zip matches SHA256SUMS.txt of the release'
        $installArguments['Source'] = $releaseStage
        $acadArguments += @('-Source', (Join-Path $releaseStage 'acad-2026\RIFT.bundle'))
    }
    else {
        Write-Step '2/7' "Build the add-in (Revit $($Year -join ', '))"
        foreach ($y in $Year) {
            $configuration = Get-Configuration $y
            & dotnet build $solution -c $configuration --nologo -v quiet
            if ($LASTEXITCODE -ne 0) { Stop-Setup "the add-in did not build for Revit $y ($configuration)." 'Read the errors above; check the .NET SDK with: dotnet --list-sdks' }
            Write-Ok "staged in addin\dist\$y\"
        }
    }

    # ── 3. install the add-in ──────────────────────────────────────────────────────────────
    Write-Step '3/7' "Install the add-in for Revit $($Year -join ', ')"
    try {
        & (Join-Path $root 'install.ps1') @installArguments
    }
    catch {
        Stop-Setup ("install.ps1 failed: " + $_.Exception.Message) 'Close Revit and run setup.ps1 again; see INSTALL.md, section Troubleshooting.'
    }
    foreach ($y in $Year) { Write-Ok "files in $env:APPDATA\Autodesk\Revit\Addins\$y\" }

    if ($withAcad) {
        & pwsh -NoProfile -File (Join-Path $root 'tools\dev-deploy-acad.ps1') @acadArguments
        if ($LASTEXITCODE -ne 0) { Stop-Setup 'the AutoCAD bundle could not be deployed.' 'Read the message above; close AutoCAD if it is open, or run setup.ps1 again with -SkipAcad.' }
        Write-Ok "AutoCAD bundle in $acadBundle\"
    }
    # The unpacked release was a temporary copy: the installed files are in the folders above.
    Remove-ReleaseStage
}

# ── 4. server ──────────────────────────────────────────────────────────────────────────────
if ($SkipServer) {
    Write-Step '4/7' 'Set up the server: skipped (-SkipServer)'
    Write-Step '5/7' 'Register in Claude Code: skipped (-SkipServer)'
}
else {
    Write-Step '4/7' 'Set up the server (uv sync)'
    & uv sync --directory $server --quiet
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'uv sync failed.' 'Check your network connection (uv downloads Python 3.13 and the dependencies once), then run setup.ps1 again.' }
    Write-Ok 'server\.venv ready'

    # ── 5. register ────────────────────────────────────────────────────────────────────────
    if ($NoRegister -or -not (Get-Command claude -ErrorAction SilentlyContinue)) {
        Write-Step '5/7' 'Register: configuration block for your MCP client'
        & uv run --directory $server --quiet rift-mcp install claude --scope $Scope --print
        Write-Note 'paste the "mcpServers" block above into your MCP client configuration'
    }
    else {
        Write-Step '5/7' "Register in Claude Code (scope: $Scope)"
        & uv run --directory $server --quiet rift-mcp install claude --scope $Scope
        if ($LASTEXITCODE -ne 0) {
            Stop-Setup 'claude mcp add failed.' "If a server named rift is already registered, remove it first: claude mcp remove rift --scope $Scope; then run setup.ps1 again."
        }
        Write-Ok 'registered as "rift"'
    }
    if ($WithPermissions) {
        Write-Note "merging the permission rules into the Claude Code settings ($Scope scope, profile $PermissionProfile)"
        & uv run --directory $server --quiet rift-mcp permissions --install --scope $Scope --profile $PermissionProfile
        if ($LASTEXITCODE -ne 0) { Stop-Setup 'the permission rules could not be merged.' 'Read the message above; the settings file was left as it was.' }
        Write-Ok 'permission rules merged (a backup of the previous settings file was kept)'
    }
    if ($DefaultMode) {
        & uv run --directory $server --quiet rift-mcp default-mode $DefaultMode
        if ($LASTEXITCODE -ne 0) { Stop-Setup 'the default working mode could not be written.' 'Read the message above; config.json was left as it was.' }
        Write-Ok "sessions start in the working mode: $DefaultMode"
    }
}

# ── 6. verify ──────────────────────────────────────────────────────────────────────────────
Write-Step '6/7' 'Verify'
if (-not $SkipAddin) {
    foreach ($y in $Year) {
        $manifest = Join-Path $env:APPDATA "Autodesk\Revit\Addins\$y\rift.addin"
        if (Test-Path -LiteralPath $manifest) { Write-Ok "add-in manifest present ($manifest)" }
        else { Stop-Setup "the add-in manifest is missing after installation for Revit $y." "Run: pwsh -File install.ps1 -Years $y and read its message." }
    }
    if ($withAcad) {
        $package = Join-Path $acadBundle 'PackageContents.xml'
        if (Test-Path -LiteralPath $package) { Write-Ok "AutoCAD bundle present ($package)" }
        else { Stop-Setup 'the AutoCAD bundle is missing after deployment.' 'Run: pwsh -File tools\dev-deploy-acad.ps1 and read its message.' }
    }
}
if (-not $SkipServer) {
    & uv run --directory $server --quiet rift-mcp tools --check *> $null
    if ($LASTEXITCODE -eq 0) { Write-Ok 'server starts and its tool catalogue is consistent' }
    else { Stop-Setup 'the server does not start correctly.' 'Run: uv run --directory server rift-mcp tools --check and read the error.' }
}

# ── 7. next steps ──────────────────────────────────────────────────────────────────────────
Write-Step '7/7' 'Next steps'
Write-Host '    1. Start Revit. The add-in is not code-signed yet: answer "Always Load" once.'
Write-Host '    2. In the NORN tab (RIFT creates it), RIFT panel: hover "server on" and "status", click "status".'
if ($WithPermissions -and $PermissionProfile -eq 'session') {
    Write-Host '    3. Permission rules are in place (profile session): Claude Code asks nothing for RIFT tools and nothing is'
    Write-Host '       asked in Revit; the working mode of the session (next point) is the guard.'
}
elseif ($WithPermissions) {
    Write-Host '    3. Permission rules are in place: reads run freely, scripts and writes ask first.'
}
else {
    Write-Host '    3. Recommended: install the permission rules so that reads run freely and every script or write asks first:'
    Write-Host '         uv run --directory server rift-mcp permissions --install'
    Write-Host '       (or run setup.ps1 again with -WithPermissions). rift-mcp doctor tells whether they are in place.'
}
# The working mode a session starts in (ADR-054). Only what this run wrote is known here; -DefaultMode is written by step 5.
$writtenMode = if ($SkipServer) { '' } else { "$DefaultMode" }
if ($writtenMode -eq 'heimdall') {
    Write-Host '    4. A session starts in Heimdall (-DefaultMode heimdall): every change is dry-run first, and RIFT asks before'
    Write-Host '       deleting, closing or synchronising. Say "Loki" in the chat, or click the mode button of the RIFT panel, for'
    Write-Host '       minimum guards.'
}
elseif ($writtenMode -eq 'ask') {
    Write-Host '    4. A session starts without a working mode (-DefaultMode ask): the assistant asks you, Heimdall or Loki,'
    Write-Host '       before the first change. The mode button of the RIFT panel switches it too.'
}
else {
    Write-Host '    4. A session starts in Loki unless you set another default: minimum guards, changes are kept at once. For'
    Write-Host '       guard rails (dry run first, your agreement before deleting), say "Heimdall" in the chat or click the mode'
    Write-Host '       button of the RIFT panel; setup.ps1 -DefaultMode heimdall (or ask) changes the mode sessions start in.'
}
Write-Host '    5. In your MCP client, ask: "Use rift: get_context". Then read INSTALL.md, section "First session".'
if ($withAcad) {
    Write-Host '    6. AutoCAD: start AutoCAD 2026, open a drawing and type RIFTSTATUS.'
}
Write-Host ''
Write-Host 'RIFT is installed.' -ForegroundColor Green
