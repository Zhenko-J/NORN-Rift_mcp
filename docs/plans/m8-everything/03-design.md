# Porte 3 — Conception

Date : 2026-11-12. Références : `server/src/rift_mcp/fragment.py` (le contrat), `server/src/rift_mcp/m8/core.py` (le modèle), `02-architecture.md` (gabarits), ADR-043.

## 1. Le socle livré

| Élément | Fichier | Rôle |
|---|---|---|
| Vague | `registry.py` | `Wave` + `"M8"`, `WAVES` + `"M8"`, `CURRENT_WAVE = "M8"`, `WAVE_TITLES["M8"] = "beyond parity: see, know the API, every Revit year, the remaining gestures"`, `_shipped` livre M3, M7, M8 |
| Enregistrements | `spec.py` | `ToolSpec`, `PromptSpec`, `ResourceSpec`, `Risk`, `Status`, `Wave` (réexportés par `registry`) |
| Contrat | `fragment.py` | `Fragment`, `Op`, `Served`, `PromptText`, `SelftestCheck`, `SelftestContext`, `SkipCheck`, constructeurs, `load_fragments`, `fragment_problems` |
| Paquet | `m8/__init__.py`, `m8/core.py` | fragments ; `core` porte `list_scope_boxes` |
| Outils servis | `tools/served.py` | signature et erreurs des `Served` |
| Découverte C# | `Rift.Scripting/Runs/ToolHandlerDiscovery.cs` | `[DiscoveredToolHandler]`, `ToolHandlerDiscovery.Create/Marked` |
| Services d'hôte | `Rift.Revit/Ops/RevitToolServices.cs`, `Rift.AutoCAD/Ops/AcadToolServices.cs` | ce qu'un gestionnaire découvert reçoit |
| Script | `Rift.Scripting/Tools/list_scope_boxes.py` | première lecture M8 |
| Assembleur | `tools/assemble_m8.py` | `05-acceptance.md` et `CHANGELOG.md` depuis les fichiers de domaine (intégrateur) |

## 2. Signatures

### Serveur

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

- Arguments : `name` (partie du nom, casse ignorée), `include_users` (faux), `limit` (500, 1–5000), `offset` (0).
- Réponse : `{scope_boxes: [{id, name, min_mm, max_mm, size_mm, rotation_deg, rotated, used_by?}], total, offset, limit, returned, truncated, next_offset, order: "name", include_users}`. `used_by` : `{views, levels, grids}`, chacun `{count, ids, truncated}` (paramètres `VIEWER_VOLUME_OF_INTEREST_CROP` des vues hors gabarits, `DATUM_VOLUME_OF_INTEREST` des niveaux et quadrillages).
- Étendue : boîte englobante du modèle (`get_BoundingBox(None)`), donc alignée sur les axes pour une zone tournée ; l'angle vient des arêtes horizontales de la géométrie (`rotation_deg` dans [0, 90[, `None` sans arête).
- Selftest : `core.list_scope_boxes_page` (une page, champs de pagination présents).

## 4. Plan de tests

| # | Test | Assertion |
|---|---|---|
| S1 | `test_m8.py::test_fragments_are_found_in_name_order_and_well_formed` | fragments triés, `core` présent, `fragment_problems == []`, `validate()` et `validate_surfaces()` passent, `CURRENT_WAVE == "M8"` |
| S2 | `test_m8.py::test_a_fragment_module_imports_only_the_fragment_module` | dans un interpréteur neuf, importer chaque fragment n'importe ni `registry`, ni `tools.typed`, ni `mode`, ni `lint`, ni `server`, ni `client` |
| S3 | `test_m8.py::test_every_typed_tool_has_its_arguments_and_its_script` | `ARGS`, `PAGED`, script présent, en-tête conforme (lecture, écriture, suppression) |
| S4 | `test_m8.py::test_every_operation_is_routed_to_a_csharp_handler` | `OPS`, un `.cs` de `addin/src` porte le préfixe ; `mode` connaît les opérations qui changent |
| S5 | `test_m8.py::test_every_fragment_tool_is_served_with_its_annotations` | annotations, `expected_document` requis et `dry_run` vrai par défaut pour les écritures, prompts servis |
| S6 | `test_m8.py::test_side_lists_take_in_every_fragment` | `DELETES`, `OVERWRITING_WRITES`, `DOCUMENT_CHANGES`, `EXCLUDED`, `lifts`, lint, `FIXED_READ_OPS` |
| S7 | `test_m8.py::test_every_fragment_has_its_test_file_and_its_plan_notes` | `test_m8_<domaine>.py`, `recette/<domaine>.md`, `changelog/<domaine>.md` |
| S8 | `test_m8.py` (mécanique, fragment synthétique) | chargeur trié, `_*` ignoré, refus sans `FRAGMENT` ou nom différent ; neuf règles de fragment ; opération ou code de lint partagés refusés ; outil servi et prompt servis par le serveur MCP ; erreurs d'un outil servi ; opération qui exige son document ; contrôles de selftest ok / ignoré / échoué |
| S9 | `test_m8_core.py` | `list_scope_boxes` : spec, arguments envoyés, schéma servi, contrôle de selftest |
| S10 | `ToolHandlerDiscoveryTests` | classe marquée trouvée et routée, ordre par nom, refus (sans constructeur, préfixe vide, préfixe chevauchant, pas un gestionnaire, deux préfixes égaux) |
| S11 | `TypedToolTests`, `TypedToolConventionTests` | `list_scope_boxes.py` compile, conventions M7 appliquées aux scripts M8 |
| S12 | existants | `test_m7.py` compte les 196 outils hors M8 ; `test_registry.py` admet M8 dans les vagues livrées, les suppressions et écrasements des fragments, les outils `acad_*` de vague M8 ; `test_selftest.py` ne joue pas les contrôles de fragments avec son faux add-in |

## 5. Décisions dont on est le moins sûr

1. **Chargement à l'import** : les fragments sont chargés quand `registry` (et `typed`, `mode`, `lint`, `operations`) s'importent. Un fragment cassé empêche le serveur de démarrer. Choisi : échouer fort et tôt plutôt que servir un catalogue partiel ; les tests le voient avant.
2. **Règle d'import** : vérifiée par un test en sous-processus plutôt que par une structure qui la rendrait impossible ; un agent qui l'enfreint le voit au premier `pytest`.
3. **Listings générés** : partagés par nature ; la règle « régénérer après fusion » remplace une impossible absence de conflit.
4. **`_common.py`** : reste partagé. Une aide nouvelle va dans le script ; l'intégrateur factorise après fusion si plusieurs domaines l'ont copiée.
5. **Ordre des gestionnaires C#** : par nom complet de type, après les intégrés ; deux domaines ne peuvent pas partager un préfixe (refus au démarrage de l'add-in, et `test_m8.py` vérifie qu'un préfixe d'opération existe dans le code C#).
6. **Contrôles de selftest des fragments** : ils s'exécutent dans `rift-mcp selftest` après les contrôles du socle ; le faux add-in de `test_selftest.py` ne les connaît pas, ils sont testés par domaine avec `run_fragment_checks`.
