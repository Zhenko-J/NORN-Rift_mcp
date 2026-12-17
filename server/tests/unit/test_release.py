# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Release and distribution: the release gate (``tools/release_check.py``), the packing of a release
(``tools/package_release.ps1``) and its installation without a build (``tools/get_release.ps1``,
``setup.ps1 -FromRelease``).

The PowerShell tests run the real scripts against temporary folders and a web server on the loopback
address only: nothing is downloaded from the network, nothing is installed where Revit or AutoCAD
read, and ``setup.ps1`` runs only with ``-CheckOnly``.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import importlib.util
import shutil
import subprocess
import sys
import threading
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "tools"
PWSH = shutil.which("pwsh")
windows_pwsh = pytest.mark.skipif(
    sys.platform != "win32" or PWSH is None, reason="PowerShell 7 on Windows"
)


def _pwsh(*args: str) -> subprocess.CompletedProcess[str]:
    assert PWSH is not None
    return subprocess.run(  # noqa: S603 - fixed interpreter, repository scripts, temporary folders
        [PWSH, "-NoProfile", "-NonInteractive", "-File", *args],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _release_check() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_check", TOOLS / "release_check.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ── the release gate ──────────────────────────────────────────────────────────────────────────


def _fake_repository(root: Path, addin: str, server: str, changelog: str) -> Path:
    (root / "addin").mkdir(parents=True)
    (root / "server").mkdir()
    (root / "addin" / "Directory.Build.props").write_text(
        f"<Project><PropertyGroup><Version>{addin}</Version></PropertyGroup></Project>", "utf-8"
    )
    (root / "server" / "pyproject.toml").write_text(
        f'[project]\nname = "rift-mcp"\nversion = "{server}"\n', "utf-8"
    )
    (root / "CHANGELOG.md").write_text(changelog, "utf-8")
    return root


CHANGELOG = """# Changelog

## [Unreleased]

### Added
- not out yet

## [1.2.0] - 2027-01-05

### Added
- a thing

### Fixed
- another thing

## [1.1.0] - 2026-12-20

### Added
- older
"""


def test_the_add_in_and_the_server_carry_one_version_at_head() -> None:
    check = _release_check()
    assert check.release_version(ROOT, None) == check.server_version(ROOT)


def test_a_tag_must_be_the_version_of_the_code(tmp_path: Path) -> None:
    check = _release_check()
    root = _fake_repository(tmp_path, "1.2.0", "1.2.0", CHANGELOG)
    assert check.release_version(root, "v1.2.0") == "1.2.0"
    with pytest.raises(check.ReleaseError, match="the tag is v1.3.0 but the code says 1.2.0"):
        check.release_version(root, "v1.3.0")
    with pytest.raises(check.ReleaseError, match="the tag is 1.2.0"):
        check.release_version(root, "1.2.0")


def test_two_versions_in_the_code_stop_the_release(tmp_path: Path) -> None:
    check = _release_check()
    root = _fake_repository(tmp_path, "1.2.0", "1.1.0", CHANGELOG)
    with pytest.raises(check.ReleaseError, match="one release, one version"):
        check.release_version(root, "v1.2.0")


def test_release_notes_are_the_section_of_the_version(tmp_path: Path) -> None:
    check = _release_check()
    root = _fake_repository(tmp_path, "1.2.0", "1.2.0", CHANGELOG)
    notes = tmp_path / "notes.md"
    assert check.main(["--root", str(root), "--tag", "v1.2.0", "--notes", str(notes)]) == 0
    assert notes.read_text("utf-8") == ("### Added\n- a thing\n\n### Fixed\n- another thing\n")


def test_a_version_without_a_changelog_section_is_refused_unless_rehearsed(tmp_path: Path) -> None:
    check = _release_check()
    root = _fake_repository(tmp_path, "1.3.0", "1.3.0", CHANGELOG)
    notes = tmp_path / "notes.md"
    assert check.main(["--root", str(root), "--tag", "v1.3.0", "--notes", str(notes)]) == 1
    assert not notes.exists()
    rehearsal = ["--root", str(root), "--allow-unreleased", "--notes", str(notes)]
    assert check.main(rehearsal) == 0
    assert notes.read_text("utf-8") == "### Added\n- not out yet\n"


def test_long_notes_are_cut_at_a_line_under_the_limit_of_a_release_body() -> None:
    check = _release_check()
    notes = "\n".join(f"- line {n} " + "x" * 90 for n in range(3000))
    short = check.shorten(notes, "https://example.invalid/CHANGELOG.md")
    assert len(short) < 125_000
    assert short.splitlines()[-1].endswith("[CHANGELOG.md](https://example.invalid/CHANGELOG.md).*")
    assert all(line in notes for line in short.splitlines()[:-2])
    assert check.shorten("short", None) == "short"


def test_the_wheel_check_names_what_a_wheel_lacks(tmp_path: Path) -> None:
    check = _release_check()
    version = check.server_version(ROOT)
    wheel = tmp_path / f"rift_mcp-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("rift_mcp/__init__.py", "")
        archive.writestr(f"rift_mcp-{version}.dist-info/METADATA", "Name: rift-mcp\n")
    problems = "\n".join(check.check_wheel(wheel, ROOT, version))
    assert "missing from the wheel: rift_mcp/cli.py" in problems
    assert "missing from the wheel: rift_mcp/domains/_know_api_index.json.gz" in problems
    assert "LICENSE is not in the wheel" in problems
    assert "the rift-mcp command is not declared" in problems
    assert "metadata without 'Project-URL:'" in problems


def test_the_package_metadata_is_publishable() -> None:
    import tomllib

    project = tomllib.loads((ROOT / "server" / "pyproject.toml").read_text("utf-8"))["project"]
    assert project["name"] == "rift-mcp"
    assert project["license"] == "Apache-2.0"
    assert (ROOT / "server" / project["readme"]).is_file()
    assert {"Homepage", "Repository", "Issues", "Changelog"} <= set(project["urls"])
    assert all(url.startswith("https://") for url in project["urls"].values())
    # A relative link in the readme is a dead link on the package index.
    assert "](../" not in (ROOT / "server" / project["readme"]).read_text("utf-8")


# ── the workflow ──────────────────────────────────────────────────────────────────────────────


def test_the_release_workflow_builds_with_ci_and_publishes_with_least_privilege() -> None:
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8")
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "workflow_call:" in ci
    assert "uses: ./.github/workflows/ci.yml" in release
    assert "\npermissions: {}\n" in release
    # One job writes to the repository, one job asks for an OIDC token, and no token is stored.
    assert release.count("contents: write") == 1
    assert release.count("id-token: write") == 1
    assert "password:" not in release and "PYPI_API_TOKEN" not in release
    pypi = release[release.index("\n  pypi:") :]
    assert "vars.PUBLISH_PYPI == 'true'" in pypi
    assert "name: pypi" in pypi and "id-token: write" in pypi
    assert "contents: write" not in pypi


# ── packing a release and installing from it ──────────────────────────────────────────────────


def _stage(dist: Path, year: int) -> None:
    rift = dist / str(year) / "rift"
    (rift / "lib").mkdir(parents=True)
    (dist / str(year) / "rift.addin").write_text(
        f"<RevitAddIns><!-- {year} --></RevitAddIns>", "utf-8"
    )
    (rift / "Rift.Addin.dll").write_bytes(f"not a real assembly {year}".encode())
    (rift / "lib" / "data.txt").write_text(f"payload {year}", "utf-8")
    done = _pwsh(str(TOOLS / "write_sha256sums.ps1"), "-Folder", str(rift))
    assert done.returncode == 0, done.stderr


def _stage_acad(dist: Path) -> None:
    bundle = dist / "acad-2026" / "RIFT.bundle"
    rift = bundle / "Contents" / "rift"
    rift.mkdir(parents=True)
    (bundle / "PackageContents.xml").write_text("<ApplicationPackage/>", "utf-8")
    (rift / "Rift.AutoCAD.dll").write_bytes(b"not a real assembly")
    done = _pwsh(str(TOOLS / "write_sha256sums.ps1"), "-Folder", str(rift))
    assert done.returncode == 0, done.stderr


def _packed_release(tmp_path: Path, version: str = "9.9.9") -> Path:
    dist, out = tmp_path / "dist", tmp_path / "release"
    for year in (2025, 2026):
        _stage(dist, year)
    _stage_acad(dist)
    run = _pwsh(
        str(TOOLS / "package_release.ps1"),
        "-Version",
        version,
        "-Dist",
        str(dist),
        "-Out",
        str(out),
        "-Years",
        "2025,2026",
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return out


def _get_release(*args: str) -> subprocess.CompletedProcess[str]:
    return _pwsh(str(TOOLS / "get_release.ps1"), *args)


@windows_pwsh
def test_a_release_is_one_zip_per_year_one_for_autocad_and_one_list_of_sums(tmp_path: Path) -> None:
    out = _packed_release(tmp_path)
    assert sorted(p.name for p in out.iterdir()) == [
        "SHA256SUMS.txt",
        "rift-9.9.9-autocad-2026.zip",
        "rift-9.9.9-revit-2025.zip",
        "rift-9.9.9-revit-2026.zip",
    ]
    sums = dict(
        reversed(line.split("  ", 1))
        for line in (out / "SHA256SUMS.txt").read_text("utf-8").splitlines()
    )
    for name, digest in sums.items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    # Each zip unpacks by hand into the folder the host reads: no folder level to strip.
    with zipfile.ZipFile(out / "rift-9.9.9-revit-2026.zip") as archive:
        assert {"rift.addin", "rift/Rift.Addin.dll", "rift/SHA256SUMS.txt"} <= set(
            archive.namelist()
        )
    with zipfile.ZipFile(out / "rift-9.9.9-autocad-2026.zip") as archive:
        assert "RIFT.bundle/PackageContents.xml" in archive.namelist()


@windows_pwsh
def test_packing_refuses_a_staged_year_that_does_not_match_its_sums(tmp_path: Path) -> None:
    dist, out = tmp_path / "dist", tmp_path / "release"
    _stage(dist, 2026)
    _stage_acad(dist)
    (dist / "2026" / "rift" / "lib" / "data.txt").write_text("tampered", "utf-8")
    run = _pwsh(
        str(TOOLS / "package_release.ps1"),
        *("-Version", "9.9.9", "-Dist", str(dist), "-Out", str(out), "-Years", "2026"),
    )
    assert run.returncode == 1
    assert "Revit 2026 does not match its SHA256SUMS.txt" in run.stdout + run.stderr
    assert not out.exists()


@windows_pwsh
def test_a_release_folder_is_verified_unpacked_and_installed_without_a_build(
    tmp_path: Path,
) -> None:
    release, stage, addins = _packed_release(tmp_path), tmp_path / "stage", tmp_path / "Addins"
    got = _get_release(
        *("-ReleaseDir", str(release), "-Years", "2025,2026", "-Acad", "-Destination", str(stage))
    )
    assert got.returncode == 0, got.stdout + got.stderr
    assert "release 9.9.9, Revit 2025, Revit 2026, AutoCAD 2026: SHA-256 verified" in got.stdout
    assert (stage / "acad-2026" / "RIFT.bundle" / "PackageContents.xml").is_file()
    # The unpacked release is what install.ps1 reads, sums of the add-in folder included.
    installed = _pwsh(
        str(ROOT / "install.ps1"),
        *("-Years", "2025,2026", "-Source", str(stage), "-AddinsRoot", str(addins)),
    )
    assert installed.returncode == 0, installed.stdout + installed.stderr
    for year in (2025, 2026):
        assert (addins / str(year) / "rift.addin").is_file()
        assert (addins / str(year) / "rift" / "lib" / "data.txt").read_text("utf-8") == (
            f"payload {year}"
        )
    # The release folder itself is left as it was.
    assert len(list(release.iterdir())) == 4


@windows_pwsh
def test_a_wrong_hash_stops_before_anything_is_unpacked(tmp_path: Path) -> None:
    release, stage = _packed_release(tmp_path), tmp_path / "stage"
    with (release / "rift-9.9.9-revit-2026.zip").open("ab") as changed:
        changed.write(b"one byte more")
    got = _get_release(
        "-ReleaseDir", str(release), "-Years", "2025,2026", "-Destination", str(stage)
    )
    assert got.returncode == 1
    assert "SHA-256 mismatch for rift-9.9.9-revit-2026.zip" in got.stdout
    assert "Nothing was unpacked and nothing was installed" in got.stdout
    # 2025 was intact, and is not unpacked either: one release, all or nothing.
    assert not stage.exists()


@windows_pwsh
def test_verify_only_checks_the_hashes_and_unpacks_nothing(tmp_path: Path) -> None:
    release = _packed_release(tmp_path)
    before = sorted(p.name for p in tmp_path.iterdir())
    got = _get_release(
        "-ReleaseDir", str(release), "-Years", "2026", "-Version", "v9.9.9", "-VerifyOnly"
    )
    assert got.returncode == 0, got.stdout + got.stderr
    assert "nothing unpacked" in got.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == before


@windows_pwsh
def test_a_year_or_a_version_the_release_lacks_is_named(tmp_path: Path) -> None:
    release = _packed_release(tmp_path)
    year = _get_release("-ReleaseDir", str(release), "-Years", "2027", "-VerifyOnly")
    assert year.returncode == 1
    assert "has no add-in for Revit 2027" in year.stdout
    version = _get_release(
        "-ReleaseDir", str(release), "-Years", "2026", "-Version", "1.0.0", "-VerifyOnly"
    )
    assert version.returncode == 1
    assert "release 1.0.0 has no add-in for Revit 2026" in version.stdout
    empty = _get_release("-ReleaseDir", str(tmp_path / "dist"), "-Years", "2026", "-VerifyOnly")
    assert empty.returncode == 1
    assert "SHA256SUMS.txt is missing" in empty.stdout


@pytest.fixture
def served_releases(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """A release served on the loopback address in the layout of GitHub releases."""
    release = _packed_release(tmp_path)
    site = tmp_path / "site"
    for folder in (site / "latest" / "download", site / "download" / "v9.9.9"):
        shutil.copytree(release, folder)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", site
    finally:
        server.shutdown()
        server.server_close()


@windows_pwsh
def test_the_latest_release_is_downloaded_verified_and_unpacked(
    served_releases: tuple[str, Path], tmp_path: Path
) -> None:
    base_url, _ = served_releases
    stage = tmp_path / "stage"
    got = _get_release("-BaseUrl", base_url, "-Years", "2026", "-Acad", "-Destination", str(stage))
    assert got.returncode == 0, got.stdout + got.stderr
    # The list comes from "latest"; the zips from the version that list names.
    assert f"downloading {base_url}/latest/download/SHA256SUMS.txt" in got.stdout
    assert f"downloading {base_url}/download/v9.9.9/rift-9.9.9-revit-2026.zip" in got.stdout
    assert (stage / "2026" / "rift.addin").is_file()
    assert (stage / "2026" / "rift" / "lib" / "data.txt").read_text("utf-8") == "payload 2026"
    assert (stage / "acad-2026" / "RIFT.bundle" / "PackageContents.xml").is_file()


@windows_pwsh
def test_a_download_whose_hash_differs_installs_nothing(
    served_releases: tuple[str, Path], tmp_path: Path
) -> None:
    base_url, site = served_releases
    served = site / "download" / "v9.9.9" / "rift-9.9.9-revit-2026.zip"
    served.write_bytes(served.read_bytes()[:-20])  # a download cut short
    stage = tmp_path / "stage"
    got = _get_release(
        *("-BaseUrl", base_url, "-Version", "9.9.9", "-Years", "2026", "-Destination", str(stage))
    )
    assert got.returncode == 1
    assert "SHA-256 mismatch for rift-9.9.9-revit-2026.zip" in got.stdout
    assert not stage.exists()


@windows_pwsh
def test_a_release_without_files_says_so(served_releases: tuple[str, Path], tmp_path: Path) -> None:
    base_url, _ = served_releases
    got = _get_release(
        *("-BaseUrl", base_url, "-Version", "1.0.0", "-Years", "2026", "-Destination"),
        str(tmp_path / "stage"),
    )
    assert got.returncode == 1
    assert "SHA256SUMS.txt was not found in release 1.0.0" in got.stdout
    assert not (tmp_path / "stage").exists()


# ── setup.ps1 -FromRelease, checks only ───────────────────────────────────────────────────────


def test_setup_takes_a_release_through_the_same_install_steps() -> None:
    setup = (ROOT / "setup.ps1").read_text("utf-8")
    assert "[switch]$FromRelease" in setup and "[string]$ReleaseDir" in setup
    assert "tools\\get_release.ps1" in setup
    # One install path: the unpacked release goes through install.ps1 and the AutoCAD deploy script.
    assert "install.ps1') @installArguments" in setup
    assert "tools\\dev-deploy-acad.ps1') @acadArguments" in setup


def test_setup_no_longer_announces_a_question_in_revit() -> None:
    # ADR-054: a session starts in Loki, Heimdall on request; nothing is asked in Revit.
    setup = (ROOT / "setup.ps1").read_text("utf-8")
    assert "asks you in Revit" not in setup
    assert "A session starts in Loki unless you set another default" in setup


@windows_pwsh
@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (("2026",), "Unexpected argument '2026'"),
        (("-FromRelease", "banana"), "'banana' is not a release version"),
    ],
)
def test_setup_refuses_a_release_argument_it_cannot_read(
    arguments: tuple[str, ...], expected: str
) -> None:
    run = _pwsh(str(ROOT / "setup.ps1"), *arguments, "-CheckOnly", "-SkipAddin", "-SkipServer")
    assert run.returncode == 1
    assert expected in run.stdout + run.stderr
    assert "Nothing was changed" in run.stdout
