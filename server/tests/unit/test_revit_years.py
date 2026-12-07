# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8, domain ``years``: one list of Revit years for the build, the CI matrix, ``setup.ps1`` and
``install.ps1``; ``install.ps1`` lays every year out in its own Addins folder after checking every
year's SHA256SUMS.txt; years RIFT cannot build for are refused with the reason; the server reads the
Revit version from the discovery record and needs no per-year code.

The PowerShell tests run the real scripts against temporary folders only (``-AddinsRoot``), never
against ``%APPDATA%\\Autodesk\\Revit\\Addins``, and ``setup.ps1`` only with ``-CheckOnly``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from rift_mcp.discovery import list_instances

ROOT = Path(__file__).resolve().parents[3]
PROPS = ROOT / "addin" / "Directory.Build.props"
PACKAGES = ROOT / "addin" / "Directory.Packages.props"
PWSH = shutil.which("pwsh")
windows_pwsh = pytest.mark.skipif(
    sys.platform != "win32" or PWSH is None, reason="PowerShell 7 on Windows"
)


def _years() -> list[int]:
    found = re.search(r"<RiftRevitYears>([^<]+)</RiftRevitYears>", PROPS.read_text("utf-8"))
    assert found, "RiftRevitYears missing from Directory.Build.props"
    return [int(y) for y in found.group(1).split(";") if y.strip()]


def _pwsh(*args: str) -> subprocess.CompletedProcess[str]:
    assert PWSH is not None
    return subprocess.run(  # noqa: S603 - fixed interpreter, repository scripts, temporary folders
        [PWSH, "-NoProfile", "-NonInteractive", "-File", *args],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


# ── one list of years ─────────────────────────────────────────────────────────────────────────


def test_supported_years_are_2025_to_2027() -> None:
    # 2024 and earlier: .NET Framework 4.8, no AssemblyLoadContext (ADR-021): changelog/years.md.
    assert _years() == [2025, 2026, 2027]


def test_every_year_has_a_configuration_a_package_version_and_a_ci_job() -> None:
    props = PROPS.read_text("utf-8")
    configurations = re.search(r"<Configurations>([^<]+)</Configurations>", props)
    assert configurations
    sln = (ROOT / "addin" / "rift.sln").read_text("utf-8-sig")
    packages = PACKAGES.read_text("utf-8")
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    matrix = re.search(r"revit:\s*\[([^\]]+)\]", ci)
    assert matrix
    ci_years = sorted(int("20" + y.strip().strip("\"'")) for y in matrix.group(1).split(","))
    assert ci_years == _years()
    for year in _years():
        yy = str(year)[2:]
        for kind in ("Debug", "Release"):
            assert f"{kind} R{yy}" in configurations.group(1).split(";")
            assert f"{kind} R{yy}|Any CPU = {kind} R{yy}|Any CPU" in sln
        assert re.search(
            rf"<RiftRevitApiVersion Condition=\"'\$\(RevitVersion\)' == '{year}'\">{year}\.",
            packages,
        ), year


def test_each_year_targets_the_runtime_its_revit_runs_on() -> None:
    props = PROPS.read_text("utf-8")
    # Revit 2025-2026: .NET 8; Revit 2027: .NET 10 (its reference package targets net10.0-windows).
    assert "<TargetFramework>net8.0-windows</TargetFramework>" in props
    assert re.search(r"RevitVersion\) &gt;= 2027\">net10.0-windows</TargetFramework>", props)
    for constant in ("REVIT2025_OR_GREATER", "REVIT2026_OR_GREATER", "REVIT2027_OR_GREATER"):
        assert constant in props
    global_json = json.loads((ROOT / "addin" / "global.json").read_text("utf-8"))
    # The .NET 10 SDK, when installed, builds every year (net8.0 and net10.0 alike).
    assert global_json["sdk"]["rollForward"] == "latestMajor"


# ── install.ps1 against temporary folders ──────────────────────────────────────────────────────


def _stage(dist: Path, year: int) -> None:
    rift = dist / str(year) / "rift"
    (rift / "lib").mkdir(parents=True)
    (dist / str(year) / "rift.addin").write_text(
        f"<RevitAddIns><!-- {year} --></RevitAddIns>", "utf-8"
    )
    (rift / "Rift.Addin.dll").write_bytes(f"not a real assembly {year}".encode())
    (rift / "lib" / "data.txt").write_text(f"payload {year}", "utf-8")
    done = _pwsh(str(ROOT / "tools" / "write_sha256sums.ps1"), "-Folder", str(rift))
    assert done.returncode == 0, done.stderr


@windows_pwsh
def test_install_lays_out_every_year_in_its_own_addins_folder(tmp_path: Path) -> None:
    dist, addins = tmp_path / "dist", tmp_path / "Addins"
    for year in (2025, 2026, 2027):
        _stage(dist, year)
    run = _pwsh(
        str(ROOT / "install.ps1"),
        "-Years",
        "2025,2027",
        "-Source",
        str(dist),
        "-AddinsRoot",
        str(addins),
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert sorted(p.name for p in addins.iterdir()) == ["2025", "2027"]
    for year in (2025, 2027):
        assert (addins / str(year) / "rift.addin").read_text("utf-8").count(str(year)) == 1
        assert (addins / str(year) / "rift" / "lib" / "data.txt").read_text("utf-8") == (
            f"payload {year}"
        )
        assert (addins / str(year) / "rift" / "SHA256SUMS.txt").is_file()
        assert (addins / str(year) / "rift" / "version.json").is_file()

    removed = _pwsh(
        str(ROOT / "install.ps1"), "-Uninstall", "-Years", "2025", "-AddinsRoot", str(addins)
    )
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not (addins / "2025" / "rift.addin").exists()
    assert not (addins / "2025" / "rift").exists()
    assert (addins / "2027" / "rift.addin").is_file()


@windows_pwsh
def test_a_year_whose_sums_do_not_match_stops_every_year_before_any_copy(tmp_path: Path) -> None:
    dist, addins = tmp_path / "dist", tmp_path / "Addins"
    for year in (2025, 2026):
        _stage(dist, year)
    (dist / "2026" / "rift" / "lib" / "data.txt").write_text("tampered", "utf-8")
    run = _pwsh(
        str(ROOT / "install.ps1"),
        "-Years",
        "2025,2026",
        "-Source",
        str(dist),
        "-AddinsRoot",
        str(addins),
    )
    assert run.returncode != 0
    assert "Revit 2026" in run.stdout + run.stderr
    assert not addins.exists() or not any(addins.iterdir())


@windows_pwsh
def test_install_refuses_revit_2024_with_the_reason(tmp_path: Path) -> None:
    run = _pwsh(
        str(ROOT / "install.ps1"),
        "-Years",
        "2024",
        "-Source",
        str(tmp_path),
        "-AddinsRoot",
        str(tmp_path / "Addins"),
    )
    assert run.returncode != 0
    assert "needs .NET 8" in run.stdout + run.stderr


# ── setup.ps1, checks only ─────────────────────────────────────────────────────────────────────


@windows_pwsh
@pytest.mark.parametrize(
    ("year", "expected"),
    [
        ("2024", ".NET Framework 4.8"),
        ("2028", "has no build configuration yet (supported: 2025, 2026, 2027)"),
        ("26", "four-digit Revit versions"),
    ],
)
def test_setup_refuses_a_year_it_cannot_build_for(year: str, expected: str) -> None:
    run = _pwsh(str(ROOT / "setup.ps1"), "-CheckOnly", "-SkipAddin", "-SkipServer", "-Year", year)
    assert run.returncode == 1
    assert expected in run.stdout + run.stderr


# ── the AutoCAD bundle, step 3 of setup.ps1 ────────────────────────────────────────────────────

DEPLOY_ACAD = ROOT / "tools" / "dev-deploy-acad.ps1"


def test_setup_deploys_the_autocad_bundle_through_the_deploy_script() -> None:
    # One copy path for the bundle: setup.ps1 calls the script a developer runs alone.
    setup = (ROOT / "setup.ps1").read_text("utf-8")
    assert "tools\\dev-deploy-acad.ps1" in setup
    assert "[switch]$SkipAcad" in setup
    assert "AutoCAD\\R25.1" in setup


@windows_pwsh
def test_acad_deploy_refuses_without_a_staged_bundle(tmp_path: Path) -> None:
    run = _pwsh(
        str(DEPLOY_ACAD), "-Source", str(tmp_path / "none"), "-Target", str(tmp_path / "out")
    )
    assert run.returncode == 1
    assert "No staged bundle" in run.stdout + run.stderr
    assert not (tmp_path / "out").exists()


@windows_pwsh
def test_acad_deploy_copies_a_verified_bundle(tmp_path: Path) -> None:
    source = tmp_path / "RIFT.bundle"
    rift = source / "Contents" / "rift"
    rift.mkdir(parents=True)
    (source / "PackageContents.xml").write_text("<ApplicationPackage/>", "utf-8")
    (rift / "Rift.AutoCAD.dll").write_bytes(b"not a real assembly")
    digest = hashlib.sha256(b"not a real assembly").hexdigest()
    (rift / "SHA256SUMS.txt").write_text(f"{digest}  Rift.AutoCAD.dll\n", "utf-8")
    target = tmp_path / "ApplicationPlugins" / "RIFT.bundle"

    run = _pwsh(str(DEPLOY_ACAD), "-Source", str(source), "-Target", str(target))
    if run.returncode == 2:
        pytest.skip("AutoCAD is running on this machine: the script refuses, as it should")
    assert run.returncode == 0, run.stdout + run.stderr
    assert (target / "PackageContents.xml").is_file()
    assert (
        target / "Contents" / "rift" / "Rift.AutoCAD.dll"
    ).read_bytes() == b"not a real assembly"


# ── the server needs no per-year code ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("version", ["2025", "2026", "2027"])
def test_discovery_reads_the_revit_version_of_any_year(tmp_path: Path, version: str) -> None:
    record = {
        "pid": 4242,
        "process_start_utc": "2026-11-12T08:00:00+00:00",
        "transport": "pipe",
        "pipe": "rift-4242",
        "revit_version": version,
        "build": "x",
        "engine": "IronPython 3.4.2",
        "addin_version": "1.0.0",
        "generation": 1,
        "protocol": "2.1",
        "capabilities": [],
    }
    (tmp_path / "revit-4242.json").write_text(json.dumps(record), "utf-8")
    (found,) = list_instances(tmp_path)
    assert (found.revit_version, found.host) == (version, "revit")
    assert os.fspath(found.path).endswith("revit-4242.json")
