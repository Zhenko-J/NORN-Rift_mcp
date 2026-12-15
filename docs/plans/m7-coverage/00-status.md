# État : M7 — tout ce qu'un humain fait dans Revit (couverture complète de rvt-mcp)

Ouvert le 2026-11-05 à la demande du mainteneur, après le comparatif du même jour : RIFT couvre 106 outils contre 233 pour rvt-mcp, 154 n'ont pas d'équivalent typé. Commande : « lance la mise à jour de RIFT sur les points 1 à 13, aide-toi d'une équipe d'experts pour avoir le meilleur MCP, et prévois aussi les équivalents des 120 outils manquants de rvt-mcp ». Revit fermé pendant le chantier : recette limitée au build, aux tests unitaires et à un script de recette à jouer plus tard.

Le mainteneur a demandé l'enchaînement des quatre portes et des tranches sans validation intermédiaire (« lance-toi et fais-moi ça ») : chaque porte est écrite, résumée dans `00-status.md`, puis la suivante commence ; il peut rouvrir n'importe quelle porte.

- Porte 1 — Produit : écrite 2026-11-05 (`01-product.md`), enchaînée sans validation sur demande du mainteneur
- Porte 2 — Architecture : écrite 2026-11-05 (`02-architecture.md`, arbitrages de l'expert A tranchés)
- Porte 3 — Conception : écrite 2026-11-05 (`03-design.md`)
- Porte 4 — Plan de tranches : écrite 2026-11-05 (`04-slices.md`, 8 tranches)

Le mainteneur peut rouvrir chaque porte ; un retour arrière se note ici.

## Équipe d'experts (2026-11-05)
Brief commun : `experts/00-brief.md`. Notes : `experts/A-coverage-ergonomics.md`, `experts/B-revit-api.md`, `experts/C-security-guards.md`, `experts/D-tests-acceptance.md`.

## Tranches
Toutes codées et vérifiées hors Revit le 2026-11-05 ; **aucune jouée dans Revit** (Revit fermé). Vérifications : build `Release R26` sans erreur ; 1 833 tests xUnit (dont `TypedToolConventionTests` sur chaque script M7, politique `OutsideUndoMembers`, refus de coexistence) ; 337 tests serveur (dont `test_m7.py` : couverture des 233 outils rvt-mcp, arguments et script de chaque outil typé, bornes, chemins, seuil d'accord, liens, fichiers serveur, prompts, lint, `--toolsets`) ; `rift-mcp tools|schemas|permissions --check` et pamphlet à jour ; termes privés : aucun.
- [x] 1 — Balle traçante : vague M7, registre (196 outils, 11 prompts), `typed_m7.py`, prélude M7, `create_level`, `get_selection`, listes C# lues dans `tools.json`, conventions
- [x] 2 — Modéliser (13 écritures)
- [x] 3 — Pièces et annotation (16 outils), seuil d'accord Heimdall (1 000 éléments)
- [x] 4 — Mesurer et organiser (21 outils), `survey` avec budget et couverture
- [x] 5 — Documenter, matériaux, lecture d'élément (14 outils), extensions de 10 outils existants
- [x] 6 — Échanger : `export_views`, `LinkOp` (`link_model`, `reload_link`, `unload_link`), `import_cad`, `acquire_shared_coordinates`, `list_links`, `files.py` ; coexistence sur save/close/sync/liens ; `OutsideUndoMembers` ; lint E015–E018, W007–W010
- [x] 7 — Structure et MEP (16 outils)
- [x] 8 — 7 prompts, `--toolsets`, instructions MCP (4 565 caractères), CHANGELOG, PROTOCOL, SECURITY, first-session, selftest (`paginated_read`, `model_create_dry_run`), `05-acceptance.md` (43 points « to check in Revit » des scripts + 9 des portes)

Écarts : les scripts ont été écrits par huit agents en parallèle sur le brief commun, puis contrôlés par les tests de convention et de compilation (pas relus ligne à ligne) ; `prototypes/model_recette.py` n'est pas écrit (le scénario est dans `05-acceptance.md`) ; `acad_find_entities` et `get_change_records` n'ont pas reçu `offset`.

Ruptures de forme : `survey` rend `{targets, coverage, …}` au lieu d'une liste ; `list_shared_parameters` rend `{parameters, …}` au lieu d'une liste (aucun lecteur dans le serveur).

Signalé, pas changé : `mode.DELETES` compte cinq outils, dont trois sans en-tête `write deletes` ; `create_project_parameter.py` écrit un fichier temporaire par `System.IO` (accepté en M3).

## Décisions reportées au journal
- ADR-042 — M7 : tout ce qu'un humain fait dans Revit (2026-11-05), écrit avant le code de la tranche 1.

## Pour une session neuve
- Les 154 outils rvt-mcp non couverts sont calculés mécaniquement : contreparties `rvt-mcp:` citées par les `ToolSpec`, `PromptSpec` et `EXCLUDED` du registre, soustraites de la liste `tools/list` du poste (inventaire du 2026-10-13, tenu hors dépôt).
- Points hors outils à traiter dans la même vague : pagination par décalage, `survey` avec budget et couverture, détection de coexistence (ADR-019), `destructiveHint` sur les écritures qui écrasent.
- Hors API Revit, à refuser avec un équivalent (corrigé par ADR-043 : les escaliers se créent par `StairsEditScope`, M8 les prend) : escaliers paramétriques, options de conception, familles en place, masses, légende vide, duplication de feuille native (recomposée par création + duplication des vues).
