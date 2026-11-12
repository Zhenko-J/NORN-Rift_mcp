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
- [ ] 1 — `reliability`
- [ ] 2 — `years`
- [ ] 3 — `see`
- [ ] 4 — `know`
- [ ] 5 — `modelling`
- [ ] 6 — `editing_annotation_views`
- [ ] 7 — `settings_schedules_worksharing_documents`
- [ ] 8 — `mep_structure`
- [ ] 9 — `autocad`
- [ ] 10 — `beyond`
- [ ] 11 — Intégration : fusion dans l'ordre de `04-tranches.md`, listings régénérés, `05-recette.md` et `CHANGELOG.md` assemblés, instructions MCP, `PROTOCOL.md`, statut ici.

Chaque agent coche sa tranche **dans son fichier de domaine** (`changelog/<domaine>.md`, `recette/<domaine>.md`), pas ici : ce fichier est mis à jour par l'intégrateur.

## Décisions reportées au journal
- ADR-043 — M8 : au-delà de la parité, par fragments qui n'ajoutent que des fichiers (2026-11-12), écrit avant le code du socle. Corrige ADR-042 § 9 et la porte 1 de M7 sur un point : les escaliers paramétriques **se créent** par `StairsEditScope` ; leur exclusion était un choix, levé en M8.

## Constaté pendant le socle, pas changé
- `dotnet build addin/rift.sln -c Release` (sans année) échoue sur `ElementId.IntegerValue` dans `WriteGuard.cs` : la configuration `Release` vise une autre API de Revit que `Release R26`. Les quatre cas de `ArchitectureTests.Host_assemblies_do_not_reference_the_other_host` lisent `bin\Release\` et échouent tant que cette configuration n'est pas construite. Relève du domaine `years`.

## Pour une session neuve
- Lire `RECIPE.md` puis `02-architecture.md` ; un domaine = un fragment `server/src/rift_mcp/m8/<domaine>.py` ; le modèle est `m8/core.py`.
- Ne pas éditer les fichiers partagés listés au § « Ce qui reste partagé » de `02-architecture.md`.
