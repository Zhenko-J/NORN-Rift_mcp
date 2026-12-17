# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Assemble the per-domain files of M8 (ADR-043) into the shared ones. Integrator only.

Each M8 domain writes ``docs/dev/plans/m8-everything/acceptance/<domain>.md`` and
``docs/dev/plans/m8-everything/changelog/<domain>.md``, and may declare ``to_check_in_revit`` notes in
its fragment. This script builds ``docs/dev/plans/m8-everything/05-acceptance.md`` from them (domains in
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
PLAN = ROOT / "docs" / "dev" / "plans" / "m8-everything"
ACCEPTANCE = PLAN / "05-acceptance.md"
CHANGELOG = ROOT / "CHANGELOG.md"

HEADER = """# M8 acceptance — to run in Revit

File assembled by `tools/assemble_acceptance.py` from `acceptance/<domain>.md` and the
`to_check_in_revit` notes of the fragments (`server/src/rift_mcp/domains/<domain>.py`): do not edit
it by hand, edit the domain's source then rerun the assembler.

Common rules: a SANDBOX copy of a project or of a template open in Revit 2026; Heimdall mode; each
write first as a dry run (receipt read), then kept; `rift-mcp selftest --write` on the copy before
and after the wave. A point that has been run is ticked here with the date and the result.

## Where to start (once Revit is closed)

1. Install the add-in for the right year: `pwsh -File setup.ps1 -CheckOnly`, then
   `pwsh -File setup.ps1 -Year 2026` (Revit and AutoCAD closed); restart Revit, "Always Load".
2. `rift-mcp doctor`: one live Revit instance, the right version, no ignored registration.
3. `rift-mcp selftest` on any document (reads only), then open a SANDBOX copy and
   `rift-mcp selftest --write`.
4. `rift-mcp selftest --tools` on the SANDBOX copy: each typed tool run once, writes as dry
   runs; read the `failed` ones, then the `skipped` ones for lack of an element (add the element
   to the copy and run again with `--only`).
5. `tools/prototypes/model_recette.py` (M7): the 3 steps still to pass.
6. The M8 points where wrong behaviour would make the tool dangerous or useless, in this
   order:
   1. a stairs dry run (`create_stairs`) leaves nothing in the model;
   2. `capture_view` with a region: the cropping is done in a rolled-back transaction, the
      user's view is unchanged;
   3. `cancel_job` while waiting for a long `run_modify`: the job stops, nothing is kept;
   4. AutoCAD: a kept `acad_*` is undone by a single `U`; a dry run leaves no undo entry;
   5. `for_each_document` leaves the documents the user had open open and intact, and only
      closes what it opened;
   6. worksharing (`enable_worksharing`, `worksharing_operation`) only on a throwaway
      central/local pair, never on a real shared model;
   7. `print_sheets` never to a real printer (a virtual PDF printer is refused);
   8. `get_activity`: a change made by hand appears, a change made by RIFT does not appear;
      `watch_activity: false` turns the recording off.
7. Then the rest, domain by domain, in the order of this file.
"""


def domains() -> list[tuple[str, str, tuple[str, ...]]]:
    """(domain, title, notes) of every fragment, in fragment order, plus acceptance files of
    domains that have no fragment yet."""
    sys.path.insert(0, str(ROOT / "server" / "src"))
    from rift_mcp.fragment import load_fragments

    found = [(f.domain, f.title, f.to_check_in_revit) for f in load_fragments()]
    known = {d for d, _, _ in found}
    for path in sorted((PLAN / "acceptance").glob("*.md")):
        if path.stem not in known:
            found.append((path.stem, "", ()))
    return found


def render_acceptance() -> str:
    parts = [HEADER.rstrip()]
    for domain, title, notes in domains():
        source = PLAN / "acceptance" / f"{domain}.md"
        text = source.read_text(encoding="utf-8").strip() if source.is_file() else ""
        parts.append(text or f"## {domain} — {title}")
        if notes:
            lines = "\n".join(f"- [ ] {n}" for n in notes)
            parts.append(f"Points declared by the fragment `{domain}`:\n\n{lines}")
    return "\n\n".join(parts).rstrip() + "\n"


def entry_lines(text: str) -> list[str]:
    """The changelog entry of a domain file: its non-empty lines up to the first heading or HTML
    comment. What follows (decisions, notes "For the integrator", in English or in French) stays in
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
    acceptance = render_acceptance()
    if args.check:
        current = ACCEPTANCE.read_text(encoding="utf-8") if ACCEPTANCE.is_file() else ""
        if current != acceptance:
            print("05-acceptance.md is stale: run tools/assemble_acceptance.py")
            return 1
        return 0
    ACCEPTANCE.write_text(acceptance, encoding="utf-8", newline="\n")
    print(f"written: {ACCEPTANCE.relative_to(ROOT).as_posix()}")
    if args.changelog:
        text = CHANGELOG.read_text(encoding="utf-8")
        CHANGELOG.write_text(
            merge_changelog(text, changelog_lines()), encoding="utf-8", newline="\n"
        )
        print(f"written: {CHANGELOG.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
