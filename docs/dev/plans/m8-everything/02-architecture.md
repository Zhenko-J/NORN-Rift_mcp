# Gate 2 — Architecture: the fragments

Date: 2026-11-12. Read before writing: `registry.py`, `tools/typed.py`, `tools/typed_m7.py`, `tools/operations.py`, `tools/files.py`, `mode.py`, `lint.py`, `server.py`, `selftest.py`, `catalog.py`, `prompts_m7.py`; `ToolOp.cs`, `TypedToolCatalog.cs`, `TypedToolOp.cs`, `Host.cs`, `AcadHost.cs`, `Rift.Scripting.csproj`; `TypedToolTests.cs`, `TypedToolConventionTests.cs`, `test_m7.py`, `test_registry.py`, `test_selftest.py`; ADR-012, 032, 038, 042; the `m7-coverage` plan.

## Principle

No new execution mechanism: like M7, M8 goes through the existing paths (typed read, typed write, add-in operation, tool served by the server, prompt). What changes is **where a tool declares itself**. In M7, adding a tool touched `registry.py`, `typed_m7.py`, `server.py`, sometimes `mode.py`, `lint.py`, `operations.py`, `Host.cs` and test lists: ten parallel branches would have conflicted there. In M8, **a domain is a module** that declares everything it adds; the shared files discover it.

| Path | What the domain creates | What discovers it |
|---|---|---|
| Typed read (`auto`) | `read(...)` + `args[...]` in the fragment; `Tools/<name>.py` (`# rift-tool: read`) | registry (`TOOLS`, `FIXED_READ_OPS`), `typed.ARGS` and `typed.PAGED`, `server.py` (loop over `ARGS`), add-in (`Tools\*.py` resources), C# tests (`tools.json`) |
| Typed write (`never_auto`) | `write(...)` + `args[...]`; `Tools/<name>.py` (`# rift-tool: write`, or `write deletes`) | same, plus `OVERWRITING_WRITES` (`overwrites=True`), `typed.DELETES` and `mode.DELETES` (`Fragment.deletes`), `typed.READ_PATHS` |
| Add-in operation | `operation(...)` + `ops[name] = Op(...)`; a C# class `[DiscoveredToolHandler]` | `operations.OPS`, `DOCUMENT_REQUIRED`/`OPTIONAL`, `mode.DOCUMENT_CHANGES`/`AGREEMENT` (`Op.changes`); `ToolHandlerDiscovery` in `Host.cs` / `AcadHost.cs` |
| Tool served by the server | `served(...)` + `served[name] = Served(handler, args, revit, content)`; `content=True`: the handler may return MCP content (`Image`) instead of a dictionary | `server.py` (`tools/served.py`) |
| Prompt | `prompt(name, description, template)` in `prompts` | registry (`PROMPTS`), `server.py` |
| Lint rule | `lint_rules` (+ `guard_rules` lifted in Loki) | `lint.RULES`, `lint.GUARD_RULES` |
| Exclusion | `excluded`; `lifts` removes an existing exclusion | `registry.EXCLUDED` |
| Counterpart merged into an existing tool | `merged_origins` | `registry.TOOLS` |
| Acceptance check | `selftest` (`SelftestCheck`), `to_check_in_revit` | `selftest.py`, `tools/assemble_m8.py` |

## The server

### `rift_mcp/spec.py` (new)
`ToolSpec`, `PromptSpec`, `ResourceSpec`, `Risk`, `Status`, `Wave` (`Wave` gains `"M8"`). Module with no internal dependency: a fragment builds its `ToolSpec`s without importing the registry. `registry` re-exports all these names (`from rift_mcp.registry import ToolSpec` stays valid).

### `rift_mcp/fragment.py` (new)
- Records: `Fragment`, `Op`, `Served`, `PromptText`, `SelftestCheck`, `SelftestContext`, `SkipCheck`, `FragmentError`.
- Constructors: `read`, `write`, `operation`, `served`, `prompt` (wave `M8`, `implemented` by default).
- Argument types re-exported from `typed_m7`: `REQUIRED`, `PAGE`, `Ref`, `Refs`, `Ids`, `Point`, `Points`, `Connector`.
- `load_fragments(package="rift_mcp.m8")`: `pkgutil.iter_modules` sorted by name, `_*` modules ignored (shared helpers of the package), each module must define `FRAGMENT` whose `domain` is its name; cached (a single load per process).
- `fragment_problems(fragments)`: the rules specific to fragments (§ "Rules"), called by `registry.validate()`.

**Import rule**: a fragment module imports at the top only `rift_mcp.fragment` (and the standard library). `registry`, `tools.typed`, `mode`, `lint`, `server`… load the fragments during their own import: a fragment that imported them at the top would see them half-built. A handler or a check imports what it needs **inside the function**. `test_m8.py` checks it in a fresh interpreter.

### `rift_mcp/m8/` (new package)
`__init__.py` imports nothing. One module per domain: `core.py` (foundation), then `reliability.py`, `see.py`, `know.py`, `years.py`, `modelling.py`, `editing_annotation_views.py`, `settings_schedules_worksharing_documents.py`, `mep_structure.py`, `autocad.py`, `beyond.py`. A domain with a lot of server code puts it in `m8/_<domain>_*.py` (ignored by the loader, imported lazily by the fragment).

### Shared files changed once by the foundation (and never again for a tool)

| File | What it takes from the fragments |
|---|---|
| `registry.py` | `CURRENT_WAVE = "M8"`, title; `FRAGMENTS`; `TOOLS` + the fragments' tools (and `merged_origins` on existing tools); `FIXED_READ_OPS` + `tool:` of the `auto` tools; `OVERWRITING_WRITES` + `Fragment.overwriting`; `EXCLUDED` − `lifts` + `excluded`; `PROMPTS` + prompts; `validate()` calls `fragment_problems` and refuses an M8 tool that takes over a counterpart still excluded. |
| `tools/typed.py` | `ARGS` + `Fragment.args` (a name already taken is refused at import); `PAGED` (limit 1–5000); `DELETES` + `Fragment.deletes`; `READ_PATHS` + `Fragment.read_paths`. |
| `tools/operations.py` | `OPS` + `Fragment.ops`; `DOCUMENT_REQUIRED` (links + `Op.document == "required"`) and `DOCUMENT_OPTIONAL` decide on `expected_document` in the signature and the call. |
| `tools/served.py` (new) | signature from `Served.args` (+ `pid` if `revit`), errors as answers (`RiftError`, `OSError` → `WRITE_FAILED`, `ValueError` → `BAD_REQUEST`). |
| `mode.py` | `DELETES` + `Fragment.deletes`; `DOCUMENT_AGREEMENT` + `Op.changes == "agreement"`; `DOCUMENT_CHANGES` + `Op.changes != "none"`. |
| `lint.py` | `RULES` + `Fragment.lint_rules` (code already taken by RIFT refused); `GUARD_RULES` + `Fragment.guard_rules`. |
| `server.py` | typed tools and operations: already registered from `ARGS` and `OPS`; in addition, served tools (`Fragment.served`) and the fragments' prompts. |
| `selftest.py` | after its own checks, those of the fragments (`<domain>.<name>`), a write only with `--write` on a SANDBOX copy; `run_fragment_checks` serves the domain tests. |

`catalog.py` has not changed: README, `tools.json`, schemas and permissions come out of the registry, hence out of the fragments.

### Rules (`fragment_problems` + `validate`)
- ADR-012 unchanged, applied to every M8 tool: `auto` only for a fixed read, read-only, non-destructive; destructive only `never_auto`; unique names; known wave; hosts; `acad_*` ⇔ AutoCAD only.
- An M8 tool is of wave `M8`, named `lower_snake_case`, of **a single kind**: typed (`remote_op == "tool:<name>"`, arguments in `args`), operation (`remote_op == "tool:<op>"` with `ops[name].op == <op>`, of the form `prefix.verb`), or served (`remote_op == "server.<name>"`, handler in `served`).
- The arguments never include what the server adds (`expected_document`, `dry_run`, `policy`, `allow_reference`, `timeout_s`, `pid`; `pid` only for a served tool); every argument is described; no duplicates.
- A typed read is `auto` and read-only; a typed write `never_auto`; a typed tool is never `ask`.
- `deletes` ⊆ typed writes of the fragment, built with `deletes=True`; their script starts with `# rift-tool: write deletes` (checked by `test_registry.py` and `test_m8.py`).
- An operation that changes a document (`Op.changes` `kept` or `agreement`) is `never_auto` and `document="required"`; an `auto` operation changes nothing.
- Lint codes `E###` (error) or `W###` (warning), unique within RIFT; `guard_rules` ⊆ codes of the fragment.
- Prompt: a template that formats with its single argument (literal braces doubled).
- An M8 tool does not take over a counterpart still in `EXCLUDED`: the fragment lifts it (`lifts`) first.

## The add-in

- **Scripts**: already discovered. `Rift.Scripting.csproj` embeds `Tools\*.py` (and `Tools\AutoCad\*.py`) by pattern; `TypedToolCatalog` reads the header of each resource; `TypedToolTests` and `TypedToolConventionTests` take their lists from `docs/pamphlet/tools.json` (copied into the test output). One more script = one more file. The conventions of the M7 scripts now also apply to M8-wave scripts.
- **C# operations**: `Rift.Scripting/Runs/ToolHandlerDiscovery.cs` (new) defines `[DiscoveredToolHandler]` and `ToolHandlerDiscovery.Create(assembly, services, reservedPrefixes)`. `Host.cs` (Revit) and `AcadHost.cs` (AutoCAD) build the built-in handlers, then **the marked classes of their assembly, sorted by full name**, then `TypedToolOp` (empty prefix, last). Refused before any service: a marked class that is not a concrete `IToolHandler`, without a constructor taking the host's services (`RevitToolServices`, `AcadToolServices`), an empty prefix or one without a trailing dot, a prefix equal to another or starting with another (built-in or discovered). No shared table to edit.
- A domain's C# code without Revit (pure decisions, formats): in `Rift.Scripting/<Domain>/` or `Rift.Core/<Domain>/`, to be tested by xUnit (`Rift.Tests` does not reference `Rift.Revit`).

## What an agent creates (and nothing else)

| Add… | Files created |
|---|---|
| (a) a typed read | `server/src/rift_mcp/m8/<domain>.py` (or one more entry in it); `addin/src/Rift.Scripting/Tools/<name>.py`; `server/tests/unit/test_m8_<domain>.py`; `docs/dev/plans/m8-everything/acceptance/<domain>.md`; `docs/dev/plans/m8-everything/changelog/<domain>.md` |
| (b) a typed write | the same; script `# rift-tool: write` (or `write deletes`) with a single transaction `with tx("<name>")` |
| (c) a C# operation | the server files of (a) without a script; `addin/src/Rift.Revit/Ops/<Name>Op.cs` (or `Rift.AutoCAD/Ops/`); its pure decisions in `addin/src/Rift.Scripting/<Domain>/…` and `addin/tests/Rift.Tests/<Name>Tests.cs` |
| (d) a tool served by the server | the server files of (a) without a script; long code in `server/src/rift_mcp/m8/_<domain>_<topic>.py` |
| (e) a prompt | a `prompts` entry in the fragment; a test in `test_m8_<domain>.py` |

Then **regenerate** (never edit by hand): `README.md` (table), `docs/pamphlet/tools.json`, `schemas.json`, `permissions.claude.json`, `index.html` (`RECIPE.md` gives the commands).

## What stays shared

| File | Why | Rule |
|---|---|---|
| Generated listings (`README.md` between the markers, `docs/pamphlet/*`) | come out of the whole registry | each branch regenerates them; at merge, on a conflict, take either side then **regenerate** |
| `addin/src/Rift.Scripting/Tools/_common.py` | prelude of all scripts | an agent adds nothing to it: it writes the helper in its script; a helper useful to several domains is flagged in `changelog/<domain>.md` for the integrator |
| `server.py` (`INSTRUCTIONS`, < 5,000 characters) | a single text for the client | the integrator writes it at the end; a domain proposes its sentence in `changelog/<domain>.md` |
| `docs/PROTOCOL.md`, `SECURITY.md`, `agents/first-session.md` | single documents | same: proposed in the domain's file, integrated at the end |
| `CHANGELOG.md`, `05-acceptance.md`, `00-status.md` | single documents | assembled by the integrator (`tools/assemble_m8.py --changelog`) |
| Core code (`client.py`, transport, `RequestRouter`, `Directory.Build.props`, `.csproj`, `rift.sln`) | `reliability` and `years` are shared code by nature | these two domains are merged **first**; `know` (toolsets enabled in session) may touch `server.py` and comes next; an image is already returned through `Served(content=True)` (`04-slices.md`) |

## End-to-end flow (example: `list_scope_boxes`)

1. Import of `rift_mcp.registry` → `load_fragments()` imports `rift_mcp.m8.core` → `FRAGMENT.tools` joins `TOOLS`; `tool:list_scope_boxes` joins `FIXED_READ_OPS`.
2. Import of `tools.typed` → `ARGS["list_scope_boxes"]` (name, `include_users`, `limit`, `offset`); `PAGED` bounds `limit`.
3. `build_server` → the typed tools loop registers `list_scope_boxes` (`auto`, `readOnlyHint`).
4. Call → `call_typed` → `op: tool {name: list_scope_boxes, inputs}` → `TypedToolOp` → `RunFixed` → `_common.py` + `list_scope_boxes.py` → `page(...)` → paged answer.
5. `rift-mcp selftest` → `core.list_scope_boxes_page`.

## Exact templates

### Fragment: `server/src/rift_mcp/m8/<domain>.py`

```python
# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``<domain>`` (ADR-043): <what the domain adds, in one sentence>."""

from __future__ import annotations

from typing import Any

from ..fragment import (
    PAGE,
    REQUIRED,
    Fragment,
    Op,
    Ref,
    Refs,
    SelftestCheck,
    SelftestContext,
    Served,
    operation,
    prompt,
    read,
    served,
    write,
)


async def _export_rows(client: Any, *, folder: str, overwrite: bool = False) -> dict[str, Any]:
    """A served tool: RIFT modules are imported inside the function (import rule)."""
    from ..tools import typed

    out = await typed.call_typed(client, "<a_read>", False, {"limit": 500})
    return {"ok": True, "rows": out["result"]["total"], "folder": folder}


async def _check_read(ctx: SelftestContext) -> str:
    from ..tools import typed

    out = await typed.call_typed(ctx.client, "<a_read>", False, {"limit": 1})
    assert "total" in out["result"], out["result"]
    return f"{out['result']['total']} item(s)"


FRAGMENT = Fragment(
    domain="<domain>",  # the module's name
    title="<short title>",
    tools=(
        read("<a_read>", "<toolset>", "<One or two sentences.>", "rvt-mcp:<tool>"),
        write("<a_write>", "<toolset>", "<Description.>", overwrites=True),
        write("<a_delete>", "<toolset>", "<Description.>", deletes=True),
        operation("<an_op>", "<toolset>", "<Description.>", "<prefix>.<verb>", risk="never_auto"),
        served("<a_served_tool>", "<toolset>", "<Description.>"),
    ),
    args={
        "<a_read>": [("category", str | None, None, "only this category")] + PAGE,
        "<a_write>": [("element", Ref, REQUIRED, "element id or name")],
        "<a_delete>": [("elements", Refs, REQUIRED, "element ids or names")],
    },
    ops={
        "<an_op>": Op(
            "<prefix>.<verb>",
            [("label", str, REQUIRED, "what the user calls it")],
            timeout_s=300,
            document="required",  # none | optional | required
            changes="agreement",  # none | kept | agreement
        ),
    },
    served={
        "<a_served_tool>": Served(
            _export_rows,
            [
                ("folder", str, REQUIRED, "absolute folder the user chose"),
                ("overwrite", bool, False, "replace an existing file"),
            ],
        ),
    },
    deletes=frozenset({"<a_delete>"}),
    prompts=(prompt("<a_prompt>", "<Description.>", "Steps for {scope}: 1. ... 2. ..."),),
    excluded={"rvt-mcp:<tool>": "<why RIFT does not take it over>"},
    lifts=frozenset(),  # e.g. {"rvt-mcp:revit_stairs"} when a tool takes it over
    lint_rules=(),  # (("E019", "error", re.compile(r"..."), "message"),)
    selftest=(SelftestCheck("<a_read>_page", _check_read),),
    to_check_in_revit=("<one point to check in Revit, observable and measured>",),
)
```

Only `domain` and `title` are required; a fragment declares only what it has. The real model is `m8/core.py`.

### Typed script: `addin/src/Rift.Scripting/Tools/<name>.py`

```python
# rift-tool: read
# <What the tool answers>. inputs: category, limit, offset
cat_ref = arg("category")
rows = []
for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
    if cat_ref and cat_name(el) != cat_ref:
        continue
    rows.append({"id": iid(el.Id), "name": name_of(el)})
result = page(rows, order="id", name="items")
```

```python
# rift-tool: write
# <What the tool changes>. inputs: element, value
el = element(arg("element", required=True))
value = clean_text(arg("value", required=True))
with tx("<name>"):
    el.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS).Set(value)
result = {"element": iid(el.Id), "value": value}
```

Conventions checked without Revit (`TypedToolTests`, `TypedToolConventionTests`): exact header on the first line (`# rift-tool: read`, `write`, `write deletes`); IronPython 3.4; allowed imports only (the `_common.py` prelude already imports `Autodesk.Revit.DB`, `System`, `json`, `re`, `math`); a read opens no transaction and changes neither the selection nor the active view; a read with `limit` answers through `page(`; a write reads its arguments before **a single** `with tx("<name>")`; a creation in a loop lists through `listed(`; the result is a dictionary; lengths in mm (`MM`, `pt_mm(`); text written into the model passed through `clean_text(`; neither `System.IO`, nor `raise Exception(`, nor a bare `raise`; no member outside undo (`PublishCoordinates`, `Reload`, `Unload`, `LoadFrom`…); neither opening nor closing a document; `ValueError` with a clear message when an argument does not resolve.

### C# operation: `addin/src/Rift.Revit/Ops/<Name>Op.cs`

```csharp
// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Threading;

using Rift.Core.Protocol;
using Rift.Scripting.Runs;

namespace Rift.Revit.Ops;

/// <summary>ADR-043, domain beyond: <c>snapshot.take</c> and <c>snapshot.compare</c>.</summary>
[DiscoveredToolHandler]
internal sealed class SnapshotOp : IToolHandler
{
    private readonly RevitToolServices _services;

    public SnapshotOp(RevitToolServices services) => _services = services;

    public string Prefix => "snapshot.";

    public IEnumerable<string> Names => new[] { "snapshot.take", "snapshot.compare" };

    /// <summary>False only for a name that never changes a document (ADR-039).</summary>
    public bool MayWrite(string name, RequestEnvelope request) => false;

    public JsonNode? Execute(string name, RequestEnvelope request, IProgress<(int Percent, string Message)> progress, CancellationToken cancellation)
    {
        // request.Args["inputs"] carries the tool's arguments; refuse with
        // new OperationException(ErrorCodes.BadRequest, "...", refused: true).
        throw new NotImplementedException();
    }
}
```

AutoCAD: same thing in `addin/src/Rift.AutoCAD/Ops/`, constructor `(AcadToolServices services)`.

### Domain test: `server/tests/unit/test_m8_<domain>.py`

```python
# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""M8 fragment ``<domain>`` (ADR-043): <what these tests prove>."""

from __future__ import annotations

from test_tools import LEASE_OK, FakeAddin, _client

from rift_mcp.registry import get
from rift_mcp.tools import typed


def test_a_read_is_a_fixed_read() -> None:
    spec = get("<a_read>")
    assert (spec.wave, spec.risk, spec.read_only) == ("M8", "auto", True)


async def test_a_read_sends_its_inputs() -> None:
    addin = FakeAddin()
    addin.answer("lease", LEASE_OK)
    page = {"items": [], "total": 0, "next_offset": None}
    addin.answer(
        "tool", {"status": "ok", "result": {"tool": "<a_read>", "result": page, "run": {}}}
    )
    await typed.call_typed(_client(addin), "<a_read>", False, {"category": "Walls"})
    assert addin.calls[1]["args"]["inputs"] == {"category": "Walls"}
```

`test_m8.py` already checks, for each fragment: shape of the fragment, import rule, arguments and script (header included), C# handler found by its prefix, served annotations, `expected_document` and `dry_run` of writes, served prompts, side lists, presence of `test_m8_<domain>.py`, `acceptance/<domain>.md`, `changelog/<domain>.md`, `tools.json` up to date, bounded pagination. The domain's file tests what is specific to the domain (arguments sent, refusals before sending, behaviour of the served handler, prompts, selftest checks with a fake add-in, lint).
