# État : M8 — au-delà de la parité : voir, connaître l'API, chaque année de Revit, les gestes restants

Ouvert le 2026-11-12 à la demande du mainteneur, après la livraison de M7 (196 outils, chaque outil de rvt-mcp couvert, prompté ou exclu par écrit). Commande : « tous les lots et au-delà ». Comme pour M7, le mainteneur a demandé l'enchaînement des quatre portes et des tranches **sans validation intermédiaire** : chaque porte est écrite, résumée ici, puis la suivante commence ; il peut rouvrir n'importe quelle porte, un retour arrière se note ici.

Particularité de M8 : les tranches sont des **domaines** confiés à une dizaine d'agents qui travaillent **en parallèle**, chacun dans son propre arbre de travail Git coupé du commit du socle, puis fusionnés. Le socle (tranche 0) rend l'ajout d'un outil M8 purement additif : un agent crée des fichiers, il n'en modifie aucun de partagé (`02-architecture.md`, `RECIPE.md`).

Revit et AutoCAD restent ouverts et appartiennent à l'utilisateur pendant le chantier : aucune commande `rift-mcp` qui parle à Revit, aucune installation, rien n'est fermé. Vérification hors Revit (build `Release R26`, xUnit, pytest, ruff, listings générés, termes privés) ; ce qui reste à jouer dans Revit va dans `recette/<domaine>.md`, assemblé dans `05-recette.md`.

- Porte 1 — Produit : écrite 2026-11-12 (`01-produit.md`), enchaînée sans validation sur demande du mainteneur
- Porte 2 — Architecture : écrite 2026-11-12 (`02-architecture.md` : les fragments)
- Porte 3 — Conception : écrite 2026-11-12 (`03-conception.md`)
- Porte 4 — Plan de tranches : écrite 2026-11-12 (`04-tranches.md`, socle + 10 domaines)

## Tranches
- [x] 0 — Socle (`core`) : vague M8 dans le registre, mécanique des fragments côté serveur (`fragment.py`, `m8/`, `spec.py`, `tools/served.py`) et côté add-in (`[DiscoveredToolHandler]`, `ToolHandlerDiscovery`, `RevitToolServices`, `AcadToolServices`), premier outil `list_scope_boxes`, tests génériques (`test_m8.py`, `ToolHandlerDiscoveryTests`) et du domaine (`test_m8_core.py`), assembleur `tools/assemble_m8.py`, ADR-043, `RECIPE.md`. Vérifié hors Revit le 2026-11-12 : build `Release R26` sans avertissement ; 1 853 tests xUnit, 1 851 réussis, 2 en échec connus (§ « Constaté ») ; 365 tests serveur réussis, 1 ignoré (aucune opération M8 encore) ; ruff ; `rift-mcp tools|schemas|permissions --check` et pamphlet à jour ; termes privés : aucun. **Pas joué dans Revit**.
- [x] 1 — `reliability` (fusionné le 2026-11-12, `22f2031`) : `list_jobs`, `cancel_job` pendant l'attente, redécouverte dans le même appel, délais du canal, rotation du secret bornée, délais des expressions régulières, `selftest --tools`. **Pas joué dans Revit**.
- [x] 2 — `years` (fusionné, `8892032`) : configurations `Release R25`/`R26`/`R27`, `ScriptApiYearsTests`, `setup.ps1 -Year`, matrice CI ; `ArchitectureTests` réparé. 2025 et 2027 **pas joués dans Revit** ; `Release R27` ne se construit pas sur ce poste (SDK .NET 10 absent).
- [x] 3 — `see` (fusionné, `edf9be3`) : `capture_view`, `get_dialog`, `answer_dialog`, prompt `visual_check`. **Pas joué dans Revit**.
- [x] 4 — `know` (fusionné, `3f5f614`) : `describe_api`, lint W040, `import_parameters`, `find_elements_by_key`, jeux d'outils en session, `describe_tool`. **Pas joué dans Revit**.
- [x] 5 — `modelling` (fusionné, `aa94081` + `676fd84`) : 22 outils typés (escaliers, garde-corps, ouvertures, murs-rideaux, toposolides, formes, toit par extrusion, lignes de modèle, plans de référence, DirectShape, murs attachés, profils, corniches, pièces, assemblages), prompt `stairs`, lint W021. **Pas joué dans Revit**.
- [ ] 6 — `editing_annotation_views`
- [ ] 7 — `settings_schedules_worksharing_documents`
- [ ] 8 — `mep_structure`
- [ ] 9 — `autocad`
- [ ] 10 — `beyond`
- [ ] 11 — Intégration
  - [x] Phase 1 (2026-11-12) : fusion de `reliability`, `years`, `know`, `see`, `modelling` dans cet ordre ; listings régénérés ; notes « Pour l'intégrateur » appliquées (instructions MCP réécrites sous 5 000 caractères, `PROTOCOL.md` § M8, `SECURITY.md` avec une ligne M8 au tableau d'état, `agents/first-session.md`, `agents/install.md`, `AGENTS.md`, ADR-021, prompt `data_roundtrip`, `RECIPE.md`) ; `list_toolsets` et `describe_tool` en `auto` ; enregistreur de dialogues armé au démarrage ; question de Heimdall qui nomme le bouton ; `WarningsRemover` dans `_common.py` ; `selftest_args` de `modelling` et `know` ; `test_m8_integration.py` ; `05-recette.md` et `CHANGELOG.md` assemblés (l'assembleur s'arrête au premier titre ou commentaire HTML d'un fichier de domaine). Vérifié hors Revit : builds `Release R26` et `Release R25` sans avertissement ; 2 594 tests xUnit réussis (0 échec) ; 522 tests serveur réussis ; ruff ; listings, pamphlet et recette à jour ; termes privés : aucun. 230 outils (34 de vague M8), 13 prompts.
  - [ ] Phase 2 : fusion de `editing_annotation_views`, `settings_schedules_worksharing_documents`, `mep_structure`, `autocad`, `beyond` ; même travail d'intégrateur pour eux.
  - [ ] Recette dans Revit de toute la vague (`05-recette.md`), puis `rift-mcp selftest --tools` sur une copie SANDBOX.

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
