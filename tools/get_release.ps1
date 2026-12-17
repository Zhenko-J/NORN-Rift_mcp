# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
<#
.SYNOPSIS
  Gets the built add-in of a RIFT release, checks it against the release's SHA256SUMS.txt and lays it out like addin\dist.
.DESCRIPTION
  A release carries one zip per Revit year (rift-<version>-revit-<year>.zip), one for AutoCAD
  (rift-<version>-autocad-2026.zip) and one SHA256SUMS.txt that lists them (tools\package_release.ps1 writes them,
  .github\workflows\release.yml attaches them). This script reads SHA256SUMS.txt, takes the zips asked for, compares the
  SHA-256 of each with its line, and only then unpacks them:

    <Destination>\<year>\rift.addin, <Destination>\<year>\rift\...      what install.ps1 -Source <Destination> reads
    <Destination>\acad-2026\RIFT.bundle\...                             what tools\dev-deploy-acad.ps1 -Source reads

  One zip that is missing, or whose hash differs, stops everything before anything is unpacked. Nothing is installed
  here: setup.ps1 -FromRelease calls this script, then install.ps1, which checks every unpacked file once more against
  the SHA256SUMS.txt inside the add-in folder.

  The files come from the releases of the repository (-BaseUrl), or from a folder that already holds them (-ReleaseDir:
  a machine without network access, the tests). No .NET SDK and no git are needed.
.PARAMETER Version
  The release to take, for example 1.1.0 (a leading v is accepted). Empty or 'latest': the latest release.
.PARAMETER ReleaseDir
  A folder that holds SHA256SUMS.txt and the zips. Nothing is downloaded and the folder is not changed.
.PARAMETER Destination
  The folder to unpack into (created when missing). A year already unpacked there is refused, never overwritten.
  Not needed with -VerifyOnly.
.PARAMETER Years
  Revit years to take: 2025, 2026, 2027.
.PARAMETER Acad
  Also takes the AutoCAD 2026 bundle.
.PARAMETER VerifyOnly
  Checks the hashes and stops: nothing is unpacked.
.PARAMETER BaseUrl
  Where the releases are served, in the layout of GitHub releases: <BaseUrl>/latest/download/<file> and
  <BaseUrl>/download/v<version>/<file>. Another value serves a fork, a mirror or a test.
.EXAMPLE
  pwsh -NoProfile -File tools/get_release.ps1 -Years 2026 -Destination C:\Temp\rift-stage
  pwsh -NoProfile -File tools/get_release.ps1 -Version 1.1.0 -Years 2025,2026 -Acad -Destination C:\Temp\rift-stage
  pwsh -NoProfile -File tools/get_release.ps1 -ReleaseDir D:\rift-1.1.0 -Years 2026 -VerifyOnly
#>
param(
    [string]$Version,
    [string]$ReleaseDir,
    [string]$Destination,
    # string[]: "pwsh -File get_release.ps1 -Years 2025,2026" passes one string "2025,2026", split below.
    [string[]]$Years,
    [switch]$Acad,
    [switch]$VerifyOnly,
    [string]$BaseUrl = 'https://github.com/Zhenko-J/NORN-Rift_mcp/releases'
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem

$work = $null
function Stop-Release([string]$message) {
    Write-Host "get_release: $message" -ForegroundColor Red
    if ($script:work -and [System.IO.Directory]::Exists($script:work)) { [System.IO.Directory]::Delete($script:work, $true) }
    exit 1
}

# ── what is asked ──────────────────────────────────────────────────────────────────────────
$wanted = @()   # 'revit-2026', 'autocad-2026': the part of the file name after the version
foreach ($y in @($Years | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ } | Sort-Object -Unique)) {
    if ($y -notmatch '^\d{4}$') { Stop-Release "-Years takes four-digit Revit versions, not '$y'." }
    $wanted += "revit-$y"
}
if ($Acad) { $wanted += 'autocad-2026' }
if ($wanted.Count -eq 0) { Stop-Release 'nothing asked: pass -Years (2025, 2026, 2027) and, for the AutoCAD bundle, -Acad.' }
if (-not $VerifyOnly -and -not $Destination) { Stop-Release '-Destination is needed (or -VerifyOnly to check the hashes only).' }

$versionPattern = '^\d+\.\d+\.\d+([-+.][0-9A-Za-z.+-]+)?$'
$asked = ("$Version").Trim() -replace '^[vV]', ''
if ($asked -eq 'latest') { $asked = '' }
if ($asked -and $asked -notmatch $versionPattern) { Stop-Release "'$Version' is not a release version (expected, for example, 1.1.0)." }
$label = if ($asked) { "release $asked" } else { 'the latest release' }
$BaseUrl = $BaseUrl.TrimEnd('/')

# ── where the files come from ──────────────────────────────────────────────────────────────
function Save-Url([string]$url, [string]$path) {
    # .NET only: no cmdlet reads $path as a wildcard pattern (a user folder may hold brackets).
    $client = [System.Net.Http.HttpClient]::new()
    $client.Timeout = [TimeSpan]::FromMinutes(15)
    $client.DefaultRequestHeaders.UserAgent.ParseAdd('rift-setup')
    try {
        $response = $client.GetAsync($url, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        if (-not $response.IsSuccessStatusCode) { return "HTTP $([int]$response.StatusCode)" }
        $file = [System.IO.File]::Create($path)
        # $null =: GetResult() of a Task without a value still writes an object, which would become the return value.
        try { $null = $response.Content.CopyToAsync($file).GetAwaiter().GetResult() } finally { $file.Dispose() }
        return ''
    }
    catch { return $_.Exception.GetBaseException().Message }
    finally { $client.Dispose() }
}

function Get-ReleaseFile([string]$name, [string]$releaseVersion) {
    if ($ReleaseDir) {
        $local = Join-Path $ReleaseDir $name
        if (-not (Test-Path -LiteralPath $local -PathType Leaf)) { Stop-Release "$name is missing from $ReleaseDir." }
        return $local
    }
    $url = if ($releaseVersion) { "$BaseUrl/download/v$releaseVersion/$name" } else { "$BaseUrl/latest/download/$name" }
    $target = Join-Path $script:work $name
    Write-Host "downloading $url"
    $failure = Save-Url $url $target
    if ($failure -eq 'HTTP 404') {
        Stop-Release "$name was not found in $label ($url). A release made before the built add-in was attached carries no file: see $BaseUrl, or build from the clone (setup.ps1 without -FromRelease)."
    }
    if ($failure) {
        Stop-Release "$url could not be downloaded: $failure. Check the network, or download the files of the release by hand and pass -ReleaseDir <folder>."
    }
    return $target
}

if ($ReleaseDir) {
    if (-not (Test-Path -LiteralPath $ReleaseDir -PathType Container)) { Stop-Release "the release folder $ReleaseDir does not exist." }
    $ReleaseDir = (Resolve-Path -LiteralPath $ReleaseDir).Path
}
else {
    $work = Join-Path ([System.IO.Path]::GetTempPath()) ('rift-release-' + [guid]::NewGuid().ToString('N'))
    [void][System.IO.Directory]::CreateDirectory($work)
}

# ── SHA256SUMS.txt: the list of the release ────────────────────────────────────────────────
$sums = @{}
foreach ($line in Get-Content -LiteralPath (Get-ReleaseFile 'SHA256SUMS.txt' $asked)) {
    if (-not $line.Trim()) { continue }
    # "<sha256 hex>  <file name>", the format tools\write_sha256sums.ps1 writes and `sha256sum -c` reads.
    if ($line -notmatch '^([0-9a-fA-F]{64})\s[\s\*](\S.*)$') { Stop-Release "SHA256SUMS.txt of $label has a line that is not '<sha256>  <file>': $line" }
    $name = $Matches[2].Trim()
    if ($name -match '[\\/:]' -or $name -eq '..') { Stop-Release "SHA256SUMS.txt of $label names a path, not a file of the release: $name" }
    $sums[$name] = $Matches[1].ToLowerInvariant()
}

$assets = @()
foreach ($kind in $wanted) {
    $what = if ($kind -like 'revit-*') { "Revit $($kind.Substring(6))" } else { 'AutoCAD 2026' }
    $suffix = '-' + $kind + '.zip'
    if ($asked) { $found = @($sums.Keys | Where-Object { $_ -eq "rift-$asked$suffix" }) }
    else { $found = @($sums.Keys | Where-Object { $_.StartsWith('rift-') -and $_.EndsWith($suffix) }) }
    if ($found.Count -ne 1) {
        $listed = (@($sums.Keys | Sort-Object) -join ', ')
        Stop-Release "$label has no add-in for $what (expected one file rift-<version>$suffix; SHA256SUMS.txt lists: $listed)."
    }
    $found = [string]$found[0]
    $fileVersion = $found.Substring(5, $found.Length - 5 - $suffix.Length)
    if ($fileVersion -notmatch $versionPattern) { Stop-Release "the file name $found carries no release version." }
    $assets += [pscustomobject]@{ Kind = $kind; What = $what; Name = $found; Version = $fileVersion; Sha256 = $sums[$found]; Path = $null }
}
$versions = @($assets | ForEach-Object { $_.Version } | Sort-Object -Unique)
if ($versions.Count -ne 1) { Stop-Release "the files of $label carry several versions ($($versions -join ', ')): one release, one version." }
$releaseVersion = [string]$versions[0]

# ── every zip is checked before any is unpacked ────────────────────────────────────────────
$problems = @()
foreach ($asset in $assets) {
    $asset.Path = Get-ReleaseFile $asset.Name $releaseVersion
    $actual = (Get-FileHash -LiteralPath $asset.Path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $asset.Sha256) {
        $problems += "SHA-256 mismatch for $($asset.Name): SHA256SUMS.txt says $($asset.Sha256), the file has $actual."
    }
}
if ($problems.Count -gt 0) {
    $problems | ForEach-Object { Write-Host "get_release: $_" -ForegroundColor Red }
    Stop-Release "release $releaseVersion did not pass the hash check: the download is incomplete or a file was changed. Nothing was unpacked and nothing was installed. Run again; if it happens again, do not install these files and open an issue."
}
$summary = "release $releaseVersion, " + (@($assets | ForEach-Object { $_.What }) -join ', ') + ': SHA-256 verified'
if ($VerifyOnly) {
    if ($work) { [System.IO.Directory]::Delete($work, $true) }
    Write-Host "$summary (nothing unpacked)"
    exit 0
}

# ── unpack, in the layout of addin\dist ────────────────────────────────────────────────────
$Destination = [System.IO.Path]::GetFullPath($Destination)
$targets = @{}
foreach ($asset in $assets) {
    $folder = if ($asset.Kind -like 'revit-*') { $asset.Kind.Substring(6) } else { 'acad-2026' }
    $target = Join-Path $Destination $folder
    if ((Test-Path -LiteralPath $target) -and @(Get-ChildItem -LiteralPath $target -Force).Count -gt 0) {
        Stop-Release "$target already holds files: nothing is overwritten. Pass an empty -Destination."
    }
    $targets[$asset.Kind] = $target
}
foreach ($asset in $assets) {
    $target = $targets[$asset.Kind]
    [void][System.IO.Directory]::CreateDirectory($target)
    # ExtractToDirectory refuses an entry that would land outside $target.
    try { [System.IO.Compression.ZipFile]::ExtractToDirectory($asset.Path, $target) }
    catch { Stop-Release "$($asset.Name) could not be unpacked into $($target): $($_.Exception.GetBaseException().Message)" }
    $marker = if ($asset.Kind -like 'revit-*') { 'rift.addin' } else { 'RIFT.bundle\PackageContents.xml' }
    if (-not (Test-Path -LiteralPath (Join-Path $target $marker) -PathType Leaf)) {
        Stop-Release "$($asset.Name) does not hold $($marker): it is not the add-in for $($asset.What)."
    }
}
if ($work) { [System.IO.Directory]::Delete($work, $true) }
Write-Host "$summary, unpacked in $Destination"
exit 0
