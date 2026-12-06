# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``core`` (ADR-043): the socle of the wave, and the first tool written the M8 way.

``list_scope_boxes`` is a typed read like M7's: its arguments here, its script in
``addin/src/Rift.Scripting/Tools/Organisation/list_scope_boxes.py``, its tests in
``server/tests/unit/test_domain_core.py``. Nothing of it is written in a shared file.
"""

from __future__ import annotations

from ..fragment import PAGE, Fragment, SelftestCheck, SelftestContext, read


async def _scope_boxes_page(ctx: SelftestContext) -> str:
    """One page of scope boxes, with the pagination fields of every M7/M8 list."""
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "list_scope_boxes", False, {"limit": 1})
    page = out["result"]
    assert isinstance(page, dict), page
    assert "scope_boxes" in page and "total" in page and "next_offset" in page, sorted(page)
    return f"{page['total']} scope box(es), read one page at a time"


FRAGMENT = Fragment(
    domain="core",
    title="the M8 socle: fragments discovered by the registry, and list_scope_boxes",
    tools=(
        read(
            "list_scope_boxes",
            "organisation",
            "Scope boxes with their name and extents in mm (minimum, maximum and size of their "
            "bounding box), paged; optionally the views, levels and grids that use each one.",
        ),
    ),
    args={
        "list_scope_boxes": [
            (
                "name",
                str | None,
                None,
                "only the scope boxes whose name contains this text (case ignored)",
            ),
            (
                "include_users",
                bool,
                False,
                "list the views, levels and grids that use each scope box (ids capped by limit)",
            ),
        ]
        + PAGE,
    },
    selftest=(SelftestCheck("list_scope_boxes_page", _scope_boxes_page),),
    to_check_in_revit=(
        "list_scope_boxes on a project with two scope boxes, one rotated: names, ids and the "
        "bounding box in mm match Revit's properties (a rotated box reports its axis-aligned "
        "extents, `rotated: true`).",
        "list_scope_boxes include_users: a plan whose Scope Box parameter names a box, and a grid "
        "limited by it, are listed under that box.",
    ),
)
