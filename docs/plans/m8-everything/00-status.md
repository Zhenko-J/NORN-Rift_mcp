# État : M8 — au-delà de la parité : voir, connaître l'API, chaque année de Revit, les gestes restants

Ouvert le 2026-11-12 à la demande du mainteneur, après la livraison de M7 (196 outils, chaque outil de rvt-mcp couvert, prompté ou exclu par écrit). Commande : « tous les lots et au-delà ». Comme pour M7, le mainteneur a demandé l'enchaînement des quatre portes et des tranches **sans validation intermédiaire** : chaque porte est écrite, résumée ici, puis la suivante commence ; il peut rouvrir n'importe quelle porte, un retour arrière se note ici.

Particularité de M8 : les tranches sont des **domaines** confiés à une dizaine d'agents qui travaillent **en parallèle**, chacun dans son propre arbre de travail Git coupé du commit du socle, puis fusionnés. Le socle (tranche 0) rend l'ajout d'un outil M8 purement additif : un agent crée des fichiers, il n'en modifie aucun de partagé (`02-architecture.md`, `RECIPE.md`).

Revit et AutoCAD restent ouverts et appartiennent à l'utilisateur pendant le chantier : aucune commande `rift-mcp` qui parle à Revit, aucune installation, rien n'est fermé. Vérification hors Revit (build `Release R26`, xUnit, pytest, ruff, listings générés, termes privés) ; ce qui reste à jouer dans Revit va dans `recette/<domaine>.md`, assemblé dans `05-acceptance.md`.

- Porte 1 — Produit : écrite 2026-11-12 (`01-product.md`), enchaînée sans validation sur demande du mainteneur
- Porte 2 — Architecture : écrite 2026-11-12 (`02-architecture.md` : les fragments)
- Porte 3 — Conception : écrite 2026-11-12 (`03-design.md`)
- Porte 4 — Plan de tranches : écrite 2026-11-12 (`04-slices.md`, socle + 10 domaines)

## Tranches
- [x] 0 — Socle (`core`) : vague M8 dans le registre, mécanique des fragments côté serveur (`fragment.py`, `m8/`, `spec.py`, `tools/served.py`) et côté add-in (`[DiscoveredToolHandler]`, `ToolHandlerDiscovery`, `RevitToolServices`, `AcadToolServices`), premier outil `list_scope_boxes`, tests génériques (`test_m8.py`, `ToolHandlerDiscoveryTests`) et du domaine (`test_m8_core.py`), assembleur `tools/assemble_m8.py`, ADR-043, `RECIPE.md`. Vérifié hors Revit le 2026-11-12 : build `Release R26` sans avertissement ; 1 853 tests xUnit, 1 851 réussis, 2 en échec connus (§ « Constaté ») ; 365 tests serveur réussis, 1 ignoré (aucune opération M8 encore) ; ruff ; `rift-mcp tools|schemas|permissions --check` et pamphlet à jour ; termes privés : aucun. **Pas joué dans Revit**.
- [x] 1 — `reliability` (fusionné le 2026-11-12, `22f2031`) : `list_jobs`, `cancel_job` pendant l'attente, redécouverte dans le même appel, délais du canal, rotation du secret bornée, délais des expressions régulières, `selftest --tools`. **Pas joué dans Revit**.
- [x] 2 — `years` (fusionné, `8892032`) : configurations `Release R25`/`R26`/`R27`, `ScriptApiYearsTests`, `setup.ps1 -Year`, matrice CI ; `ArchitectureTests` réparé. 2025 et 2027 **pas joués dans Revit** ; `Release R27` ne se construit pas sur ce poste (SDK .NET 10 absent).
- [x] 3 — `see` (fusionné, `edf9be3`) : `capture_view`, `get_dialog`, `answer_dialog`, prompt `visual_check`. **Pas joué dans Revit**.
- [x] 4 — `know` (fusionné, `3f5f614`) : `describe_api`, lint W040, `import_parameters`, `find_elements_by_key`, jeux d'outils en session, `describe_tool`. **Pas joué dans Revit**.
- [x] 5 — `modelling` (fusionné, `aa94081` + `676fd84`) : 22 outils typés (escaliers, garde-corps, ouvertures, murs-rideaux, toposolides, formes, toit par extrusion, lignes de modèle, plans de référence, DirectShape, murs attachés, profils, corniches, pièces, assemblages), prompt `stairs`, lint W021. **Pas joué dans Revit**.
- [x] 6 — `editing_annotation_views` (fusionné en phase 2, `cb7b0a0`) : 25 outils typés (édition, annotation, vues et feuilles). **Pas joué dans Revit**.
- [x] 7 — `settings_schedules_worksharing_documents` (fusionné, `f1abb3c`) : 29 outils (nomenclatures, réglages et standards, worksharing, fichiers de document, impression), opérations C# `WorksharingOp`, `DocumentFileOp`, `PrintOp`, lint E060/W061. **Pas joué dans Revit**.
- [x] 8 — `mep_structure` (fusionné, `76ec551`) : 31 outils typés, correction de `create_mep_segment`. **Pas joué dans Revit**.
- [x] 9 — `autocad` (fusionné, `85f68b2`) : 20 outils `acad_*`, garde d'écriture AutoCAD (ADR-044), lint E070–E074. **Pas joué dans AutoCAD**.
- [x] 10 — `beyond` (fusionné, `ca028ff`) : instantanés, comparaison, `revert_to_snapshot`, `for_each_document`, `check_rules`, cinq prompts, `FleetOp` ; `get_activity` ajouté à l'intégration. **Pas joué dans Revit**.
- [ ] 11 — Intégration (code fini ; recette dans Revit et AutoCAD à faire)
  - [x] Phase 1 (2026-11-12) : fusion de `reliability`, `years`, `know`, `see`, `modelling` dans cet ordre ; listings régénérés ; notes « Pour l'intégrateur » appliquées (instructions MCP réécrites sous 5 000 caractères, `PROTOCOL.md` § M8, `SECURITY.md` avec une ligne M8 au tableau d'état, `agents/first-session.md`, `agents/install.md`, `AGENTS.md`, ADR-021, prompt `data_roundtrip`, `RECIPE.md`) ; `list_toolsets` et `describe_tool` en `auto` ; enregistreur de dialogues armé au démarrage ; question de Heimdall qui nomme le bouton ; `WarningsRemover` dans `_common.py` ; `selftest_args` de `modelling` et `know` ; `test_m8_integration.py` ; `05-acceptance.md` et `CHANGELOG.md` assemblés (l'assembleur s'arrête au premier titre ou commentaire HTML d'un fichier de domaine). Vérifié hors Revit : builds `Release R26` et `Release R25` sans avertissement ; 2 594 tests xUnit réussis (0 échec) ; 522 tests serveur réussis ; ruff ; listings, pamphlet et recette à jour ; termes privés : aucun. 230 outils (34 de vague M8), 13 prompts.
  - [x] Phase 2 (2026-11-13) : fusion de `editing_annotation_views`, `mep_structure`, `settings_schedules_worksharing_documents`, `autocad`, `beyond` dans cet ordre ; notes « Pour l'intégrateur » appliquées ; `get_activity` ajouté ; textes partagés, README, recette et journal des modifications mis à jour. Détail au § « Intégration phase 2 — état final ». Vérifié hors Revit et AutoCAD : builds `Release R26` et `Release R25` sans avertissement ; 3 845 tests xUnit réussis (0 échec) ; 812 tests serveur réussis ; ruff ; listings, pamphlet et recette à jour ; termes privés : aucun.
  - [ ] Recette dans Revit de toute la vague (`05-acceptance.md`), puis `rift-mcp selftest --tools` sur une copie SANDBOX.

Chaque agent coche sa tranche **dans son fichier de domaine** (`changelog/<domaine>.md`, `recette/<domaine>.md`), pas ici : ce fichier est mis à jour par l'intégrateur.

## Décisions reportées au journal
- ADR-043 — M8 : au-delà de la parité, par fragments qui n'ajoutent que des fichiers (2026-11-12), écrit avant le code du socle. Corrige ADR-042 § 9 et la porte 1 de M7 sur un point : les escaliers paramétriques **se créent** par `StairsEditScope` ; leur exclusion était un choix, levé en M8.

## Constaté pendant le socle, pas changé
- (Résolu par `years`, fusionné en phase 1.) `dotnet build addin/rift.sln -c Release` (sans année) échouait sur `ElementId.IntegerValue` dans `WriteGuard.cs` : la configuration `Release` vise une autre API de Revit que `Release R26`. Les quatre cas de `ArchitectureTests.Host_assemblies_do_not_reference_the_other_host` lisent `bin\Release\` et échouent tant que cette configuration n'est pas construite. Relève du domaine `years`.

## Pour une session neuve
- Lire `RECIPE.md` puis `02-architecture.md` ; un domaine = un fragment `server/src/rift_mcp/m8/<domaine>.py` ; le modèle est `m8/core.py`.
- Ne pas éditer les fichiers partagés listés au § « Ce qui reste partagé » de `02-architecture.md`.

## Intégration phase 1 — à savoir pour la phase 2
- Les cinq branches restantes partent de `f3e7011` : elles n'ont ni `ScriptApiYearsTests` ni `test_m8_integration.py`. Après chaque fusion, lancer `dotnet test addin/tests/Rift.Tests` : un script qui nomme une API absente d'une année échoue ; corriger par import gardé + `# rift-years:` (voir `create_rebar.py`), jamais en affaiblissant le test.
- Points chauds de conflit : `README.md` (tableau généré) et `docs/pamphlet/*` (prendre un côté, régénérer) ; `server/tests/unit/test_registry.py` (modifié par `see` et `modelling`) ; `server.py` (`INSTRUCTIONS` : environ 500 caractères de marge ; `_know_toolsets.attach` doit rester le dernier appel de `build_server`) ; `selftest_tools.py` (`PROBE` étendu : `level2`, `roof`, `curtain_wall`, `toposolid`) ; `_common.py` (`WarningsRemover` ajouté en fin de prélude) ; `mode.py` (`_agreement` reçoit `inputs`) ; `RequestRouter.cs` (`NeedsApiThreadFor`).
- Codes de lint pris : W021 (`modelling`), W040 (`know`, bloc W04x réservé). `autocad` doit mettre `AcadContextOp` à `policy.milestone: M8` (note de `reliability`).
- `capture_view` reste `ask` (outil servi en lecture seule ; pourrait devenir `auto` par la même règle que `list_toolsets` : décision du mainteneur, il fait une transaction annulée et écrit un fichier temporaire).
- Les tests `DescribeApiTests`/`ApiIndexTests` lisent la version 2026 du paquet d'API par la propriété `RiftRevitApiVersion` (adaptés en phase 1 après la fusion de `years`).

## Intégration phase 2 — état final (2026-11-13)

### Fusions
- `editing_annotation_views` : conflits seulement dans les listings générés (README entre les marqueurs, `docs/pamphlet/*`), régénérés. Aucun script à corriger pour les années.
- `mep_structure` : listings régénérés. `ScriptApiYearsTests` a signalé `edit_mep_zone.py` (`Document.NewZone` absent de l'API 2027) : la méthode est lue par son nom (`getattr`), et `create` est refusé proprement là où elle manque (une déclaration `# rift-years:` serait signalée comme sans objet, le nom n'étant plus un usage).
- `settings_schedules_worksharing_documents` : conflit dans `TypedToolTests.Only_two_writes_are_marked_as_deleting`, deux versions équivalentes ; gardée une seule (suppressions d'avant M8 figées, celles de M8 vérifiées par les fragments dans `test_m8.py`).
- `autocad` : listings régénérés.
- `beyond` : conflit dans `test_registry.py` (liste des prompts) : gardée la version de la phase 1, filtrée sur la vague, plus stricte que la coupe aux 11 premiers.

### Notes « Pour l'intégrateur » appliquées
- Routage AutoCAD : `operations.make_tool` passe les hôtes de l'outil ; `run_modify`, `record_change`, `get_change_records`, `cancel_job` et `list_jobs` (déclaré multi-hôte dans son fragment) servis par les deux hôtes ; tests dans les deux sens (`test_m8_integration.py`). `expected_document` donné comme simple nom de fichier : accepté s'il est le nom de fichier ou le titre du document (`RunQueryOp.PathMatches`, tests xUnit). `AcadContextOp` : `milestone: M8`, `run_modes: [query, modify]`, `read_only: false`. ADR-044 ajouté à `docs/DECISIONS.md` (avec le routage et le nom de dessin).
- API d'accord publique dans `mode.py` : `agree_to_files`, `preapprove`, `withdraw`, `pending_approvals` ; `_beyond_agreement.py` n'utilise plus de membre privé ; comportement des tests de `beyond` inchangé.
- Textes partagés : instructions du serveur réécrites (4 458 caractères sur 5 000, phrases de sécurité gardées et testées) ; `PROTOCOL.md` § M8 (un point par domaine, aucun nouveau code ; `USER_DECLINED` ajouté à la liste du serveur) ; `SECURITY.md` (ligne M8 complétée, modèle de menace : worksharing et impression hors annulation, fichiers écrits, plusieurs fichiers, instantanés sur disque, écritures AutoCAD, activité de l'utilisateur) ; `agents/first-session.md` ; prompt `getting_started`.
- `_common.py` : `safe` (30 scripts), `elements_of` (8), `connectors_of` (9, trois variantes équivalentes), `is_open_end` (4), `ws_int` (4) déplacés ; laissés dans les scripts : `domain_of` (dépend d'une table propre à chaque script), `view_point` (six variantes différentes), `geometry_line_ref`, `curve_of` (pas de copies identiques).
- `selftest --tools` : arguments pour les outils typés de `editing_annotation_views`, `mep_structure` et `settings_schedules_worksharing_documents` ; sonde étendue (quadrillage, texte, cote, étiquette, vue 3D, type de détail linéaire, cartouche, canalisation, gaine et réseau, bouche, appareil et circuit électriques, poutre, type de ferme, armature, élément analytique). Laissés de côté, avec la raison dans la table : `create_spot_dimension` (un point sur une face dépend de la géométrie du modèle), `set_temporary_view_mode` (change l'état de la vue de l'utilisateur), `edit_key_schedule` (nomenclature de clés et lignes propres au modèle), `transfer_standards` (un second document ouvert). Les outils `acad_*` sont sautés par le selftest de Revit ; `snapshot_elements` n'a pas d'argument obligatoire.

### « À faire si c'est sain »
- `get_activity` : **fait**. Le drapeau « travail RIFT en cours » est `RevitDispatcher.InsideExecute` (le gestionnaire d'événement externe est le seul chemin de RIFT vers le fil de l'API) ; journal en mémoire borné (`ActivityLog` : 500 entrées, 50 ids et 20 catégories chacune, noms d'annulation de Revit tronqués), ids, catégories et comptes seulement ; réglage `watch_activity` (vrai par défaut) ; phrase de confidentialité dans `SECURITY.md` et le README ; tests `ActivityLogTests`, `test_m8_beyond.py`. Incertain : un `ViewActivated` provoqué par `activate_view` pourrait arriver après la fin de `Execute` et être attribué à l'utilisateur (point 3 de la recette `beyond` § 5).
- Reçus étendus pour un vrai `revert_change` : **pas fait**. Le garde d'écriture ne peut lire les anciennes valeurs qu'avant que le script ne touche un élément, donc sans savoir lesquels seront touchés ; un instantané préalable de tout ce qu'un script peut modifier n'est pas borné. Le retour arrière sûr reste l'annulation de Revit (une entrée par changement) et `revert_to_snapshot`.
- Étendre `open_document` et `sync_with_central` : **pas fait**. Les deux outils ont un contrat accepté dans Revit (M4) ; `open_document_with_options` et `worksharing_operation` couvrent déjà détacher, auditer, sous-projets, compacter et rendre par type. Les étendre ferait deux chemins pour la même chose dans un outil déjà recetté.
- Vérification des chemins côté serveur : **faite** (`operations.OP_PATHS`, `check_write_path`) pour `docfile.*`, `printing.submit`, `fleet.open` et les opérations de fichier AutoCAD ; tests dans `test_m8_integration.py`.

### Comptes à HEAD
- 344 outils : M1 4, M2 4, M3 68, M4 24, M6 6, M7 90, M8 148 (core 1, reliability 1, see 3, know 7, modelling 22, editing_annotation_views 25, mep_structure 31, settings_schedules_worksharing_documents 29, autocad 20, beyond 9). 18 prompts, 1 ressource. 110 outils `auto`, 39 `ask`, 195 `never_auto`.
- 3 845 tests xUnit, 812 tests serveur.

### Recouvrements laissés au mainteneur
- `open_document` (M4) et `open_document_with_options` (options d'ouverture : détacher, auditer, sous-projets).
- `sync_with_central` (M4) et `worksharing_operation operation: sync` (compacter, rendre par type, commentaire).
- `open_document background` (ADR-041) et `open_background_document` (pour `for_each_document`, ne referme que ce qu'il a ouvert).
- `save_document save_as` et `save_document_as` (compacter, sauvegardes, en central ; demande en Heimdall).
- `get_worksharing_info` et `list_worksets` (le premier ajoute le propriétaire et l'état d'emprunt des éléments).

### Exclusions et refus (avec leur raison)
- Revit 2027 : `edit_mep_zone create` refusé (pas de `Document.NewZone`) ; `edit_circuit set wire_type` refusé par Revit (pas de `ElectricalSystem.WireType`). Revit 2025 : états de combinaison de charges `Accidental` et `Special` absents.
- AutoCAD : audit du dessin (pas d'API sans la commande AUDIT) et image d'une vue (pas de rendu partagé).
- `capture_view` reste `ask` (décision du mainteneur : transaction annulée et fichier temporaire).
- Les refus « l'API de Revit ne le permet pas » de chaque domaine sont dans son journal (`changelog/<domaine>.md`).

### Non vérifié
- Rien de M8 n'a été joué dans Revit ni AutoCAD. `Release R27` ne se construit pas sur ce poste (SDK .NET 10 absent) : la compilation 2027 n'est vérifiée que par l'intégration continue et `ScriptApiYearsTests`.
- Le cheminement réel des événements de `get_activity` (attribution, coût sur un gros modèle) et la garde d'écriture AutoCAD (une entrée `U`, dessins surveillés) sont à mesurer.

### Suite
- Jouer `05-acceptance.md` dans l'ordre de son « Par où commencer », puis Revit 2025 et 2027.
- Trancher les recouvrements ci-dessus.
- Mettre à jour ce fichier après la recette.
