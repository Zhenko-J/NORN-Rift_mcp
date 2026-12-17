# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
<#
.SYNOPSIS
  Packs the staged add-in into the files of a release: one zip per Revit year, one for AutoCAD, one SHA256SUMS.txt.
.DESCRIPTION
  Reads a folder laid out like addin\dist (what the "Release R2x" builds stage, what CI uploads as run artifacts):

    <Dist>\<year>\rift.addin, <Dist>\<year>\rift\...    →  rift-<version>-revit-<year>.zip   (rift.addin and rift\ at its root)
    <Dist>\acad-2026\RIFT.bundle\...                    →  rift-<version>-autocad-2026.zip  (RIFT.bundle\ at its root)

  Each staged folder is first checked against its own SHA256SUMS.txt (tools\verify_sha256sums.ps1), so a year whose
  files were lost or changed on the way is never packed. SHA256SUMS.txt of the release then lists every zip
  (tools\write_sha256sums.ps1). tools\get_release.ps1 reads these names: change them in both scripts.

  A zip unpacks by hand as well: the Revit one into %APPDATA%\Autodesk\Revit\Addins\<year>\, the AutoCAD one into
  %APPDATA%\Autodesk\ApplicationPlugins\.
.PARAMETER Version
  The version of the release, as in addin\Directory.Build.props (1.1.0; a leading v is accepted).
.PARAMETER Dist
  The staged builds (default addin\dist).
.PARAMETER Out
  The folder the release files are written to. It must be empty or missing: nothing is overwritten.
.PARAMETER Years
  Revit years to pack (default: every year of RiftRevitYears in addin\Directory.Build.props; a missing year fails).
.EXAMPLE
  pwsh -NoProfile -File tools/package_release.ps1 -Version 1.1.0 -Out C:\Temp\rift-release
#>
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$Dist = (Join-Path (Split-Path -Parent $PSScriptRoot) 'addin\dist'),
    [Parameter(Mandatory = $true)][string]$Out,
    # string[]: "pwsh -File package_release.ps1 -Years 2025,2026" passes one string "2025,2026", split below.
    [string[]]$Years
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Stop-Package([string]$message) { Write-Host "package_release: $message" -ForegroundColor Red; exit 1 }

$release = $Version.Trim() -replace '^[vV]', ''
if ($release -notmatch '^\d+\.\d+\.\d+([-+.][0-9A-Za-z.+-]+)?$') { Stop-Package "'$Version' is not a release version (expected, for example, 1.1.0)." }

if ($Years) {
    $packYears = @($Years | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ } | Sort-Object -Unique)
}
else {
    $props = Join-Path (Split-Path -Parent $PSScriptRoot) 'addin\Directory.Build.props'
    $m = [regex]::Match([System.IO.File]::ReadAllText($props), '<RiftRevitYears>([^<]+)</RiftRevitYears>')
    if (-not $m.Success) { Stop-Package "RiftRevitYears not found in $props" }
    $packYears = @($m.Groups[1].Value.Split(';') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}
foreach ($y in $packYears) { if ($y -notmatch '^\d{4}$') { Stop-Package "-Years takes four-digit Revit versions, not '$y'." } }
if ($packYears.Count -eq 0) { Stop-Package 'no Revit year to pack.' }

if (-not (Test-Path -LiteralPath $Dist -PathType Container)) { Stop-Package "the staged builds folder $Dist does not exist." }
$Dist = (Resolve-Path -LiteralPath $Dist).Path
$Out = [System.IO.Path]::GetFullPath($Out)
if ((Test-Path -LiteralPath $Out) -and @(Get-ChildItem -LiteralPath $Out -Force).Count -gt 0) {
    Stop-Package "$Out already holds files: nothing is overwritten. Pass an empty folder."
}

$verify = Join-Path $PSScriptRoot 'verify_sha256sums.ps1'
# Source folder, the folder whose SHA256SUMS.txt proves it, the file that must be there, the name of the zip.
$packs = @()
foreach ($y in $packYears) {
    $packs += [pscustomobject]@{ What = "Revit $y"; Source = (Join-Path $Dist $y); Sums = (Join-Path $Dist "$y\rift"); Marker = 'rift.addin'; Zip = "rift-$release-revit-$y.zip" }
}
$packs += [pscustomobject]@{ What = 'AutoCAD 2026'; Source = (Join-Path $Dist 'acad-2026'); Sums = (Join-Path $Dist 'acad-2026\RIFT.bundle\Contents\rift'); Marker = 'RIFT.bundle\PackageContents.xml'; Zip = "rift-$release-autocad-2026.zip" }

# Every staged folder is checked before anything is written.
foreach ($pack in $packs) {
    if (-not (Test-Path -LiteralPath (Join-Path $pack.Source $pack.Marker) -PathType Leaf)) {
        Stop-Package "no staged build for $($pack.What) in $($pack.Source) ($($pack.Marker) missing). Build every year first: dotnet build addin/rift.sln -c `"Release R26`" (R25, R27)."
    }
    & pwsh -NoProfile -File $verify -Folder $pack.Sums
    if ($LASTEXITCODE -ne 0) { Stop-Package "the staged build for $($pack.What) does not match its SHA256SUMS.txt; nothing was packed." }
}

[void][System.IO.Directory]::CreateDirectory($Out)
foreach ($pack in $packs) {
    # The content of the folder at the root of the zip, entries with forward slashes.
    [System.IO.Compression.ZipFile]::CreateFromDirectory($pack.Source, (Join-Path $Out $pack.Zip), [System.IO.Compression.CompressionLevel]::Optimal, $false)
    Write-Host "packed $($pack.Zip) ($($pack.What))"
}
& pwsh -NoProfile -File (Join-Path $PSScriptRoot 'write_sha256sums.ps1') -Folder $Out
if ($LASTEXITCODE -ne 0) { Stop-Package 'SHA256SUMS.txt could not be written.' }
Write-Host "release $release packed in $Out"
exit 0
