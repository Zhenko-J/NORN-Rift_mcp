# Porte 4 — Tranches

Le mainteneur a demandé (2026-11-12) « tous les lots et au-delà », portes et tranches **enchaînées sans validation intermédiaire**, comme pour M7. Chaque domaine est une tranche confiée à un agent, dans son arbre de travail coupé du commit du socle.

## Règles communes à chaque tranche

1. Lire `RECIPE.md` et `02-architecture.md`. Ne rien éditer de la liste « Ce qui reste partagé » ; ce qu'il faudrait y changer s'écrit dans `changelog/<domaine>.md` sous « Pour l'intégrateur ».
2. Tests d'abord (`server/tests/unit/test_m8_<domaine>.py`, et `addin/tests/Rift.Tests/<Sujet>Tests.cs` pour le code C# sans Revit), puis le fragment, les scripts, les gestionnaires.
3. Vérifier hors Revit : `dotnet build addin/rift.sln -c "Release R26"`, `dotnet test addin/tests/Rift.Tests -c Release`, `uv run --directory server --extra dev pytest -q`, `uv run --directory server --extra dev ruff check .`, listings régénérés (`--write`) puis vérifiés (`--check`), `pwsh -File tools/check_private_terms.ps1 <fichiers>`.
4. **Jamais** de commande `rift-mcp` qui parle à Revit ou AutoCAD, d'installation, de fermeture : ils appartiennent à l'utilisateur. Ce qui reste à jouer dans Revit va dans `recette/<domaine>.md` et dans `to_check_in_revit`.
5. Un seul commit local par tranche (ou quelques-uns), rien n'est poussé.
6. Décider seul ce que le domaine ne dit pas, et l'écrire (dans `changelog/<domaine>.md`) ; une exclusion se motive dans `Fragment.excluded`.

## Ordre de fusion

Les domaines `reliability` et `years` touchent du code de cœur par nature (client, transport, routeur, fichiers de build) : fusionnés **en premier**, dans cet ordre. Puis `know` (les jeux d'outils activés en session peuvent toucher `server.py`) et `see`. Puis les domaines de contenu, dans n'importe quel ordre : `modelling`, `editing_annotation_views`, `settings_schedules_worksharing_documents`, `mep_structure`, `autocad`, `beyond`. À chaque fusion, conflit sur un listing généré : prendre un côté, régénérer.

## Tranches

| # | Domaine (fragment) | Ce qui devient vrai | Fichiers partagés que le domaine peut devoir toucher |
|---|---|---|---|
| 0 | **`core`** — socle (fait) | les fragments existent et sont découverts côté serveur et add-in ; `list_scope_boxes` ; ADR-043 ; `RECIPE.md` | — |
| 1 | **`reliability`** | `cancel_job` utilisable pendant l'attente (l'id du travail est rendu au client dès l'acceptation) ; redécouverte de l'instance dans le même appel sur `TARGET_LOST` ; délais de lecture sur le canal nommé ; rotation du secret limitée en fréquence ; garde contre les appels qui défont le délai coopératif (expression régulière catastrophique : refus ou délai propre) ; selftest à blanc outil par outil (chaque écriture typée jouée à blanc sur une copie SANDBOX) | `client.py`, `transport/`, `RequestRouter`, `JobOp`, `ScriptPolicy` : **oui** (fusion n° 1) |
| 2 | **`years`** | builds pour d'autres années de Revit (configurations `Release R25`, `R27`…, constantes d'API par année, scripts compatibles), `ArchitectureTests` sur `bin\Release` réparé | `Directory.Build.props`, `*.csproj`, `rift.sln`, `setup.ps1` : **oui** (fusion n° 2) |
| 3 | **`see`** | une vue, une feuille ou une zone rendue en image MCP dans la réponse ; lire une boîte de dialogue modale et y répondre sur accord de l'utilisateur | non : un `Served(..., content=True)` rend une `Image` MCP (prouvé par `test_m8.py`) ; la lecture d'une boîte de dialogue passe par une opération C# |
| 4 | **`know`** | `describe_api` (réflexion sur l'API chargée : membres, surcharges, énumérations) ; import de valeurs de paramètres depuis CSV/XLSX lus par le serveur ; jeux d'outils activés en cours de session | jeux d'outils en session : `server.py` (`--toolsets`) : à signaler si un `Served` ne suffit pas |
| 5 | **`modelling`** | escaliers (`StairsEditScope`, lève `rvt-mcp:revit_stairs`), garde-corps, rampes, ouvertures et trémies, réseaux/meneaux/panneaux de murs-rideaux, toposolide, toit par extrusion, lignes de modèle, plans de référence, DirectShape, attacher un mur, profil de mur | non |
| 6 | **`editing_annotation_views`** | aligner, ajuster/prolonger, scinder, décaler, réseau ; cotes d'élévation/coordonnées, nuages de révision, composants de détail, symboles, étendues 2D ; plage de vue, boîte de coupe, orientation/caméra 3D, vues dépendantes, duplication de légende, légendes de couleurs | non |
| 7 | **`settings_schedules_worksharing_documents`** | nomenclatures de clés, métrés de matériaux, listes de feuilles, champs calculés ; styles et motifs de ligne, motifs de remplissage, styles d'objet, unités, types de texte et de cote, paramètres globaux, transfert de normes ; activer le travail partagé, sous-projets, recharger la dernière version, emprunter/rendre ; nouveau document depuis un gabarit, enregistrer sous, imprimer | non (opérations hors annulation par `Op(changes="agreement")`) |
| 8 | **`mep_structure`** | circuits, isolation, dimensionnement ; fermes, ferraillage surfacique et linéaire, modèle analytique | non |
| 9 | **`autocad`** | écritures gardées dans AutoCAD (outils `acad_*` de vague M8, scripts `Tools/AutoCad/`) | non |
| 10 | **`beyond`** | instantanés et comparaison de deux états du modèle ; un outil sur plusieurs documents ; ce que le plan justifie en route | non |
| 11 | **Intégration** | fusions dans l'ordre ci-dessus ; listings régénérés ; `uv run --directory server python ../tools/assemble_m8.py --changelog` ; `INSTRUCTIONS`, `PROTOCOL.md`, `SECURITY.md`, `agents/first-session.md` depuis les notes « Pour l'intégrateur » ; aides de `_common.py` factorisées ; `00-status.md` | tous, par définition |

## Tests par tranche

Chaque tranche : `test_m8.py` (générique, déjà écrit, jamais édité) passe sur son fragment ; `test_m8_<domaine>.py` couvre ses arguments envoyés, ses refus avant envoi, ses gestionnaires servis, ses prompts, ses contrôles de selftest (avec un faux add-in et `selftest.run_fragment_checks`), ses règles de lint ; `TypedToolTests` et `TypedToolConventionTests` passent sur ses scripts ; ses classes C# pures ont leurs tests xUnit.
