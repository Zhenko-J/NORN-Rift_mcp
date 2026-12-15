# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Assemble the per-domain files of M8 (ADR-043) into the shared ones. Integrator only.

Each M8 domain writes ``docs/plans/m8-everything/acceptance/<domain>.md`` and
``docs/plans/m8-everything/changelog/<domain>.md``, and may declare ``to_check_in_revit`` notes in
its fragment. This script builds ``docs/plans/m8-everything/05-acceptance.md`` from them (domains in
fragment order) and, on request, puts the changelog lines under ``## [Unreleased]`` / ``### Added``
of ``CHANGELOG.md``. Domain branches never run it: they would all change the same files.

Usage (from the repository root):
    uv run --directory server python ../tools/assemble_acceptance.py [--check] [--changelog]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "plans" / "m8-everything"
RECETTE = PLAN / "05-acceptance.md"
CHANGELOG = ROOT / "CHANGELOG.md"

HEADER = """# Recette M8 — à jouer dans Revit

Fichier assemblé par `tools/assemble_acceptance.py` depuis `recette/<domaine>.md` et les notes
`to_check_in_revit` des fragments (`server/src/rift_mcp/domains/<domaine>.py`) : ne pas l'éditer à la
main, éditer la source du domaine puis relancer l'assembleur.

Règles communes : une copie SANDBOX d'un projet ou d'un gabarit ouverte dans Revit 2026 ; mode
Heimdall ; chaque écriture d'abord à blanc (reçu lu), puis gardée ; `rift-mcp selftest --write`
sur la copie avant et après la vague. Un point joué se coche ici avec la date et le résultat.

## Par où commencer (une fois Revit fermé)

1. Installer l'add-in de la bonne année : `pwsh -File setup.ps1 -CheckOnly`, puis
   `pwsh -File setup.ps1 -Year 2026` (Revit et AutoCAD fermés) ; relancer Revit, « Always Load ».
2. `rift-mcp doctor` : une instance Revit vivante, la bonne version, aucun enregistrement ignoré.
3. `rift-mcp selftest` sur n'importe quel document (lectures seules), puis ouvrir une copie
   SANDBOX et `rift-mcp selftest --write`.
4. `rift-mcp selftest --tools` sur la copie SANDBOX : chaque outil typé joué une fois, écritures à
   blanc ; lire les `failed`, puis les `skipped` faute d'élément (ajouter l'élément à la copie et
   rejouer avec `--only`).
5. `prototypes/model_recette.py` (M7) : les 3 étapes encore à passer.
6. Les points M8 dont un mauvais comportement rendrait l'outil dangereux ou inutile, dans cet
   ordre :
   1. un escalier à blanc (`create_stairs`) ne laisse rien dans le modèle ;
   2. `capture_view` avec une région : le cadrage se fait dans une transaction annulée, la vue de
      l'utilisateur est inchangée ;
   3. `cancel_job` pendant l'attente d'un `run_modify` long : le travail s'arrête, rien n'est
      gardé ;
   4. AutoCAD : un `acad_*` gardé s'annule d'un seul `U` ; un essai à blanc ne laisse aucune entrée
      d'annulation ;
   5. `for_each_document` laisse ouverts et intacts les documents que l'utilisateur avait ouverts,
      ne referme que ce qu'il a ouvert ;
   6. worksharing (`enable_worksharing`, `worksharing_operation`) seulement sur une paire
      central/local jetable, jamais sur un modèle partagé réel ;
   7. `print_sheets` jamais vers une vraie imprimante (une imprimante PDF virtuelle est refusée) ;
   8. `get_activity` : une modification faite à la main apparaît, une modification de RIFT
      n'apparaît pas ; `watch_activity: false` coupe l'enregistrement.
7. Puis le reste, domaine par domaine, dans l'ordre de ce fichier.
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
    parser.add_argument("--check", action="store_true", help="fail when 05-acceptance.md is stale")
    parser.add_argument("--changelog", action="store_true", help="merge into CHANGELOG.md")
    args = parser.parse_args()
    recette = render_recette()
    if args.check:
        current = RECETTE.read_text(encoding="utf-8") if RECETTE.is_file() else ""
        if current != recette:
            print("05-acceptance.md is stale: run tools/assemble_acceptance.py")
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
