# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Where the typed-tool scripts of the add-in live, for the tests that read them.

A script is ``addin/src/Rift.Scripting/Tools/<Toolset>/<name>.py``: one folder per toolset of the
registry (``folder_of``), ``AutoCad/`` for the AutoCAD tools, the shared preludes (``_common.py``,
``_family.py``) at the root. The build embeds every script under its file name alone, so a name is
unique across the folders and a test asks for a script by name: ``SCRIPTS / "create_wall.py"``.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
ROOT = REPO / "addin" / "src" / "Rift.Scripting" / "Tools"


def folder_of(toolset: str) -> str:
    """The folder of a toolset: its words capitalised and joined (``views and sheets`` ->
    ``ViewsAndSheets``)."""
    return "".join(word.capitalize() for word in toolset.split())


class ScriptDir:
    """``Tools/`` addressed by script name, whatever the folder the script is in."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def __truediv__(self, name: str) -> Path:
        if not name.endswith(".py") or name.startswith("_"):
            # a folder, or a prelude (_common.py, _family.py): at the root, AutoCad/ has its own
            return self.root / name
        found = sorted(self.root.rglob(name))
        if len(found) > 1:
            raise AssertionError(f"{name} exists in several folders: {found}")
        # A missing script keeps a path at the root, so that is_file() answers False.
        return found[0] if found else self.root / name

    def all(self) -> list[Path]:
        """Every script, the preludes included."""
        return sorted(self.root.rglob("*.py"))


SCRIPTS = ScriptDir(ROOT)
