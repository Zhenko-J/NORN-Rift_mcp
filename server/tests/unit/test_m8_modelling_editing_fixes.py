# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Fixes from the M8 acceptance for modelling and editing scripts: create_roof, get_curtain_grid,
edit_wall_profile, edit_curtain_grid and reshape_elements. The split of reshape_elements is run
here on fakes (its helper functions are taken from the script itself); the rest is checked on the
script text, the behaviour inside Revit being in the acceptance plan."""

from __future__ import annotations

import ast
import math
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO / "addin" / "src" / "Rift.Scripting" / "Tools"
MM = 304.8


def _text(name: str) -> str:
    return (TOOLS_DIR / f"{name}.py").read_text(encoding="utf-8")


def _code(name: str) -> str:
    """The script without its comment lines."""
    return "\n".join(line for line in _text(name).splitlines() if not line.lstrip().startswith("#"))


# -- fakes for reshape_elements.split_into ----------------------------------------------------


class P:
    def __init__(self, x: float, y: float = 0.0, z: float = 0.0) -> None:
        self.x, self.y, self.z = x, y, z

    def DistanceTo(self, o: P) -> float:  # noqa: N802 - Revit API name
        return math.dist((self.x, self.y, self.z), (o.x, o.y, o.z))


class Seg:
    IsBound = True

    def __init__(self, a_mm: float, b_mm: float) -> None:
        self.ends = [P(a_mm / MM), P(b_mm / MM)]

    def GetEndPoint(self, i: int) -> P:  # noqa: N802
        return self.ends[i]

    def mm(self) -> tuple[float, float]:
        return (round(self.ends[0].x * MM, 1), round(self.ends[1].x * MM, 1))


class Id:
    def __init__(self, v: int) -> None:
        self.v = v


class Wall:
    def __init__(self, n: int, curve: Seg) -> None:
        self.Id = Id(n)
        self.curve = curve
        self.joins = [True, True]

    class _Type:
        Name = "Wall"

    def GetType(self) -> Any:  # noqa: N802
        return self._Type


class World:
    """A model of walls whose joined ends follow the wall they are joined to (what moved the
    pieces of a split at several points in Revit)."""

    def __init__(self, curve: Seg, drag: bool = True) -> None:
        self.walls: dict[int, Wall] = {}
        self.next = 100
        self.drag = drag
        self.copied_from: list[tuple[float, float]] = []
        self.on_regenerate: list[Any] = []
        self.original = self.add(curve)

    def add(self, curve: Seg) -> Wall:
        w = Wall(self.next, curve)
        self.walls[self.next] = w
        self.next += 1
        return w

    # doc
    def GetElement(self, i: Id) -> Wall:  # noqa: N802
        return self.walls[i.v]

    def Regenerate(self) -> None:  # noqa: N802
        if self.on_regenerate:
            self.on_regenerate.pop(0)(self)

    # what the script calls
    def copy_element(self, _doc: Any, i: Id, _v: Any) -> list[Id]:
        src = self.walls[i.v]
        self.copied_from.append(src.curve.mm())
        w = self.add(Seg(*src.curve.mm()))
        w.joins = list(src.joins)
        return [w.Id]

    def set_curve(self, el: Wall, c: Seg) -> None:
        old = el.curve
        el.curve = c
        if not self.drag:
            return
        for w in self.walls.values():
            if w is el:
                continue
            for end in (0, 1):
                for k in (0, 1):
                    if (
                        w.joins[end]
                        and el.joins[k]
                        and w.curve.GetEndPoint(end).DistanceTo(old.GetEndPoint(k)) < 1e-9
                    ):
                        ends = list(w.curve.mm())
                        ends[end] = round(c.GetEndPoint(k).x * MM, 1)
                        w.curve = Seg(*ends)


def _split_into(world: World) -> Any:
    tree = ast.parse(_text("reshape_elements"))
    wanted = [
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name in ("same_curve", "split_into")
    ]
    assert len(wanted) == 2
    module = ast.Module(body=wanted, type_ignores=[])

    class ETU:
        CopyElement = staticmethod(world.copy_element)

    class WallUtils:
        @staticmethod
        def IsWallJoinAllowedAtEnd(w: Wall, end: int) -> bool:  # noqa: N802
            return w.joins[end]

        @staticmethod
        def DisallowWallJoinAtEnd(w: Wall, end: int) -> None:  # noqa: N802
            w.joins[end] = False

        @staticmethod
        def AllowWallJoinAtEnd(w: Wall, end: int) -> None:  # noqa: N802
            w.joins[end] = True

    class XYZ:
        Zero = P(0.0)

    ns: dict[str, Any] = {
        "doc": world,
        "MM": MM,
        "XYZ": XYZ,
        "Wall": Wall,
        "WallUtils": WallUtils,
        "ElementTransformUtils": ETU,
        "iid": lambda x: x.v,
        "curve_of": lambda el: el.curve,
        "set_curve": world.set_curve,
    }
    exec(compile(module, "reshape_elements.py", "exec"), ns)  # noqa: S102 - the script's own functions
    return ns["split_into"]


PIECES = [(1000.0, 3000.0), (3000.0, 5000.0), (5000.0, 7000.0)]


def test_a_split_at_two_points_lays_every_piece_where_it_belongs() -> None:
    """The acceptance case: a wall 1000..7000 split at 3000 and 5000 (joined ends follow)."""
    world = World(Seg(1000.0, 7000.0))
    split_into = _split_into(world)
    made = split_into(world.original, [Seg(*p) for p in PIECES])
    assert len(made) == 2
    laid = sorted(w.curve.mm() for w in world.walls.values())
    assert laid == PIECES
    assert world.original.curve.mm() == PIECES[0]
    # every copy is taken from the untouched element, and the joins come back afterwards
    assert world.copied_from == [(1000.0, 7000.0), (1000.0, 7000.0)]
    assert all(w.joins == [True, True] for w in world.walls.values())


def test_a_piece_moved_by_a_join_after_the_split_is_laid_again() -> None:
    world = World(Seg(1000.0, 7000.0), drag=False)

    def shift_last(w: World) -> None:
        last = max(w.walls)
        w.walls[last].curve = Seg(7000.0, 9000.0)

    # first regenerate: after laying; the second one (joins allowed again) moves the last piece
    world.on_regenerate = [lambda w: None, shift_last]
    split_into = _split_into(world)
    split_into(world.original, [Seg(*p) for p in PIECES])
    assert sorted(w.curve.mm() for w in world.walls.values()) == PIECES


def test_a_piece_that_never_stays_refuses_the_split_with_the_way() -> None:
    world = World(Seg(1000.0, 7000.0), drag=False)
    stuck = Seg(7000.0, 9000.0)

    def keep_moving(w: World) -> None:
        w.walls[max(w.walls)].curve = stuck
        w.on_regenerate.append(keep_moving)

    world.on_regenerate = [lambda w: None, keep_moving]
    split_into = _split_into(world)
    with pytest.raises(ValueError, match="split at one point per call"):
        split_into(world.original, [Seg(*p) for p in PIECES])


# -- script text ------------------------------------------------------------------------------


def test_create_roof_passes_the_out_model_curve_array_as_a_strong_box() -> None:
    code = _code("create_roof")
    assert "from System.Runtime.CompilerServices import StrongBox" in code
    assert "NewFootPrintRoof(footprint, lv, roof_type, mapping_box)" in code
    assert "StrongBox[ModelCurveArray](ModelCurveArray())" in code
    assert "import clr" not in code  # refused by the import guard


def test_get_curtain_grid_reads_the_ref_grid_lines_through_two_boxes() -> None:
    code = _code("get_curtain_grid")
    assert "GetRefGridLines(u_box, v_box)" in code
    assert "GetRefGridLines()" not in code
    assert code.count("StrongBox[ElementId](ElementId.InvalidElementId)") == 2


def test_get_curtain_grid_lets_the_page_win_over_the_counts() -> None:
    code = _code("get_curtain_grid")
    assert "result.update(summary)" not in code
    assert code.index("result = dict(summary)") < code.index("result.update(page(")
    assert 'result["counts"]' in code


def test_edit_wall_profile_creates_the_sketch_instead_of_asking_for_edit_profile() -> None:
    code = _code("edit_wall_profile")
    assert "CreateProfileSketch()" in code
    assert "IsElementWithoutSketch" not in code
    assert "StartWithNewSketch" not in code
    assert "use Edit Profile once in Revit" not in code
    # the sketch is made in a first pass, before the edit scope starts on it
    assert '["sketch", "edit"]' in code
    assert code.count("with tx(") == 1


def test_edit_curtain_grid_names_the_mullions_a_segment_removal_would_delete() -> None:
    code = _code("edit_curtain_grid")
    remove = code[code.index('elif operation == "remove_segments":') :]
    assert remove.index("carry mullions") < remove.index("with tx(")
    assert "delete_elements" in remove
    assert "ChangePanelType" in code and "made for curtain walls" in code
