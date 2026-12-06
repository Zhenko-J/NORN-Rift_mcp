# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""A write Revit accepted is read back before it is reported as done.

These read the shipped scripts (they run only in Revit): ``Parameter.Set`` returning true does not
prove the value changed, a section may be built facing the other way, and a viewport changes size
on its sheet with the scale of its view. The behaviour itself is on the acceptance list.
"""

from __future__ import annotations

from scripts_dir import SCRIPTS


def _body(name: str) -> str:
    return (SCRIPTS / f"{name}.py").read_text(encoding="utf-8")


def test_set_param_reads_the_value_back() -> None:
    common = _body("_common")
    start = common.index("def set_param(p, value):")
    body = common[start : common.index("\ndef ", start + 1)]
    assert "old = param_raw(p)" in body and "new = param_raw(p)" in body
    # only a write that left the stored value as it was, while another one was asked, is refused:
    # writing the value a parameter already holds stays a success
    assert "same_raw(new, old) and not same_raw(want, old)" in body
    assert "the write had no effect" in body
    # a value string is parsed by Revit: what it stores is not known in advance, so not compared
    assert body.count("ok = p.SetValueString(value)") == 2


def test_writes_that_ignored_the_result_of_set_now_check_it() -> None:
    material = _body("assign_material_to_element")
    assert "if not p.Set(m.Id) or iid(p.AsElementId()) != iid(m.Id):" in material
    assert "\n        p.Set(m.Id)\n" not in material
    viewport = _body("set_viewport_properties")
    assert (
        "set_param(vp.get_Parameter(BuiltInParameter.VIEWPORT_DETAIL_NUMBER), number)" in viewport
    )


def test_a_section_reports_when_it_does_not_face_the_way_asked() -> None:
    body = _body("create_view")
    assert "v.ViewDirection.IsAlmostEqualTo(t.BasisZ.Negate(), 1e-3)" in body
    assert "the section does not look to the left of from_mm -> to_mm as asked" in body
    # CreateSection looks along +BasisZ and cuts at Min.Z: the cut is on the line, the depth beyond.
    assert "t.BasisZ = XYZ.BasisZ.CrossProduct(direction)" in body
    assert "box.Min = XYZ(-half, bottom_mm / MM, 0)" in body
    assert "box.Max = XYZ(half, top_mm / MM, depth)" in body


def test_a_scale_change_warns_about_the_sheet_the_view_is_on() -> None:
    body = _body("set_view_properties")
    assert "its viewport changed size with the scale" in body
    assert 'before[iid(v.Id)].get("scale") != after.get("scale")' in body
