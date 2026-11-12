# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Assemble the per-domain files of M8 (ADR-043) into the shared ones. Integrator only.

Each M8 domain writes ``docs/plans/m8-everything/recette/<domain>.md`` and
``docs/plans/m8-everything/changelog/<domain>.md``, and may declare ``to_check_in_revit`` notes in
its fragment. This script builds ``docs/plans/m8-everything/05-recette.md`` from them (domains in
fragment order) and, on request, puts the changelog lines under ``## [Unreleased]`` / ``### Added``
of ``CHANGELOG.md``. Domain branches never run it: they would all change the same files.

Usage (from the repository root):
    uv run --directory server python ../tools/assemble_m8.py [--check] [--changelog]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "plans" / "m8-everything"
RECETTE = PLAN / "05-recette.md"
CHANGELOG = ROOT / "CHANGELOG.md"

HEADER = """# Recette M8 — à jouer dans Revit

Fichier assemblé par `tools/assemble_m8.py` depuis `recette/<domaine>.md` et les notes
`to_check_in_revit` des fragments (`server/src/rift_mcp/m8/<domaine>.py`) : ne pas l'éditer à la
main, éditer la source du domaine puis relancer l'assembleur.

Règles communes : une copie SANDBOX d'un projet ou d'un gabarit ouverte dans Revit 2026 ; mode
Heimdall ; chaque écriture d'abord à blanc (reçu lu), puis gardée ; `rift-mcp selftest --write`
sur la copie avant et après la vague. Un point joué se coche ici avec la date et le résultat.
"""


def domains() -> list[tuple[str, str, tuple[str, ...]]]:
    """(domain, title, notes) of every fragment, in fragment order, plus recette files of
    domains that have no fragment yet."""
    sys.path.insert(0, str(ROOT / "server" / "src"))
    from rift_mcp.fragment import load_fragments

    found = [(f.domain, f.title, f.to_check_in_revit) for f in load_fragments()]
    known = {d for d, _, _ in found}
    for path in sorted((PLAN / "recette").glob("*.md")):
        if path.stem not in known:
            found.append((path.stem, "", ()))
    return found


def render_recette() -> str:
    parts = [HEADER.rstrip()]
    for domain, title, notes in domains():
        source = PLAN / "recette" / f"{domain}.md"
        text = source.read_text(encoding="utf-8").strip() if source.is_file() else ""
        parts.append(text or f"## {domain} — {title}")
        if notes:
            lines = "\n".join(f"- [ ] {n}" for n in notes)
            parts.append(f"Points déclarés par le fragment `{domain}` :\n\n{lines}")
    return "\n\n".join(parts).rstrip() + "\n"


def entry_lines(text: str) -> list[str]:
    """The changelog entry of a domain file: its non-empty lines up to the first heading or HTML
    comment. What follows (decisions, notes "For the integrator" / "Pour l'intégrateur") stays in
    the plan and never reaches CHANGELOG.md."""
    lines: list[str] = []
    for ln in text.splitlines():
        if ln.lstrip().startswith(("#", "<!--")):
            break
        if ln.strip():
            lines.append(ln)
    return lines


def changelog_lines() -> list[str]:
    lines: list[str] = []
    for domain, _, _ in domains():
        source = PLAN / "changelog" / f"{domain}.md"
        if source.is_file():
            lines += entry_lines(source.read_text(encoding="utf-8"))
    return lines


def merge_changelog(text: str, lines: list[str]) -> str:
    anchor = "## [Unreleased]\n\n### Added\n"
    if anchor not in text:
        raise SystemExit("CHANGELOG.md has no '## [Unreleased]' / '### Added' section")
    new = [ln for ln in lines if ln not in text]
    if not new:
        return text
    return text.replace(anchor, anchor + "\n".join(new) + "\n", 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail when 05-recette.md is stale")
    parser.add_argument("--changelog", action="store_true", help="merge into CHANGELOG.md")
    args = parser.parse_args()
    recette = render_recette()
    if args.check:
        current = RECETTE.read_text(encoding="utf-8") if RECETTE.is_file() else ""
        if current != recette:
            print("05-recette.md is stale: run tools/assemble_m8.py")
            return 1
        return 0
    RECETTE.write_text(recette, encoding="utf-8", newline="\n")
    print(f"written: {RECETTE.relative_to(ROOT).as_posix()}")
    if args.changelog:
        text = CHANGELOG.read_text(encoding="utf-8")
        CHANGELOG.write_text(
            merge_changelog(text, changelog_lines()), encoding="utf-8", newline="\n"
        )
        print(f"written: {CHANGELOG.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
