# Recherche : création de familles chez bimwright/rvt-mcp et pyRevit (2026-11-04)

Lecture des sources publiques (GitHub) et de l'installation locale de l'extension MCP de pyRevit. Rien n'a été exécuté. Sources en bas de page.

## bimwright/rvt-mcp (Apache-2.0)

Aucun outil ne crée de famille (ni `NewFamilyDocument`, ni `FamilyManager`, ni `FamilyTemplatePath` dans un outil ; pas de `PostCommand`).

| Outil | Ce qu'il fait | Appels API | Limites |
|---|---|---|---|
| `revit_load_family_from_path` | charge ou recharge un `.rfa` | `doc.LoadFamily(path, opts, out fam)` en transaction ; `IFamilyLoadOptions` paramétré par `overwrite_existing` et `overwrite_parameter_values` | contenu identique : Revit renvoie false (traité comme refus) |
| `revit_export_family_to_path` | enregistre une famille du projet en `.rfa` | `EditFamily` → `SaveAs(path, OverwriteExistingFile)` → `Close(false)` dans un `finally` | refuse in situ et système |
| `revit_duplicate_family_type` | duplique un type (y compris `WallType`, `FloorType`) avec des valeurs | `ElementType.Duplicate` | ne touche pas aux couches (`CompoundStructure`) |
| `revit_send_code_to_revit` | C# Roslyn, `compile_only` | réécriture syntaxique qui repère `OpenDocumentFile`, `NewFamilyDocument`, `NewProjectDocument`, `EditFamily` (`McpDocument.TrackOpened`) et redirige `Close(false)` ; préprocesseur d'échecs qui annule | peut créer une famille, transactions à la charge du script ; « suivre » un document ne vaut pas permission de l'enregistrer ; la réflexion échappe au suivi |
| `revit_batch_execute` | N outils dans un `TransactionGroup` (une entrée Annuler) | `Assimilate` / `RollBack` | document actif seulement |

## Extension MCP de pyRevit (MIT, pyRevit Routes, port 48884 sans authentification)

`execute_revit_code` : `exec()` IronPython sans transaction automatique (`use_transaction` documenté, non implémenté), sans aucun garde : tout est possible, `NewFamilyDocument` et `SaveAs` compris. `save_document` fait `Save` ou `SaveAs` sans restriction. `close_document` passe par `PostCommand(Close)` (l'API refuse `Close` sur le document actif) : asynchrone, sans retour fiable. `place_family` : `symbol.Activate()` puis `NewFamilyInstance`.

## pyRevit 7, « Agent Runtime » (branche develop)

Même idée que RIFT : `run_query` / `run_modify` sous un `TransactionGroup` « Agent: <titre> », différence par `DocumentChanged`, modes essai à blanc, `ask`, `auto`.
- Les documents de famille ouverts par `EditFamily` ou `NewFamilyDocument` ne sont **pas** annulés par l'essai à blanc : ils sont fermés sans enregistrer en fin d'exécution ; seul le `LoadFamily` vers le projet est annulable.
- `Save` / `SaveAs` bloqués pendant une exécution ; la documentation se contredit sur la possibilité d'enregistrer une famille issue d'`EditFamily`.
- `pyrevitlib` : `FamilyLoaderOptionsHandler` (toujours oui), `load_family*`, `create_text_type`, `create_filledregion`, `create_wall`. Les couches passent par `GetCompoundStructure` / `SetCompoundStructure`.
- Skill `family-geometry` : boîte paramétrique (plans de référence, cotes étiquetées, extrusion verrouillée par alignements), testée en 2024 et 2026.

## Ce qui est repris pour RIFT

1. **Cycle de vie complet d'un document de famille dans un seul appel** : `NewFamilyDocument` ou `EditFamily` → transaction dans la famille (`try/except RollBack`) → `LoadFamily(projet, opts)` → `Close(false)` dans un `finally`. Annuler la transaction **avant** de fermer (sinon « Close is not allowed when there is any open sub-transaction » masque l'erreur réelle).
2. `IFamilyLoadOptions` paramétré (`overwrite`, `overwrite_parameter_values`) et un retour `was_overwrite`.
3. Essai à blanc en deux temps : le chargement dans le projet est annulé avec le groupe ; le document de famille est fermé sans enregistrer ; le reçu le dit.
4. Repérage des documents ouverts pendant l'appel, fermeture automatique, rapport de ceux qui restent ouverts.
5. Après rechargement, l'objet `Family` d'origine n'est plus valide : le retrouver par son nom.
6. Gabarits : `Application.FamilyTemplatePath` + sous-dossier de langue, dossier listé plutôt que deviné ; vérifier `OwnerFamily.FamilyCategory` ; l'hébergement ne change plus après création.
7. Types système : `Duplicate` → `GetCompoundStructure` → couches et matériaux → `SetCompoundStructure`. Aucun des deux projets n'en fait un outil : RIFT le fera.
8. Une entrée Annuler par lot, préprocesseur d'échecs qui annule sur erreur.
9. `compile_only` (RIFT l'a déjà : `op: compile`).
10. Enregistrer un `.rfa` neuf seulement sur demande, vers un chemin donné (permission distincte).

## Limites de l'API Revit

- **Familles in situ et masses in situ : aucune création par l'API** (confirmé par Autodesk) ; `EditFamily` les refuse (`Family.IsEditable` false). Équivalents : une famille chargeable, ou un `DirectShape` (pas équivalent à une in situ).
- **Familles système** : on ne crée que des types (`Duplicate`) ; pas de déchargement ni d'export `.rfa`.
- **Document actif** : `Close` interdit, seulement `PostCommand(Close)` (asynchrone, après le retour de la commande, une à la fois).
- `Save` / `SaveAs` échouent tant qu'un `TransactionGroup` de l'API est ouvert sur le document.
- `OpenAndActivateDocument` sous un groupe ouvert lève « An internal error has occurred » mais ouvre le fichier : vérifier `ActiveUIDocument` ensuite.
- Famille neuve : aucun type (`NewType` avant `SetFormula`/`Set`) ; unités internes en pieds ; noms des vues et plans du gabarit dépendants de la langue de Revit.
- Revit 2026 n'installe qu'une partie de la bibliothèque : un `.rft` peut manquer.

## Sources

- https://github.com/bimwright/rvt-mcp — `src/shared/Handlers/Families/{LoadFamilyFromPathHandler,ExportFamilyToPathHandler,DuplicateFamilyTypeHandler}.cs`, `src/server/Tools/FamiliesTools.cs`, `src/shared/Handlers/Runtime/{SendCodeToRevitHandler,BatchExecuteHandler}.cs`, `src/shared/Infrastructure/SendCodeDocumentRewriter.cs`, `docs/send-code.md`
- https://github.com/mcp-servers-for-revit/mcp-server-for-revit-python — `revit_mcp/{code_execution,document,placement}.py`
- https://github.com/pyrevitlabs/pyRevit/tree/develop — `docs/agent-runtime.md`, `pyrevitlib/pyrevit/agent/skills/{family-editing,family-geometry,revit-files,modeling}/SKILL.md`, `pyrevitlib/pyrevit/revit/db/create.py`
- Familles in situ : forum Autodesk « Creating in-place families », « How to create an in-place mass » ; revitapidocs (Family editability).
