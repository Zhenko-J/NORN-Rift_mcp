# Gate 3 — Design

Date: 2026-11-12. References: `server/src/rift_mcp/fragment.py` (the contract), `server/src/rift_mcp/m8/core.py` (the model), `02-architecture.md` (templates), ADR-043.

## 1. The foundation delivered

| Element | File | Role |
|---|---|---|
| Wave | `registry.py` | `Wave` + `"M8"`, `WAVES` + `"M8"`, `CURRENT_WAVE = "M8"`, `WAVE_TITLES["M8"] = "beyond parity: see, know the API, every Revit year, the remaining gestures"`, `_shipped` ships M3, M7, M8 |
| Records | `spec.py` | `ToolSpec`, `PromptSpec`, `ResourceSpec`, `Risk`, `Status`, `Wave` (re-exported by `registry`) |
| Contract | `fragment.py` | `Fragment`, `Op`, `Served`, `PromptText`, `SelftestCheck`, `SelftestContext`, `SkipCheck`, constructors, `load_fragments`, `fragment_problems` |
| Package | `m8/__init__.py`, `m8/core.py` | fragments; `core` carries `list_scope_boxes` |
| Served tools | `tools/served.py` | signature and errors of the `Served` |
| C# discovery | `Rift.Scripting/Runs/ToolHandlerDiscovery.cs` | `[DiscoveredToolHandler]`, `ToolHandlerDiscovery.Create/Marked` |
| Host services | `Rift.Revit/Ops/RevitToolServices.cs`, `Rift.AutoCAD/Ops/AcadToolServices.cs` | what a discovered handler receives |
| Script | `Rift.Scripting/Tools/list_scope_boxes.py` | first M8 read |
| Assembler | `tools/assemble_m8.py` | `05-acceptance.md` and `CHANGELOG.md` from the domain files (integrator) |

## 2. Signatures

### Server

```python
# fragment.py
ArgSpec = tuple[str, Any, Any, str]                    # (name, type, default or REQUIRED, description)
LintRule = tuple[str, str, re.Pattern[str], str]       # (code, severity, pattern, message)

@dataclass(frozen=True)
class Op:            op: str; args: list[ArgSpec] = []; timeout_s: int = 120
                     document: Literal["none", "optional", "required"] = "none"
                     changes: Literal["none", "kept", "agreement"] = "none"
@dataclass(frozen=True)
class Served:        handler: Callable[..., Any]; args: list[ArgSpec] = []; revit: bool = True
                     content: bool = False    # may return MCP content (Image) instead of a dict
@dataclass(frozen=True)
class PromptText:    spec: PromptSpec; template: str; argument: str = "scope"
@dataclass
class SelftestContext: client: Any; title: str; stamp: str; sandbox: bool; write: bool; keep: bool
@dataclass(frozen=True)
class SelftestCheck: name: str; run: Callable[[SelftestContext], Awaitable[str]]; writes: bool = False
@dataclass(frozen=True)
class Fragment:
    domain: str; title: str
    tools: tuple[ToolSpec, ...] = (); args: Mapping[str, list[ArgSpec]] = {}
    ops: Mapping[str, Op] = {}; served: Mapping[str, Served] = {}
    prompts: tuple[PromptText, ...] = (); deletes: frozenset[str] = frozenset()
    excluded: Mapping[str, str] = {}; lifts: frozenset[str] = frozenset()
    merged_origins: Mapping[str, tuple[str, ...]] = {}
    read_paths: Mapping[str, tuple[str, tuple[str, ...]]] = {}
    lint_rules: tuple[LintRule, ...] = (); guard_rules: frozenset[str] = frozenset()
    selftest: tuple[SelftestCheck, ...] = (); to_check_in_revit: tuple[str, ...] = ()
    typed -> tuple[ToolSpec, ...]; overwriting -> frozenset[str]
    agreement_ops -> frozenset[str]; change_ops -> frozenset[str]

def read(name, toolset, description, *origin, hosts=("revit",), status="implemented") -> ToolSpec
def write(name, toolset, description, *origin, overwrites=False, deletes=False, hosts=..., status=...) -> ToolSpec
def operation(name, toolset, description, op, *origin, risk="ask", read_only=False, destructive=False, hosts=..., status=...) -> ToolSpec
def served(name, toolset, description, *origin, risk="ask", read_only=False, destructive=False, hosts=..., status=...) -> ToolSpec
def prompt(name, description, template, *origin, argument="scope") -> PromptText
def load_fragments(package="rift_mcp.m8") -> tuple[Fragment, ...]     # cached, sorted by module name
def fragment_problems(fragments) -> list[str]

# registry.py
FRAGMENTS: tuple[Fragment, ...]
# typed.py
PAGED: frozenset[str]                                  # tools whose limit is a page (1-5000)
# operations.py
DOCUMENT_REQUIRED: frozenset[str]; DOCUMENT_OPTIONAL: frozenset[str]
# selftest.py
def fragment_checks() -> tuple[Fragment, ...]
async def run_fragment_checks(report: Report, ctx: SelftestContext, fragment: Fragment) -> None
# tools/served.py
def make_tool(name, spec: Served, guarded, hosts=("revit",)) -> Callable[..., Awaitable[dict]]
```

### Add-in

```csharp
[AttributeUsage(AttributeTargets.Class)] public sealed class DiscoveredToolHandlerAttribute : Attribute { }
public static class ToolHandlerDiscovery
{
    IReadOnlyList<IToolHandler> Create<TServices>(Assembly assembly, TServices services, IEnumerable<string> reservedPrefixes);
    IReadOnlyList<IToolHandler> Create<TServices>(IEnumerable<Type> types, TServices services, IEnumerable<string> reservedPrefixes);
    IReadOnlyList<Type> Marked(Assembly assembly);     // ordered by full name
}
public sealed record RevitToolServices(FileLog Log, Func<RiftConfig> Config, RunQueryOp RunQuery, RunJournal Journal,
    Func<IScriptEngine> Engine, Func<IRunHost> RunHost, IReadOnlyList<string> ForbiddenRoots);
public sealed record AcadToolServices(FileLog Log, Func<RiftConfig> Config, RunQueryOp RunQuery, RunJournal? Journal,
    Func<IScriptEngine> Engine, Func<IRunHost> RunHost);
```

## 3. `list_scope_boxes`

- Arguments: `name` (part of the name, case ignored), `include_users` (false), `limit` (500, 1–5000), `offset` (0).
- Answer: `{scope_boxes: [{id, name, min_mm, max_mm, size_mm, rotation_deg, rotated, used_by?}], total, offset, limit, returned, truncated, next_offset, order: "name", include_users}`. `used_by`: `{views, levels, grids}`, each `{count, ids, truncated}` (parameters `VIEWER_VOLUME_OF_INTEREST_CROP` of views other than templates, `DATUM_VOLUME_OF_INTEREST` of levels and grids).
- Extent: bounding box of the model (`get_BoundingBox(None)`), hence axis-aligned for a rotated box; the angle comes from the horizontal edges of the geometry (`rotation_deg` in [0, 90[, `None` without an edge).
- Selftest: `core.list_scope_boxes_page` (one page, pagination fields present).

## 4. Test plan

| # | Test | Assertion |
|---|---|---|
| S1 | `test_m8.py::test_fragments_are_found_in_name_order_and_well_formed` | fragments sorted, `core` present, `fragment_problems == []`, `validate()` and `validate_surfaces()` pass, `CURRENT_WAVE == "M8"` |
| S2 | `test_m8.py::test_a_fragment_module_imports_only_the_fragment_module` | in a fresh interpreter, importing each fragment imports neither `registry`, nor `tools.typed`, nor `mode`, nor `lint`, nor `server`, nor `client` |
| S3 | `test_m8.py::test_every_typed_tool_has_its_arguments_and_its_script` | `ARGS`, `PAGED`, script present, conforming header (read, write, delete) |
| S4 | `test_m8.py::test_every_operation_is_routed_to_a_csharp_handler` | `OPS`, a `.cs` in `addin/src` carries the prefix; `mode` knows the operations that change |
| S5 | `test_m8.py::test_every_fragment_tool_is_served_with_its_annotations` | annotations, `expected_document` required and `dry_run` true by default for writes, prompts served |
| S6 | `test_m8.py::test_side_lists_take_in_every_fragment` | `DELETES`, `OVERWRITING_WRITES`, `DOCUMENT_CHANGES`, `EXCLUDED`, `lifts`, lint, `FIXED_READ_OPS` |
| S7 | `test_m8.py::test_every_fragment_has_its_test_file_and_its_plan_notes` | `test_m8_<domain>.py`, `acceptance/<domain>.md`, `changelog/<domain>.md` |
| S8 | `test_m8.py` (mechanics, synthetic fragment) | loader sorted, `_*` ignored, refusal without `FRAGMENT` or with a different name; nine fragment rules; shared operation or lint code refused; served tool and prompt served by the MCP server; errors of a served tool; operation that requires its document; selftest checks ok / skipped / failed |
| S9 | `test_m8_core.py` | `list_scope_boxes`: spec, arguments sent, served schema, selftest check |
| S10 | `ToolHandlerDiscoveryTests` | marked class found and routed, order by name, refusals (no constructor, empty prefix, overlapping prefix, not a handler, two equal prefixes) |
| S11 | `TypedToolTests`, `TypedToolConventionTests` | `list_scope_boxes.py` compiles, M7 conventions applied to M8 scripts |
| S12 | existing | `test_m7.py` counts the 196 tools outside M8; `test_registry.py` admits M8 among the shipped waves, the fragments' deletions and overwrites, the M8-wave `acad_*` tools; `test_selftest.py` does not run the fragment checks with its fake add-in |

## 5. Decisions we are least sure of

1. **Loading at import**: the fragments are loaded when `registry` (and `typed`, `mode`, `lint`, `operations`) are imported. A broken fragment prevents the server from starting. Chosen: fail loudly and early rather than serve a partial catalogue; the tests see it first.
2. **Import rule**: checked by a test in a subprocess rather than by a structure that would make it impossible; an agent that breaks it sees it at the first `pytest`.
3. **Generated listings**: shared by nature; the rule "regenerate after merge" replaces an impossible absence of conflict.
4. **`_common.py`**: stays shared. A new helper goes into the script; the integrator factors it out after merge if several domains copied it.
5. **Order of the C# handlers**: by full type name, after the built-in ones; two domains cannot share a prefix (refusal at add-in start-up, and `test_m8.py` checks that an operation prefix exists in the C# code).
6. **Fragment selftest checks**: they run in `rift-mcp selftest` after the foundation checks; the fake add-in of `test_selftest.py` does not know them, they are tested per domain with `run_fragment_checks`.
