# Status: tool catalogue, README and pamphlet

Opened on 2026-10-12. **Delivered on 2026-10-12** (brought forward from T4/T6, with no dependency on Revit): registry, generator, README table, `tools.json`, pamphlet, CI checks, ADR-027. Still to do: hook each new tool into the registry as the slices go, and `schemas` generated in T6.

Principle: **everything that lists tools is generated** from the server's `ToolSpec` registry, never written by hand. The registry is born in M1 T4 (already planned by `m1-read-only/03-design.md`); the generation of the README and the pamphlet is delivered in M1 T6.

## Coverage of the existing servers
- 2026-10-13: **approved** (except the 26 tools that overlap NORN FORGE/PRESS and `revit_drawing_layout`) → ADR-030; registry: `PromptSpec`, `ResourceSpec`, `EXCLUDED`, generated in the README and `tools.json`; `zenrvt` leftovers cleaned up on the workstation (MCP registration, data folder; private-terms list copied into the `rift` folder). Initial proposal: `01-coverage-2026-10-13.md` — fate of the 167 rvt-mcp tools and of `pyrevit:place_family` not cited by the registry (94 dismissed, of which 86 already by ADR-027 §4; 47 proposed for M2/M3; 26 to decide with NORN FORGE and PRESS), rvt-mcp prompts and resource to model, relationship with the hook the client guard hook, `zenrvt` leftovers. Done without waiting: origin of `export_image` completed (`revit_export_image`), `tools --check` green.

## One source, several outputs
- `server/src/rift_mcp/registry.py`: `ToolSpec` (`name, wave, toolset, risk, read_only, destructive, idempotent, description, input_model, remote_op, origin, status`), `FIXED_READ_OPS`, `validate()` (ADR-012 rule: `auto` only if `remote_op ∈ FIXED_READ_OPS`).
- `server/src/rift_mcp/catalog.py`: `to_document()` → canonical JSON; renderings `permissions --format claude`, `schemas`, README table.
- CLI: `rift-mcp tools --format json|md`, each output with `--check` in CI.
- Committed artefacts: README block between `<!-- tools:begin -->` and `<!-- tools:end -->`, `docs/pamphlet/tools.json`.
- `tools/gen_pamphlet.py` (stdlib only) → `docs/pamphlet/index.html`, standalone page in the "Z#D01" format. `designed` tools appear dimmed: the pamphlet says what runs and what is only designed (ADR-026 §7).

## Decisions to record in an ADR before the code
- **Naming**: RIFT namespace `<verb>_<noun>` without a `revit_` prefix. The rvt-mcp vocabulary is kept (verbs, millimetres, human category names); the `origin` field keeps the trace (`rvt-mcp:revit_list_sheets`, `pyrevit:list_levels`, `rift`).
- **Scope**: the workstation inventory shows 189 rvt-mcp tools out of 233 never called and free code far ahead. M3 stays template-centred; the ambition goes through the catalogue's `designed` status, not through code.

## Wave mapping (summary)
| Wave | RIFT tools | Sources |
|---|---|---|
| M1 | `get_context`, `run_query`, `audit_template`, `audit_template_write` | pyRevit extension (status, model, view, levels, code), rvt-mcp (target, view, template lists) |
| M2 | `run_modify`, `record_change`, `get_change_records`, `cancel_job` | `execute_revit_code` / `send_code_to_revit` in write mode, rvt-mcp change log |
| M3 | view templates, filters and overrides, parameters, schedules, sheets and title blocks, materials, families, element query/modification, lint, `survey`, `batch`, `result_ref` | rvt-mcp toolsets organization, graphics, parameters, schedule, sheets, materials, families, query, modify, delete, lint; pyRevit `color_splash`, `list_families`… |
| M4 | C# Roslyn, baked commands, multiple targets, exports, document lifecycle (`open` in `ask`, `save`/`close`/`sync` in `never_auto`), MCP prompts | toolsets meta, toolbaker, export; pyRevit `open/save/close/sync/launch` |
| later | element creation, rooms, annotation, links, geometry, structure, HVAC | 0 calls in the inventory |
