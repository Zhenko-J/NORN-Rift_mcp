# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Tools the server serves itself, declared by an M8 fragment (ADR-043, ``Fragment.served``).

The MCP signature (hence the input schema) comes from the fragment's ``Served.args``, with ``pid``
added when the handler talks to Revit. Errors come back as error answers, like every tool:
``RiftError`` with its code, ``OSError`` as ``WRITE_FAILED``, ``ValueError`` as ``BAD_REQUEST``.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from pydantic import Field

from ..errors import RiftError
from ..fragment import Served

Guarded = Callable[..., Awaitable[dict[str, Any]]]


def signature(spec: Served) -> inspect.Signature:
    params = [
        inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default=default,
            annotation=Annotated[kind, Field(description=description)],
        )
        for name, kind, default, description in spec.args
    ]
    if spec.revit:
        params.append(
            inspect.Parameter(
                "pid", inspect.Parameter.KEYWORD_ONLY, default=None, annotation=int | None
            )
        )
    if spec.content:
        # MCP content (an image, a list of items): no output schema, FastMCP converts it.
        return inspect.Signature(params)
    return inspect.Signature(params, return_annotation=dict[str, Any])


async def _answer(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


def make_tool(
    name: str, spec: Served, guarded: Guarded, hosts: tuple[str, ...] = ("revit",)
) -> Callable[..., Awaitable[Any]]:
    async def tool(**kwargs: Any) -> Any:
        pid = kwargs.pop("pid", None)
        try:
            if spec.revit:
                return await guarded(pid, lambda c: _answer(spec.handler(c, **kwargs)), hosts)
            return await _answer(spec.handler(**kwargs))
        except RiftError as exc:
            return {"ok": False, "error": exc.to_dict()}
        except OSError as exc:
            return {"ok": False, "error": {"code": "WRITE_FAILED", "message": str(exc)}}
        except ValueError as exc:
            return {"ok": False, "error": {"code": "BAD_REQUEST", "message": str(exc)}}

    tool.__name__ = name
    tool.__signature__ = signature(spec)  # type: ignore[attr-defined]
    return tool
