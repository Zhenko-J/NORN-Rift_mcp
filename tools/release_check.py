# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Release gate, run by ``.github/workflows/release.yml`` before anything is built or published.

    python tools/release_check.py --tag v1.1.0 --notes release-notes.md
    python tools/release_check.py --wheel server/dist/rift_mcp-1.1.0-py3-none-any.whl

It checks that the add-in (``addin/Directory.Build.props``) and the server
(``server/pyproject.toml``) carry one version, that a tag, when given, is ``v<that version>``, and
it writes the section of that version in ``CHANGELOG.md`` as the release notes. ``--wheel`` checks
instead that a built wheel holds every file of the server package, the licence texts and the
``rift-mcp`` command.

Standard library only, Python 3.11 or later. Exit 0 with ``version=<version>`` on stdout (and in
``$GITHUB_OUTPUT`` when set); exit 1 with the reason on stderr.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# GitHub refuses a release body over 125,000 characters; the notes keep a margin for the last line.
NOTES_LIMIT = 120_000


class ReleaseError(Exception):
    """A reason not to release, written for the person who pushed the tag."""


def addin_version(root: Path) -> str:
    props = root / "addin" / "Directory.Build.props"
    found = re.search(r"<Version>([^<]+)</Version>", props.read_text("utf-8"))
    if not found:
        raise ReleaseError(f"no <Version> in {props}")
    return found.group(1).strip()


def server_version(root: Path) -> str:
    pyproject = root / "server" / "pyproject.toml"
    return str(tomllib.loads(pyproject.read_text("utf-8"))["project"]["version"]).strip()


def release_version(root: Path, tag: str | None) -> str:
    """The one version of the code, checked against the tag when there is one."""
    addin, server = addin_version(root), server_version(root)
    if addin != server:
        raise ReleaseError(
            f"the add-in says {addin} (addin/Directory.Build.props) and the server says {server} "
            "(server/pyproject.toml): one release, one version"
        )
    if tag is not None and tag != f"v{addin}":
        raise ReleaseError(
            f"the tag is {tag} but the code says {addin}: the tag of this version is v{addin} "
            "(change <Version> and pyproject.toml first, or tag the right commit)"
        )
    return addin


def changelog_section(text: str, heading: str) -> str | None:
    """The body under ``## [heading]`` (Keep a Changelog), without the heading; None when absent."""
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if start is None:
            if re.match(rf"^## \[?{re.escape(heading)}\]?(\s|$)", line):
                start = index + 1
        elif line.startswith("## "):
            return "\n".join(lines[start:index]).strip()
    return None if start is None else "\n".join(lines[start:]).strip()


def shorten(notes: str, url: str | None, limit: int = NOTES_LIMIT) -> str:
    """Whole lines up to the limit of a GitHub release body, then where the rest is."""
    if len(notes) <= limit:
        return notes
    kept: list[str] = []
    size = 0
    for line in notes.splitlines():
        if size + len(line) + 1 > limit:
            break
        kept.append(line)
        size += len(line) + 1
    where = f"[CHANGELOG.md]({url})" if url else "`CHANGELOG.md`"
    kept.append("")
    kept.append(f"*Shortened: a release body is limited in size. The full notes are in {where}.*")
    return "\n".join(kept)


def release_notes(root: Path, version: str, url: str | None, allow_unreleased: bool) -> str:
    text = (root / "CHANGELOG.md").read_text("utf-8")
    notes = changelog_section(text, version)
    if not notes:
        if not allow_unreleased:
            raise ReleaseError(
                f"CHANGELOG.md has no section '## [{version}]' (or it is empty): rename "
                f"'## [Unreleased]' to '## [{version}] - <date>', open a new empty Unreleased "
                "section above it, commit, then tag that commit"
            )
        print(
            f"::warning::CHANGELOG.md has no section [{version}] yet: the rehearsal shows the "
            "Unreleased section; a tag would be refused",
            file=sys.stderr,
        )
        notes = changelog_section(text, "Unreleased") or "(the Unreleased section is empty)"
    return shorten(notes, url)


def check_wheel(wheel: Path, root: Path, version: str) -> list[str]:
    """What is wrong with a built wheel; empty when it can be published."""
    problems: list[str] = []
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        dist_info = f"rift_mcp-{version}.dist-info"
        if f"{dist_info}/METADATA" not in names:
            return [f"{wheel.name} is not the wheel of rift-mcp {version} ({dist_info} missing)"]
        metadata = archive.read(f"{dist_info}/METADATA").decode("utf-8")
        entry_points = (
            archive.read(f"{dist_info}/entry_points.txt").decode("utf-8")
            if f"{dist_info}/entry_points.txt" in names
            else ""
        )
    # Every file of the package: a data file left out of the wheel fails only at run time.
    package = root / "server" / "src" / "rift_mcp"
    for path in sorted(package.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            inside = "rift_mcp/" + path.relative_to(package).as_posix()
            if inside not in names:
                problems.append(f"missing from the wheel: {inside}")
    for licence in ("LICENSE", "NOTICE"):
        if f"{dist_info}/licenses/{licence}" not in names:
            problems.append(
                f"{licence} is not in the wheel: copy it from the repository root into server/ "
                "before `uv build` (Apache-2.0, section 4)"
            )
    if not re.search(r"^rift-mcp\s*=\s*rift_mcp\.cli:main\s*$", entry_points, re.MULTILINE):
        problems.append("the rift-mcp command is not declared (entry_points.txt)")
    for field in ("License-Expression: Apache-2.0", "Project-URL: ", "Description-Content-Type: "):
        if not re.search(rf"^{re.escape(field)}", metadata, re.MULTILINE):
            problems.append(f"metadata without '{field.strip()}'")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", help="the pushed tag (v1.1.0); it must be v<version of the code>")
    parser.add_argument("--notes", type=Path, help="write the release notes to this file")
    parser.add_argument("--changelog-url", help="link added when the notes are shortened")
    parser.add_argument(
        "--allow-unreleased",
        action="store_true",
        help="rehearsal: without a section for the version, take Unreleased and warn",
    )
    parser.add_argument("--wheel", type=Path, help="check this built wheel instead of the notes")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        version = release_version(args.root, args.tag)
        if args.wheel:
            problems = check_wheel(args.wheel, args.root, version)
            if problems:
                raise ReleaseError("; ".join(problems))
        elif args.notes:
            notes = release_notes(args.root, version, args.changelog_url, args.allow_unreleased)
            args.notes.write_text(notes + "\n", encoding="utf-8", newline="\n")
    except ReleaseError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    print(f"version={version}")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"version={version}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
