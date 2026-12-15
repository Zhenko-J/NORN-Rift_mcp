# Tranches : création de familles et parité avec l'utilisateur

Règles communes à chaque tranche :
- Les tests de la tranche sont écrits d'abord et échouent sur le code d'avant ; puis le code ; puis `dotnet build addin/rift.sln -c "Release R26"`, `dotnet test addin/tests/Rift.Tests`, `uv run --directory server --extra dev pytest -q`, `rift-mcp tools|schemas|permissions --check`, ruff, contrôle des termes privés.
- L'acceptation dans Revit se fait sur un **projet neuf créé par le selftest** ou sur un document que l'utilisateur désigne ; jamais en fermant un document de l'utilisateur ni Revit. Quand l'utilisateur annonce qu'il a besoin de Revit, tout appel s'arrête.
- Une tranche est cochée dans `00-status.md` avec ce qui a été vérifié dans Revit et ce qui ne l'a pas été.
- `CHANGELOG.md` (section Unreleased) suit chaque tranche ; un commit par tranche, sur demande de l'utilisateur.

## Tranche 1 — balle traçante : une famille vide créée, chargée, annulable

**Avant le code** : ADR-041 dans `docs/DECISIONS.md` (documents possédés par le run, accord sur écrasement, membres de création permis dans un run modify, cible non affichée ; amende ADR-027 §4, ADR-031 §4, ADR-036 §2, F-R14).

**De bout en bout** : `create_family(template, name)` dans le chat → serveur (registre, `ARGS`, schéma) → add-in (`TypedToolOp` → `RunModify`) → `create_family.py` crée la famille depuis le gabarit, lui donne un type, la charge dans le projet → le garde suit le document de famille et le referme → reçu avec `documents` → essai à blanc puis conservation en Heimdall.

**Bouchonné** : pas de `body` (refusé avec « pas encore disponible »), pas de `save_to` (`WritePermits.None`), pas de géométrie, pas de flexion, pas de pose. `OwnedDocuments` complet sauf `DecideSaveAs` (toujours `NotPermitted`).

**Ce qui devient vrai** : un run qui a créé un document et l'a refermé est conservé ; une entrée « Annuler » retire la famille ; un essai à blanc ne laisse ni famille ni document ouvert.

**Tests** : A2 (partie fermeture), A3, A5, A6, A9 (pour `create_family` seul), S6 (pour `create_family` seul) ; dans Revit **R1** (contrôle `family_lifecycle` du selftest : `DocumentCreated` levé, `LoadFamily` sous groupe ouvert, `Close(false)` au désarmement) et **R3**. R1 tranche les décisions incertaines 2 et 5 : si `LoadFamily` sous groupe échoue, le repli en deux temps est conçu ici, avant la tranche 2.

## Tranche 2 — une famille paramétrique décrite par un corps de script

**Ce qui devient vrai** : `create_family(..., body)` construit une famille 3D paramétrique (plans de référence, paramètres, formules, types, cotes qui pilotent, boîte, extrusion, balayage, révolution, sous-catégories, matériaux) ; l'essai de flexion parcourt tous les types ; `place` pose une instance pour vérifier ; `body` en C# possible. Le corps est compilé avec la confiance de l'assistant et `RunPurpose.Modify` : en Heimdall, la création de document y est permise, `OpenAndActivateDocument` et `PostCommand` non.

**Tests** : A8, A10 (sauf `save_as`), A9 complet pour `create_family`, `list_family_templates` (A9, S6) ; dans Revit : critère 1 de la porte 1 sur un des trois meubles (dimensions à 1 mm, flexion sans avertissement).

## Tranche 3 — enregistrer la famille et ne rien écraser sans accord

**Ce qui devient vrai** : `save_to` écrit le `.rfa` (dossier ou chemin) ; en essai à blanc rien n'est écrit et le reçu dit quel fichier le serait et s'il existe ; en Heimdall, écraser un fichier ou remplacer une famille chargée demande l'accord dans le chat ; `run_modify` accepte `writes` ; le lint passe `SaveAs` / `Close` en avertissement.

**Tests** : A1, A2 complet, A7, A10 (`save_as`), S1, S2, S4, S5 ; dans Revit **R2** (dossier, documents ouverts et pile d'annulation identiques avant / après un essai à blanc) ; critère 1 complet (trois meubles, trois types chacun) et critère 6 pour la création.

## Tranche 4 — modifier puis recharger une famille

**Ce qui devient vrai** : `edit_family` ouvre une famille du projet ou un `.rfa` de la bibliothèque, applique le corps, enregistre si demandé, recharge ; les instances suivent ; famille in situ ou système refusée avec l'équivalent ; familles imbriquées (charger une famille dans le document possédé) ; geste 12 (enregistrer une famille chargée dans la bibliothèque).

**Tests** : A9 et S6 pour `edit_family` ; test de refus in situ / système (faux `IsEditable`) ; dans Revit : critère 4 (20 instances, valeurs d'instance conservées, une seule entrée « Annuler ») et critère 6 pour la modification.

## Tranche 5 — familles d'annotation, cartouche

**Premier geste de la tranche** : vérifier dans Revit si un label lié à un paramètre peut être créé, ou copié d'une famille existante puis relié à un autre paramètre (décision incertaine 1). Si aucun des deux n'est possible : **arrêt, retour en porte 1** pour reformuler le critère 2, avant d'écrire la suite de la tranche.

**Ce qui devient vrai** : `detail_lines`, `filled_region`, `text`, `label` dans les familles 2D ; étiquette de porte, symbole d'annotation générique, composant de détail, profil, cartouche A3.

**Tests** : A10 pour les aides 2D ; dans Revit : critère 2 (valeurs affichées justes une fois posés), gestes 4 à 8.

## Tranche 6 — types système

**Ce qui devient vrai** : `set_type_layers` pour murs, sols, toits, plafonds (couches, fonctions, matériaux, épaisseurs, noyau, enveloppement) ; types de texte, de cote, de mur-rideau, de garde-corps par les outils existants, et les gestes que ceux-ci ne couvrent pas documentés pour `run_modify`.

**Tests** : A9 et S6 pour `set_type_layers` ; test des arguments (fonction inconnue, épaisseur nulle, aucune couche de noyau) ; dans Revit : critère 3 (zéro écart dans « Modifier l'assemblage »), gestes 14 à 20.

## Tranche 7 — travailler dans un autre document

**Ce qui devient vrai** : `expected_document` peut nommer un document ouvert non affiché ; `open_document(background=true)` ; `save_document(save_as, overwrite)` (enregistrer sous, y compris un document jamais enregistré ; accord en Heimdall pour écraser) ; un `.rft` passé à `open_document` est refusé avec le conseil d'utiliser `create_family` ; les outils qui travaillent dans la vue refusent une cible non affichée.

**Tests** : A4, A11, S3, tests de refus des outils de vue ; dans Revit : gestes 26 et 27.

## Tranche 8 — les 30 gestes et la documentation

**Ce qui devient vrai** : instructions MCP et `agents/first-session.md` (quand utiliser chaque outil, impossibilités et équivalents), `docs/PROTOCOL.md` (`args.writes`, `documents`, `files`), README régénéré, `SECURITY.md` (documents possédés, chemins d'écriture déclarés), `CHANGELOG.md`.

**Tests** : dans Revit, la liste des 30 gestes rejouée par l'assistant (critère 5) : chacun fait sans geste manuel, ou refusé avec l'explication et l'équivalent ; critère 6 rejoué sur tous les scénarios des tranches 2 à 7. Résultat consigné dans `docs/plans/family-authoring/05-acceptance.md`.

## Hors périmètre

- Familles et masses in situ, nouvelles familles système, fermer le document affiché : impossibles par l'API, refusés avec l'équivalent (porte 1).
- Une description JSON complète des familles (décision incertaine 3) : envisagée seulement si la tranche 2 montre des corps de script trop longs ou fragiles ; ce serait une fonctionnalité à part.
- Extensions tierces (Dynamo, autres add-ins), commandes qui n'existent que dans l'interface (`PostCommand` reste refusé en Heimdall).
- AutoCAD : rien ne change côté AutoCAD.
- Revit 2027 et versions antérieures à 2026 : non testés ici.
