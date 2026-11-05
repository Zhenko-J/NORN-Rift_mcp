# Porte 3 — Conception

Date : 2026-11-05. Références : arguments complets dans `server/src/rift_mcp/tools/typed_m7.py` (tirés de la note A § 2 avec les arbitrages de la porte 2) ; descriptions dans la note A § 6.2 ; API dans la note B ; gardes dans la note C ; conventions et recette dans la note D.

## 1. Le catalogue M7 : 90 outils, 7 prompts

| Chemin | Nombre | Outils |
|---|---|---|
| Lecture typée `auto` | 36 | `list_rooms`, `get_room_boundaries`, `get_room_finishes`, `list_areas`, `find_empty_tags`, `find_undimensioned_elements`, `list_keynotes`, `get_element_geometry`, `measure_distance`, `find_elements_in_volume`, `find_overlapping_elements`, `find_clashes`, `cast_ray`, `list_worksets`, `list_phases`, `list_groups`, `list_assemblies`, `list_selection_sets`, `get_selection`, `list_revisions`, `get_project_coordinates`, `get_model_statistics`, `get_sheet_layout`, `list_export_setups`, `analyze_view_names`, `get_material_quantities`, `get_element_relationships`, `audit_families`, `list_links`, `list_rebar`, `list_structural_loads`, `get_structural_joins`, `list_mep_systems`, `get_mep_connectors`, `find_mep_disconnects`, `get_panel_schedule` |
| Écriture typée `never_auto` | 47 | `create_level`, `create_grid`, `create_wall`, `create_floor`, `create_ceiling`, `create_roof`, `place_family_instance`, `transform_elements`, `join_elements`, `hide_elements`, `change_element_type`, `create_group`, `set_element_phase`, `set_element_workset`, `create_room`, `create_room_separator`, `create_area`, `tag_elements`, `create_text_note`, `create_dimension`, `create_detail_lines`, `create_filled_region`, `set_element_keynote`, `save_selection_set`, `create_revision`, `set_sheet_revisions`, `set_project_info`, `set_project_base_point`, `create_view`, `create_callout`, `set_view_properties`, `duplicate_sheet`, `arrange_viewports`, `create_sheet_set`, `set_material_properties`, `set_material_assets`, `import_cad`, `acquire_shared_coordinates`, `create_column`, `create_beam`, `create_foundation`, `create_rebar`, `set_structural_load`, `create_mep_segment`, `create_mep_fitting`, `connect_mep_elements`, `set_mep_system` |
| Opération add-in | 4 | `export_views` (`export.views`, `ask`), `link_model` (`link.create`, `never_auto`), `reload_link` (`link.reload`, `never_auto`, accord Heimdall), `unload_link` (`link.unload`, `never_auto`, `destructive`, accord Heimdall) |
| Outil servi par le serveur | 3 | `export_elements_csv` (`ask` : `find_elements` + `get_element_parameters`, fichier CSV/JSON), `export_shared_parameters` (`ask` : `list_shared_parameters`, fichier `.txt` au format Revit), `list_recent_documents` (`ask` : lit `Revit.ini`) |
| Prompts | 7 | `clash_review`, `data_roundtrip`, `naming_normalization`, `room_documentation`, `sheet_set`, `takeoff_report`, `view_cleanup` |

`OVERWRITING_WRITES` gagne : `transform_elements`, `join_elements`, `hide_elements`, `change_element_type`, `set_element_phase`, `set_element_workset`, `set_element_keynote`, `save_selection_set`, `set_sheet_revisions`, `set_project_info`, `set_project_base_point`, `set_view_properties`, `arrange_viewports`, `create_sheet_set`, `set_material_properties`, `set_material_assets`, `acquire_shared_coordinates`, `set_structural_load`, `connect_mep_elements`, `set_mep_system`, `create_room` (renumérote avec `all_enclosed`).

`EXCLUDED` gagne : `rvt-mcp:revit_publish_coordinates_to_link`, `revit_project_point_onto_face`, `revit_export_gbxml`, `revit_detect_firm_profile`, `revit_resolve_history_identity`, `revit_analyze_usage_patterns` (motifs de la note A § 7 point 10 et de la note C). `pyrevit:place_family` en sort.

Contreparties (`origin`) : celles du tableau de la note A § 1 ; un outil cite toutes les contreparties fusionnées en lui. Les outils existants étendus citent les contreparties fusionnées en eux (`find_elements` ← `revit_get_link_elements`, etc.). Contrôle mécanique : chaque outil de `rvtmcp_tools.json` est cité par un outil, un prompt ou `EXCLUDED` ; la liste de référence (noms seuls, 233) est copiée dans `server/tests/data/rvtmcp_tool_names.txt` (noms publics d'un projet Apache-2.0, pas de donnée privée).

## 2. Signatures

### Serveur

```python
# registry.py
Wave = Literal["M1", "M2", "M3", "M4", "M6", "M7"]
CURRENT_WAVE: Wave = "M7"
def _shipped(wave: Wave) -> Status: ...           # "implemented" pour M3 et M7
def _op_m7(name, toolset, description, op, *origin, risk="ask", destructive=False) -> ToolSpec: ...
COSTLY_READS: frozenset[str]                      # lectures qui exigent offset ou budget_s
def validate(tools=TOOLS) -> None: ...            # + COSTLY_READS ⊆ outils dont ARGS a offset ou budget_s

# tools/typed.py
ARGS.update(typed_m7.M7_ARGS)
COSTLY_LIMIT = 5000
def check_paths(name: str, inputs: dict[str, Any]) -> None: ...   # import_cad.path : absolu, .dwg/.dxf, existe, pas \\?\ ni URL
def check_budget(inputs: dict[str, Any], timeout_s: int) -> None: ...  # budget_s < timeout_s - 5, limit <= 5000, offset >= 0

# tools/files.py (nouveau)
async def export_elements_csv(client, *, category, folder, name=None, view=None, rules=None,
                              parameters=None, format="csv", overwrite=False, ...) -> dict: ...
async def export_shared_parameters(client, *, folder, name=None, overwrite=False, ...) -> dict: ...
def list_recent_documents(limit: int = 20, ini_paths: list[Path] | None = None) -> dict: ...
def safe_output(folder: str, stem: str, ext: str, overwrite: bool) -> Path: ...  # mêmes règles qu'ExportPaths

# mode.py
DOCUMENT_AGREEMENT |= {"link.reload", "link.unload"}
AGREEMENT_THRESHOLD = 1000
def large_change(result: dict[str, Any]) -> int | None: ...   # added + modified de l'essai à blanc, si > seuil
```

### Add-in

```python
# _common.py (aides ajoutées ; noms sans collision avec l'existant)
def pt(v, z=0.0) -> XYZ                 # [x, y] ou [x, y, z] mm -> XYZ pieds
def pt_mm(xyz) -> list                  # XYZ -> [x, y, z] mm arrondis 0,1
def pts(values) -> list                 # liste de XYZ
def curve_loop(points, closed=True) -> CurveLoop
def lines(points, closed=False) -> list # Line.CreateBound successives, segments nuls refusés
def level(ref=None, z_mm=None) -> Level # par id/nom, ou le plus proche sous z
def phase(ref) -> Phase
def type_of(ref, family=None, category=None, cls=None) -> ElementType
def symbol(ref, family=None, category=None) -> FamilySymbol   # activé (Activate + Regenerate dans la transaction appelante)
def page(items, key=None) -> dict       # tri stable, offset/limit, champs de pagination
class Budget(object): spent(), exhausted(), state()           # budget_s des lectures coûteuses
def clean_text(value, limit=2000) -> str
def ids_of(elements) -> list
def listed(ids, limit_listed=200) -> dict   # {count, ids, truncated}
```

```csharp
// LinkOp.cs (nouveau) : IToolHandler, Prefix "link.", Names link.create|reload|unload
// ExportOp.cs : + export.views (DWF, DWFx, DGN, FBX)
// ScriptPolicy.cs : public static readonly IReadOnlySet<string> OutsideUndoMembers
// DocumentOp.cs / LinkOp.cs : refus AGENT_CONFLICT (ADR-019) avant save, close, sync, link.*
```

## 3. Pile d'appels (outil typé M7)

`MCP call` → `typed.make_tool(name)` → `guarded(pid, call_typed)` → `check_paths` / `check_budget` → `client.call("tool", {name, inputs, dry_run…})` → `mode.before` (Heimdall : essai à blanc requis, accord sur suppression, écrasement, seuil) → pipe → `TypedToolOp.Execute` → `RunFixed` (lecture) ou `RunFixedModify` (écriture) → script `_common.py` + corps → `result` → reçu → `mode.after` (retient l'essai à blanc et ce qu'il annonce) → réponse.

## 4. Conventions des scripts (testées sans Revit)

Les conventions C1 à C17 de la note D, appliquées à **tous** les scripts M7 et aux anciens quand elles ne les cassent pas. Test générique `TypedToolConventionTests.cs` : une théorie par convention, paramétrée sur les scripts. Retenues : C5 (arguments obligatoires lus avant `with tx(`), C6 (lecture sans sélection ni vue active), C7 (création en boucle → `limit_listed`), C8 (lecture à `limit` → `offset`, `truncated`, `next_offset` : via `page(`), C10 (pas d'API retirée), C12 (pas d'exception nue), C13 (résultat dictionnaire, scripts M7), C14 (longueurs en mm), C15 (pas d'ouverture ni de fermeture de document), C16 (un seul `with tx(`), et « aucun `System.IO` ni membre hors annulation dans un script livré » (note C § 3.1). C11 (suppression ⇔ `write deletes`) n'est pas appliquée telle quelle : `mode.DELETES` compte cinq outils dont trois sans l'en-tête ; c'est signalé, pas changé (aucun retrait non demandé).

## 5. Plan de tests (assertions écrites avant le code)

| # | Test | Assertion |
|---|---|---|
| T1 | `test_registry.py` | `validate()` passe ; `CURRENT_WAVE == "M7"` ; 196 outils ; aucun `designed` ; `COSTLY_READS` ont `offset` ou `budget_s` dans `ARGS` |
| T2 | `test_m7.py::test_every_rvtmcp_tool_has_a_fate` | chaque nom de `rvtmcp_tool_names.txt` est cité par un `ToolSpec.origin`, un `PromptSpec.origin` ou `EXCLUDED` |
| T3 | `test_m7.py::test_every_typed_m7_tool_has_args_and_a_script` | pour tout `ToolSpec` M7 de `remote_op` `tool:<nom>` : `ARGS[nom]` existe et `addin/src/Rift.Scripting/Tools/<nom>.py` existe, en-tête cohérent avec `read_only` |
| T4 | `test_m7.py::test_writes_require_expected_document_and_reads_are_auto` | schéma : écritures M7 avec `expected_document` requis et `dry_run` par défaut vrai ; lectures `readOnlyHint` |
| T5 | `test_m7.py::test_pagination_bounds` | `offset` négatif ou `limit` > 5000 → `BAD_REQUEST` avant envoi ; `budget_s >= timeout_s - 5` → `BAD_REQUEST` |
| T6 | `test_m7.py::test_import_cad_path_rules` | relatif, `\\?\`, URL, `.rvt`, inexistant → `BAD_REQUEST` ; `.dwg` absolu existant → envoyé |
| T7 | `test_m7.py::test_large_change_asks_in_heimdall` | essai à blanc `added: 1200` → conservation `CONFIRM_IN_CHAT` « 1200 » ; `added: 10` → gardé sans question ; Loki : jamais |
| T8 | `test_m7.py::test_link_ops_ask_and_refuse_without_mode` | `reload_link`/`unload_link` → `CONFIRM_IN_CHAT` en Heimdall ; Loki : passe |
| T9 | `test_m7.py::test_server_files` | `export_elements_csv` écrit un CSV des lignes lues (FakeAddin), refuse un dossier relatif et un fichier existant sans `overwrite` ; `export_shared_parameters` écrit l'en-tête `# This is a Revit shared parameter file.` et les lignes `PARAM` ; `list_recent_documents` lit un `Revit.ini` de fixture |
| T10 | `test_m7.py::test_prompts` | les 7 prompts sont servis et citent leurs outils |
| T11 | `TypedToolTests` | `Expected` et les écritures dérivés de `tools.json` (plus de liste figée) ; chaque script compile, n'importe que le permis |
| T12 | `TypedToolConventionTests` | les conventions du § 4 |
| T13 | `ScriptPolicyTests` | `PublishCoordinates`, `RelinquishOwnership` refusés en Heimdall à un script d'assistant, permis en Loki |
| T14 | `LinkOp` / `DocumentOp` | refus `AGENT_CONFLICT` testé sur la fonction pure de décision (pas de Revit) |
| T15 | `test_lint.py` | E015–E018, W007–W010 |

## 6. Décisions dont on est le moins sûr

1. **Liens hors transaction** : `RevitLinkType.Create/Reload/Unload` sous le groupe d'un run sont-ils refusés par Revit ? Choix : opérations hors groupe (`LinkOp`) ; si Revit les accepte sous groupe, rien n'est perdu (moins de garanties seulement côté annulation).
2. **`NewRooms2` et `max_created`** : le compte n'est connu qu'après création ; le script lève `ValueError` au-delà, ce qui annule le groupe : on paie la création avant le refus. Acceptable (essai à blanc).
3. **Orientation des coupes** (`ViewSection.CreateSection`) : la boîte est construite depuis deux points et une profondeur ; signe de `BasisZ` *à vérifier dans Revit*.
4. **Armatures** : `Rebar.CreateFromCurves` (sans crochets) en premier ; crochets refusés avec l'équivalent `run_modify` tant que la recette n'a pas validé `BarTerminationsData`.
5. **Charges** : seule la mise à jour d'une charge existante (`set_structural_load`) ; création en `run_modify` (références analytiques).
6. **Isolement temporaire** (`hide_elements temporary`) : `View.IsolateElementsTemporary` exige-t-il une transaction ? Le script l'appelle dans `with tx(` ; si Revit le refuse, `temporary: false` reste disponible.
7. **Seuil d'accord** à 1 000 éléments : arbitraire, réglable dans `config.json` côté serveur.
8. **Budget sans interruption d'appel** : un appel .NET long (`NewRooms2`, intersection de solides) n'est pas interrompu ; le budget est vérifié entre éléments.
9. **Exports DGN/DWF/FBX** : options par défaut seulement (et `setup` pour DGN) ; FBX exige une vue 3D.
10. **Volume du catalogue** : 196 outils exposés par défaut ; `--toolsets` disponible si le client souffre du contexte.
