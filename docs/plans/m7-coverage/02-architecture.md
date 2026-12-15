# Porte 2 — Architecture : la vague M7 sur la mécanique existante

Date : 2026-11-05. Lu avant d'écrire : `registry.py`, `tools/typed.py`, `tools/operations.py`, `mode.py`, `lint.py`, `server.py` ; `TypedToolCatalog.cs`, `TypedToolOp.cs`, `_common.py`, `_family.py`, `ExportOp.cs`, `DocumentOp.cs`, `ContextOp.cs`, `ScriptPolicy.cs`, `ImportGuard.cs`, `Coexistence.cs` ; `TypedToolTests.cs`, `test_typed.py`, `test_registry.py`, `test_family.py` ; ADR-012, 019, 027, 030, 032, 036, 037, 041 ; les quatre notes d'experts.

## Principe

Aucune nouvelle mécanique d'exécution : M7 est **une vague de contenu** sur les trois chemins qui existent déjà.

| Chemin | Ce qu'il porte en M7 | Ce qui change dans le chemin |
|---|---|---|
| Outil typé **lecture** (`# rift-tool: read`, chemin `run_query`, `auto`) | 36 lectures : pièces, surfaces, géométrie, organisation, feuilles, matériaux, relations, familles, liens, structure, MEP | Rien. Le prélude `_common.py` gagne des aides communes (points en mm, pagination, budget, texte assaini). |
| Outil typé **écriture** (`# rift-tool: write`, chemin `run_modify`, `never_auto`) | 47 écritures : création d'éléments, pièces, annotation, organisation, vues, feuilles, matériaux, import CAD, coordonnées, structure, MEP | Rien dans l'add-in. Côté serveur : seuil d'accord Heimdall sur les créations massives ; validation de chemin pour `import_cad`. |
| **Opération** M4 (`_op`, hors gardes de script, `ask` ou `never_auto`) | `export_views` (DWF, DWFx, DGN, FBX) dans `ExportOp` ; `link_model`, `reload_link`, `unload_link` dans un nouveau `LinkOp` ; côté serveur seul : `export_elements_csv`, `export_shared_parameters`, `list_recent_documents` | Un handler C# de plus (`LinkOp`) ; trois outils servis par le serveur sans nouvel op add-in (ils appellent des lectures typées puis écrivent ou lisent un fichier sur le poste). |
| **Prompt** MCP (`PromptSpec`) | 7 procédures guidées (les `workflow_*` de rvt-mcp) | Rien : textes de prompt dans `server.py`, entrées dans `PROMPTS`. |

Pourquoi les liens sont des opérations et non des scripts : `RevitLinkType.Create`, `Reload`, `Unload` exigent qu'aucune transaction ni groupe ne soit ouvert (expert B, *à vérifier dans Revit*), ne sont pas annulés par Revit, et lisent un fichier choisi par l'assistant (expert C) ; ils rejoignent donc `save`/`close`/`sync` : `never_auto`, accord Heimdall, pas d'essai à blanc, refus `AGENT_CONFLICT` si un autre agent est chargé. Pourquoi les exports DWF/DGN/FBX sont des opérations : les gardes de script annulent `FileExporting` pendant un run (`WriteGuard`), comme pour PDF/DWG.

## Ce que la fonctionnalité touche

### Serveur (`server/src/rift_mcp/`)

| Fichier | Changement |
|---|---|
| `registry.py` | `Wave` gagne `"M7"`, `CURRENT_WAVE = "M7"`, `WAVE_TITLES["M7"] = "everything a user does: model, rooms, annotation, geometry, organisation, sheets, links, structure, MEP"` ; `_shipped` livre M3 et M7 ; 90 `ToolSpec` (36 `_read`, 47 `_write`, 4 opérations add-in, 3 outils servis par le serveur) ; `FIXED_READ_OPS` + 36 ; `OVERWRITING_WRITES` + 21 ; `EXCLUDED` + 6 ; `PROMPTS` + 7 ; `COSTLY_READS` (nouvelle liste : lectures qui exigent `limit`+`offset` ou `budget_s`, contrôlée par `validate`) ; `pyrevit:place_family` sort d'`EXCLUDED` (origine de `place_family_instance`). |
| `tools/typed.py` | `ARGS` + 83 entrées (module `typed_m7.py`), extensions de 9 outils existants (`find_elements` : `link`, `offset` ; `get_view_elements`, `get_schedule_data`, `get_family_instances`, `find_untagged_elements`, `list_family_types`, `list_shared_parameters` : `offset` ou `category`/`source` ; `set_element_parameters` : clé `GUID:` et `sheet` ; `create_sheet` : `placeholder` ; `get_schedule_definition` : champs calculés ; `survey` : `groups`, `max_per_group`, `budget_s`) ; types partagés `Point`, `Points`, `Connector`, `PAGE` ; validation des chemins lus par Revit (`import_cad.path`) ; `COSTLY` plafond de `limit` (5 000) et `budget_s < timeout_s - 5`. |
| `tools/operations.py` | `OPS` + `export_views`, `link_model`, `reload_link`, `unload_link` ; `export_pdf`/`export_dwg` gagnent `sheet_set` et `number_like`. |
| `tools/files.py` (nouveau) | `export_elements_csv`, `export_shared_parameters`, `list_recent_documents` : outils servis côté serveur (lectures typées enchaînées, fichier écrit dans un dossier choisi avec `existed`/`overwrite`, lecture de `Revit.ini`). Règles de chemin communes (`paths.py` : absolu, hors dossier de données RIFT, extensions fermées). |
| `mode.py` | `DOCUMENT_AGREEMENT` + `link.reload`, `link.unload`, `link.create` ; seuil d'accord `AGREEMENT_THRESHOLD = 1000` sur `changes.added + changes.modified` de l'essai à blanc retenu (même mécanique que `_overwrites`). |
| `lint.py` | E015 `PublishCoordinates`, E016 `Reload/Unload/LoadFrom` d'un lien, E017 échanges avec le central, E018 `doc.Export/Import/Link` dans un run ; W007 création massive sans plafond, W008 `ReferenceIntersector` sans vue 3D nommée, W009 `ParseFromStableRepresentation`, W010 portée d'édition d'actif sans `finally`. |
| `server.py` | `INSTRUCTIONS` : un paragraphe M7 (ce qui est refusé, pagination, budget, accord sur les créations massives) sous 5 000 caractères ; 7 textes de prompt ; enregistrement des outils de `files.py` ; option `--toolsets` (filtre par `ToolSpec.toolset`, défaut : tous). |
| `selftest.py` | `paginated_read`, `model_create_undo`, `tag_and_dimension`, `coexistence_reported`. |
| `catalog.py` | Rendu README par jeu d'outils (sous-tables) pour rester lisible à 196 outils. |

### Add-in (`addin/src/`)

| Fichier | Changement |
|---|---|
| `Rift.Scripting/Tools/_common.py` | Aides : `pt(v)` (liste mm → `XYZ` pieds, `[x, y]` accepté), `pt_mm(xyz)`, `pts(v)`, `curve_loop(points, closed)`, `level(ref)`, `phase(ref)`, `page(items, order_key)` (tri, découpe `offset`/`limit`, champs `total/offset/limit/returned/truncated/next_offset/order`), `Budget(seconds)` (`spent()`, `exhausted()`), `clean_text(s)` (contrôle et format retirés, 2 000 caractères), `type_of(ref, family, category)`, `family_symbol(...)`, `active_or(view)`. |
| `Rift.Scripting/Tools/<83 scripts>.py` | Un script par outil typé M7. |
| `Rift.Scripting/ScriptPolicy.cs` | `OutsideUndoMembers` (`PublishCoordinates`, `LoadFrom`, `Reload`, `Unload`, `CheckoutElements`, `CheckoutWorksets`, `RelinquishOwnership`, `TransactWithCentral`, `EraseSchemaAndAllEntities`) refusés aux scripts d'assistant en Heimdall. |
| `Rift.Revit/Ops/ExportOp.cs` | `export.views` : DWF, DWFx, DGN, FBX. |
| `Rift.Revit/Ops/LinkOp.cs` (nouveau) | `link.create`, `link.reload`, `link.unload` : hors transaction, chemin validé, `AGENT_CONFLICT` si un autre agent est chargé, résultat `{link, state, path, instances}`. |
| `Rift.Revit/Ops/DocumentOp.cs` | `save`, `close`, `sync` refusés `AGENT_CONFLICT` quand un autre agent est chargé sans `coexist_with_other_agents` (ADR-019 étendu). |
| `Rift.Tests/TypedToolTests.cs` | `Expected` et la liste des écritures dérivées de `docs/pamphlet/tools.json` (copié dans la sortie de test) ; `TypedToolConventionTests.cs` (nouveau) : conventions génériques par regex (expert D, C1–C17). |

### Documentation

`docs/DECISIONS.md` (ADR-042), `README.md` (table générée), `docs/PROTOCOL.md` (`op: tool` liens, `export.views`), `SECURITY.md` (effets hors annulation, appels non interruptibles), `agents/first-session.md` (modéliser : essai à blanc, plafonds, accord), `CHANGELOG.md`, `docs/pamphlet/*` (généré), `prototypes/model_recette.py`.

## Flux de bout en bout (exemple : « mets une pièce dans chaque local du RDC et étiquette-les »)

1. Le client appelle `create_room {level: "RDC", all_enclosed: true, expected_document: "…"}` (essai à blanc par défaut).
2. Serveur : schéma depuis `ARGS`, `expected_document`, mode Heimdall → `op: tool {name: create_room, inputs, dry_run: true}` ; empreinte de la requête retenue.
3. Add-in : `TypedToolOp` → `RunFixedModify` → `create_room.py` (prélude + corps) : `level()`, `NewRooms2`, compte les pièces créées, refuse au-delà de `max_created` avant le commit, `result = {created, ids[:limit_listed], truncated}` ; le garde produit le reçu (`added: {Rooms: 12}`) ; groupe annulé.
4. Serveur : réponse `rolled_back / dry_run` avec reçu ; si `added + modified > 1000`, la conservation demandera l'accord.
5. Le client rappelle avec `dry_run: false` : même empreinte → gardé, une entrée « Agent: create_room », reçu, historique.
6. `tag_elements {category: "Rooms", view: "RDC", expected_document}` : même cycle ; `IndependentTag.Create` ou `NewRoomTag` par pièce ; `created`, `skipped_already_tagged`.
7. `list_rooms {level: "RDC", limit: 50}` : lecture `auto`, page 1 avec `next_offset`.

## Dépendances et contraintes

- Revit 2026 (`ElementId.Value`, `ForgeTypeId`, `Floor.Create` par `CurveLoop`, `IndependentTag.Create` 2022+, `BasePoint.SetPosition` 2022+, `Rebar.CreateFromCurves` avec `BarTerminationsData`) ; IronPython 3.4 (`out` → tuple, `List[ElementId]`, enums par attribut) ; .NET 8 ; aucune nouvelle dépendance NuGet.
- Les espaces de noms `Autodesk.Revit.DB.Architecture/Mechanical/Plumbing/Electrical/Structure` passent déjà l'`ImportGuard` (premier segment `Autodesk`).
- Un document partagé est nécessaire aux sous-projets ; un modèle analytique aux charges ; une vue 3D au lancer de rayon ; un fichier de notes clés aux keynotes : chaque outil le vérifie et refuse par `ValueError` avec l'équivalent.
- Données écrites ou lues hors modèle : dossiers choisis par l'utilisateur (`ExportPaths` côté add-in, `paths.py` côté serveur), `Revit.ini` lu côté serveur, jamais les dossiers de RIFT.
- Revit fermé pendant le chantier : tout ce qui est noté *à vérifier dans Revit* par les experts est consigné dans `05-acceptance.md` (à jouer) et dans `prototypes/model_recette.py`.

## Points d'arbitrage de l'expert A, tranchés

| # | Décision |
|---|---|
| 1 | ADR-042 amende ADR-027 §4 ; `pyrevit:place_family` sort d'`EXCLUDED`. |
| 2 | Tout exposé par défaut ; `rift-mcp serve --toolsets a,b` filtre par `ToolSpec.toolset` pour qui veut réduire le contexte. |
| 3 | `transform_elements` en un outil (`operation`). |
| 4 | `create_floor`, `create_ceiling`, `create_roof` séparés. |
| 5 | RIFT porte tout (feuilles, jeux, exports) ; les plugins de la suite restent des interfaces humaines. |
| 6 | Scinder : `reload_link` et `unload_link` (opérations, accord par nom) ; `publish` exclu, `acquire_shared_coordinates` seul. |
| 7 | Extensions en place (`list_family_types.family` optionnel, `survey.limit` alias). |
| 8 | `import_cad` : écriture typée avec chemin validé côté serveur (`.dwg`/`.dxf`, absolu, existant) ; les liens Revit : opérations. |
| 9 | Budget vérifié par le script lui-même ; le serveur refuse `budget_s >= timeout_s - 5`. |
| 10 | Les cinq exclusions confirmées, inscrites dans `EXCLUDED`. |
