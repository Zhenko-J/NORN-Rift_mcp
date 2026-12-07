# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
<#
.SYNOPSIS
  Development deployment of the AutoCAD bundle (M6 tranche 1, ADR-038): copies addin/dist/acad-2026/RIFT.bundle into
  %APPDATA%\Autodesk\ApplicationPlugins\RIFT.bundle after checking its SHA256SUMS.txt.
.DESCRIPTION
  AutoCAD must be closed: it loads the bundles of ApplicationPlugins at start-up and keeps their DLLs locked, and with
  APPAUTOLOAD it may load a bundle as soon as it appears. The script never closes AutoCAD; it stops and says so.
  setup.ps1 runs this script as its AutoCAD step whenever AutoCAD 2026 is installed; run it alone to redeploy a
  fresh build without touching Revit.
.PARAMETER Source
  The staged bundle (default addin\dist\acad-2026\RIFT.bundle, written by any "Release R2x" build).
.PARAMETER Target
  Where the bundle goes (default %APPDATA%\Autodesk\ApplicationPlugins\RIFT.bundle). The tests pass a temporary folder.
.PARAMETER Remove
  Not offered: removing the deployed bundle is left to the user.
#>
param(
    [string]$Source = (Join-Path (Split-Path -Parent $PSScriptRoot) 'addin\dist\acad-2026\RIFT.bundle'),
    [string]$Target = (Join-Path $env:APPDATA 'Autodesk\ApplicationPlugins\RIFT.bundle')
)

$ErrorActionPreference = 'Stop'
$source = $Source
$target = $Target

if (-not (Test-Path -LiteralPath (Join-Path $source 'PackageContents.xml'))) {
    Write-Host "No staged bundle in $source. Build first: dotnet build addin/rift.sln -c `"Release R26`"" -ForegroundColor Red
    exit 1
}
if (Get-Process -Name 'acad' -ErrorAction SilentlyContinue) {
    Write-Host 'AutoCAD is running. Close AutoCAD yourself, then run this script again (it never closes AutoCAD).' -ForegroundColor Yellow
    exit 2
}

& (Join-Path $PSScriptRoot 'verify_sha256sums.ps1') -Folder (Join-Path $source 'Contents\rift')
if ($LASTEXITCODE -ne 0) {
    Write-Host 'SHA256SUMS.txt does not match the staged files: rebuild.' -ForegroundColor Red
    exit 1
}

if (Test-Path -LiteralPath $target) {
    # Replace the files in place; a file left over from an older build stays (nothing is deleted without the user).
    Write-Host "updating $target"
} else {
    Write-Host "creating $target"
    New-Item -ItemType Directory -Force -Path $target | Out-Null
}
# -LiteralPath everywhere: a checkout path may hold brackets, which -Path reads as a wildcard pattern.
Get-ChildItem -LiteralPath $source | Copy-Item -Destination $target -Recurse -Force
$expected = (Get-ChildItem -LiteralPath $source -Recurse -File).Count
$copied = (Get-ChildItem -LiteralPath $target -Recurse -File).Count
if ($copied -lt $expected) {
    Write-Host "only $copied of $expected file(s) reached $target" -ForegroundColor Red
    exit 1
}
Write-Host "RIFT for AutoCAD deployed to $target. Start AutoCAD, open a drawing, type RIFTSTATUS." -ForegroundColor Green
