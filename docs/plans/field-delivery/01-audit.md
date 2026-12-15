# Field delivery : audit

Branche `field-delivery`, 2026-12-11. Rien n'a été corrigé pendant l'audit : un échec devient un constat.

## Automatique

Aucune commande n'a parlé à Revit. Poste de l'audit : le serveur MCP RIFT de la session tournait et verrouillait
`server/.venv/Scripts/rift-mcp.exe`, si bien que `uv run` (qui resynchronise l'environnement) échouait avec
`os error 32`. Les commandes `uv` ont donc été lancées avec `--no-sync` (même résultat, sans réinstallation).
Ce n'est pas un défaut du dépôt (voir constat `N-1`).

| Commande | Résultat | Remarque |
|---|---|---|
| `dotnet build addin/rift.sln -c "Release R26"` | OK, 0 avertissement | déjà vérifié le même jour sur ce commit, non rejoué |
| `dotnet test addin/tests/Rift.Tests -c "Release R26"` | OK, 3900 réussis | déjà vérifié le même jour sur ce commit, non rejoué |
| `dotnet build addin/rift.sln -c "Release R25"` | OK, 0 avertissement, 0 erreur | |
| `uv run --directory server pytest -q` | OK, 853 réussis (2 min 46) | avec `--no-sync` |
| `uv run --directory server ruff check .` | OK, « All checks passed! » | avec `--no-sync` |
| `uv run --directory server ruff format --check .` | OK, 95 fichiers déjà formatés | avec `--no-sync` |
| `uv run --directory server rift-mcp tools --check` | OK | avec `--no-sync` |
| `uv run --directory server rift-mcp schemas --check` | OK | avec `--no-sync` |
| `uv run --directory server rift-mcp permissions --check` | OK | avec `--no-sync` |
| `uv run --directory server python ../tools/gen_pamphlet.py --check` | OK | invocation de la CI (`.github/workflows`, étape « schemas, permissions and generated tool listings ») |
| `dotnet run --project tools/revit_api_years -- --check` | OK, « revit-api-years.json is up to date » | |

Les commandes `uv ... ` sans `--no-sync` ont toutes échoué avec le même message (fichier utilisé par un autre
processus) tant que le serveur MCP tenait l'exécutable : c'est un effet de poste, pas un échec de vérification.

## Relectures

Six relectures en lecture seule, rien joué dans Revit. Les constats sont fusionnés dans le tableau ci-dessous
(R1 à R70) : le doublon `batch` et trust Shipped (relectures 1 et 4) et le statut de `Commit()` ignoré
(relectures 2, 3 et 4) ne forment qu'une ligne chacun, à la gravité la plus haute.

- **1, socle** (relecteur de code Revit, opus) : 1 bloquant, 3 à corriger, 4 mineurs, verdict bloqué. Non couvert :
  `server.py` (choose_mode, confirm_change), `typed.py`, `run_query.py`, `run_modify.py`, `lint.py` ; ChangeReceipt,
  DocumentClassifier, OwnedDocuments, AskDialog, LeaseManager, JobTable, CSharpEngine, dialog.*, DocumentOp, LinkOp ;
  AutoCAD.
- **2, modélisation** (opus) : 0 bloquant, 3 à corriger, 10 mineurs. Couvre le fragment `modelling.py` et les scripts
  `Tools/Model/*`, `Rooms/create_room.py`, `_common.py`. Zones non précisées par la relecture ; sémantiques Revit à jouer.
- **3, édition, annotation, vues et feuilles** (opus) : 0 bloquant, 5 à corriger, 9 mineurs. Couvre le fragment
  `editing_annotation_views.py` et les scripts associés. Non couvert : non précisé ; plusieurs points restent des doutes.
- **4, familles** (opus) : 2 bloquants, 7 à corriger, 12 mineurs, verdict bloqué. Couvre `_family.py`, `_common.py`,
  `Families/*`, `set_type_parameters.py` et le côté C# (WriteGuard, OwnedDocuments, WritePermits, RunQueryOp,
  FamilyPrelude, TypedToolOp). Non couvert : le reste du serveur hors `typed.py` et `mode.py`.
- **5, interface** (sonnet) : 0 bloquant, 2 à corriger, 9 mineurs, intégrable après les 2 « à corriger ». Non couvert :
  non précisé.
- **6, sécurité** : 2 bloquants, 1 à corriger, 3 mineurs. Couvre la politique de script Heimdall (ADR-036), les chemins
  de fichiers, les données du modèle, le partage terrain (ADR-047), l'ACL du canal, l'écoute réseau. Vérifié sans
  constat : ACL du pipe, absence de socket, `result_ref`, chemins d'écriture, `exec`/`eval` gardés, liste `ask`.

Les doutes (relectures 1, 3, 4, 5) passent à l'état « à vérifier en recette ».

## Recette

Non jouée dans Revit : Revit appartient à l'utilisateur pendant le chantier. Les doutes « à vérifier en recette »
ci-dessous sont listés, avec ce qu'il faut faire et attendre, dans `03-delivery-acceptance.md` §5 (R6 d'abord).

## Constats

| id | zone | gravité | constat | preuve | état |
|---|---|---|---|---|---|
| N-1 | poste / outillage | mineur | `uv run` sans `--no-sync` échoue quand le serveur MCP RIFT tourne : l'exe du venv est verrouillé | `error: failed to remove file ...\server\.venv\Scripts\rift-mcp.exe ... (os error 32)` | ouvert, à noter dans la documentation de vérification si utile |
| R1 | socle, familles | bloquant | `batch` exécute ses items sans `trust` (défaut Shipped) : le corps de `create_family`/`edit_family` passe sans politique Heimdall ; refuser tout item `RunsAsAgent` dans un batch | addin/src/Rift.Scripting/Tools/TypedToolOp.cs:72-73,107-108 ; RunQueryOp.cs:146-148 | corrigé (0b89f49) |
| R2 | familles | bloquant | le .rfa est écrit (SaveAs) avant la décision de garder : un échec ou Annuler laisse le fichier, et avec overwrite l'original est perdu alors que le message dit « rolled back » (touche ADR-041 §1, nouvel ADR) | Families/create_family.py:63-80 ; edit_family.py:61-67 ; RunQueryOp.cs:278-332 | corrigé (f12b4da) |
| R3 | familles | bloquant | `F.load` nomme la famille d'après `fdoc.Title` : peut écraser une famille « Family1 » de l'utilisateur sans accord, échoue si `name` existe | _family.py:990-999 ; create_family.py:65-69 | corrigé (f12b4da) |
| R4 | sécurité | bloquant | la politique Python d'Heimdall se contourne par `string.Formatter` et `typing.get_type_hints` (copies de modules qui gardent les vrais globals : `getattr`, `eval`, builtins réels) | addin/src/Rift.Scripting/Python/ImportGuard.cs:51-57,214-238 ; PythonPolicy.cs:147-155 | corrigé (96b63e3, 7cdf359) |
| R5 | sécurité | bloquant | la politique C# se contourne par `Delegate.CreateDelegate(..., "PostCommand")` : `System.Delegate` absent de `DeniedTypes`, le nom n'est qu'un littéral | addin/src/Rift.Scripting/CSharp/CSharpPolicy.cs:55-68,198-207 | corrigé (9eebd28) |
| R6 | socle | à corriger | `Leftovers` ne cherche les transactions ouvertes que dans les globales du script : une Transaction ouverte dans une fonction ou coupée par le timeout fait échouer `TransactionGroup.RollBack` (doute, non joué) | IronPythonEngine.cs:322-329 ; WriteGuard.cs:176-202 ; ReadGuard.cs:106-125 | à vérifier en recette |
| R7 | socle | à corriger | sans mode tenu, l'add-in adopte le mode déclaré par n'importe quelle requête admise : un 2e client en Loki impose Loki au titulaire | addin/src/Rift.Core/Protocol/RequestRouter.cs:136-141 ; client.py:255-258 ; mode.py:119-125 | corrigé (78aa22b) |
| R8 | socle | à corriger | Heimdall : un `run_modify` dont le dry run annonce `deleted > 0` est gardé sans demande d'accord (seuls les `DELETES` typés et `batch` en demandent) | server/src/rift_mcp/mode.py:159,375-386 | corrigé (0ceb4a2) |
| R9 | modélisation | à corriger | `Level.Elevation` (dépend de la base d'élévation) mélangé à des Z internes : mauvais niveau, pièces mal jugées, reçu faux sur projet à base non nulle | _common.py:494 ; Rooms/create_room.py:88 ; Model/create_level.py:10,34 ; Model/place_family_instance.py:108,130 | corrigé (1267a68) |
| R10 | modélisation | à corriger | `create_level` applique `plan_template` aussi au plan de plafond : exception probable du setter `ViewTemplateId` | Model/create_level.py:30-32 | corrigé (1267a68) |
| R11 | modélisation | à corriger | sémantiques « to check in Revit » non jouées : Z des points de toposolide, Z de `NewFamilyInstance`, boucles intérieures de `Ceiling.Create`, Z des volées (à jouer sur projet à base non nulle) | domains/modelling.py ; create_toposolid.py:22 ; place_family_instance.py:87,129-131 ; create_ceiling.py:29 ; create_stairs.py:121,168 | ouvert |
| R12 | modélisation, édition-vues, familles | à corriger | le statut de `Start()`/`Commit()` est ignoré (RolledBack sans exception) : famille vide sauvée, reçu faux, AttributeError qui masque le message Revit ; lever si non Committed | _common.py:421-426 ; _family.py:148-153 ; create_stairs.py:203,208 ; edit_wall_profile.py:89 | corrigé (5e9d18f) |
| R13 | édition-vues | à corriger | copie vers un niveau : seul le niveau de base est réaffecté, décalage de base et contrainte haute ignorés (mur à hauteur nulle ou négative) (doute, à jouer) | Model/copy_elements_between.py:111-119 | à vérifier en recette |
| R14 | édition-vues | à corriger | la référence par défaut `center` d'une cote cherche une `Line` dans la géométrie du mur : le chemin par défaut des cotes de murs échoue | Annotation/create_dimension.py:17,133-140 | corrigé (73f5174) |
| R15 | édition-vues | à corriger | `align_elements` avec `lock` sur un mur en référence, ou mur sans `wall_face` : `geometry_line_ref` rend None, refus alors que les murs sont annoncés | Model/align_elements.py:49-55,63-66 | corrigé (73f5174) |
| R16 | édition-vues | à corriger | `align_elements` en `center` : famille déplacée par son `LocationPoint` mais verrou sur le plan centre, `NewAlignment` lève si l'origine n'est pas sur ce plan | Model/align_elements.py:67-71,87-90 | corrigé (73f5174) |
| R17 | édition-vues | à corriger | les modes temporaires de vue ne sont probablement pas défaits par l'annulation du dry run : la vue change en Heimdall (doute) | ViewsAndSheets/set_temporary_view_mode.py:41-53 | à vérifier en recette |
| R18 | familles | à corriger | `flex()` ne détecte rien : les échecs de contraintes sortent au Commit, pas à `Regenerate()` | _family.py:950-965 ; create_family.py:57-62 | corrigé (5e9d18f) |
| R19 | familles | à corriger | en dry run `F.save_as` sort avant `SaveAs` : `DecideSaveAs` jamais appelé, Heimdall ne demande pas l'accord d'écrasement pour un `run_modify` | _family.py:978-979 ; OwnedDocuments.cs:124-140 | corrigé (f12b4da) |
| R20 | familles | à corriger | `FamilyElementVisibilitySettings` et `IsShownWhenCut` n'existent pas : `F.visibility` lève NameError à chaque appel | _family.py:752-760 | corrigé (5e9d18f) |
| R21 | familles | à corriger | valeurs `ELEM_REFERENCE_NAME` peut-être décalées (12 Not a Ref, 13 Strong, 14 Weak) (doute) | _family.py:19-22,270-273 | T-14 : confirmé en recette T6, corrigé le 2026-12-14 (rejoué en recette le 2026-12-14, réussi) |
| R22 | familles | à corriger | `NewBlend` avec deux profils coplanaires (doute) | _family.py:647-660 | T-15 : confirmé en recette T6 (`code 1` pour toute forme), corrigé le 2026-12-14 (rejoué en recette le 2026-12-14, réussi) |
| R23 | interface | à corriger | `PaintToggle` non protégé dans `Ribbon.Build` : une exception du rendu LED empêche la création des boutons status, mode et history | addin/src/Rift.Revit/Ui/Ribbon.cs:101 | corrigé (b4b6e0f) |
| R24 | interface | à corriger | `Build()` appelé depuis le `DispatcherTimer` sans garde, et les décodages d'icône ne rattrapent que `InvalidOperationException` : exception non gérée au dispatcher de Revit | addin/src/Rift.Ui/Windows/RiftWindow.cs:147,182 ; StatusWindow.cs:114,290 ; Look.cs:252-259 | corrigé (b4b6e0f) |
| R25 | sécurité | à corriger | le partage terrain pousse chaque heure tout le dossier des runs (script, requête, résultat, historique, logs, config) alors que `field-report` ne lit que `response.json` ; la rédaction est partielle, premier envoi sur 14 jours | server/src/rift_mcp/share.py:187-196 ; support.py:164-170 ; field.py:124 | corrigé (578b9d6) |
| R26 | socle | mineur | `Completed?.Invoke` hors try et `EnqueueUi` n'attrape que `OperationException` : connexion fermée sans réponse après un changement gardé, relance possible | RequestRouter.cs:224 ; Host.cs:574-584 | ouvert |
| R27 | socle | mineur | second `Raise()` après TimedOut seulement journalisé : `REVIT_BUSY` trompeur après 30 s | addin/src/Rift.Revit/Dispatch/RevitDispatcher.cs:158-162 | ouvert |
| R28 | socle | mineur | `expected_document` par titre seul : deux documents de même titre passent | addin/src/Rift.Scripting/Runs/RunQueryOp.cs:765-767 | ouvert |
| R29 | socle | mineur | `_stopping.Dispose()` après un Join borné à 2 s, ExternalEvent jamais libéré | PipeListener.cs:102-103 ; Host.cs:309-343 | ouvert |
| R30 | modélisation | mineur | `getattr(ElementTypeGroup, group)` sans défaut : la chaîne de repli est inutile | create_railing.py:15-16 ; create_stairs.py:104-105 | ouvert |
| R31 | modélisation | mineur | `base_offset_mm` ignoré en silence sur un garde-corps | create_railing.py:58-62 | ouvert |
| R32 | modélisation | mineur | contour de `edit_wall_profile` sur la ligne de justification, peut être hors du plan d'esquisse (doute) | edit_wall_profile.py:30-36,87 | à vérifier en recette |
| R33 | modélisation | mineur | `edit_slab_shape` met tous les points à `bb.Max.Z` (doute) | edit_slab_shape.py:17,28,37 | vérifié en recette T6 le 2026-12-14 (Revit 2026.3), rien à corriger |
| R34 | modélisation | mineur | `edit_toposolid` : présence en 2026 de `CanBeExcavatedBy`/`ExcavateBy`/`RemoveExcavationBy`, ordre de `CreateSubDivision` (doute) | edit_toposolid.py:28,34-38 | vérifié en recette T6 le 2026-12-14 (Revit 2026.3), rien à corriger |
| R35 | modélisation | mineur | pente de toit écrite et relue avec la même hypothèse : relire par `ROOF_SLOPE` | create_roof.py:101-112 | ouvert |
| R36 | modélisation | mineur | distance horizontale non bornée dans `create_wall_sweep` | create_wall_sweep.py:28-40 | ouvert |
| R37 | modélisation | mineur | `UV(at[0], at[1])` avant le contrôle de longueur : IndexError dans `create_room` | Rooms/create_room.py:57-59 | ouvert |
| R38 | modélisation | mineur | plan de référence dans une vue feuille, nomenclature ou 3D : exception API brute | create_reference_plane.py:17 | ouvert |
| R39 | édition-vues | mineur | `place_line_based_detail` accepte une feuille : exception brute | Annotation/place_line_based_detail.py:10-12,24 | ouvert |
| R40 | édition-vues | mineur | nomenclature sur feuille : le point est le coin haut-gauche, pas le centre (doute) | Sheets/place_view_on_sheet.py:10-17 | à vérifier en recette |
| R41 | édition-vues | mineur | valeurs des schémas de remplissage couleur en unités internes, pas en mm | ViewsAndSheets/list_color_fill_schemes.py:13-24 ; edit_color_fill.py:20-31,86,99 | ouvert |
| R42 | édition-vues | mineur | mise à l'échelle d'image : centre non garanti (doute) | Model/reshape_elements.py:283-284,317-318 | à vérifier en recette |
| R43 | édition-vues | mineur | `TagText`/`HasLeader`/`TagOrientation` hors try : une étiquette fait échouer toute la liste | Annotation/list_annotations.py:59-60 | ouvert |
| R44 | édition-vues | mineur | `crop` non refusé sur une légende | ViewsAndSheets/set_view_properties.py:94 | ouvert |
| R45 | édition-vues | mineur | `lock true` sur une vue 3D déjà verrouillée (doute) | ViewsAndSheets/set_3d_view.py:140-141 | à vérifier en recette |
| R46 | édition-vues | mineur | copie élément par élément : jonctions perdues, un seul `CopyElements` par niveau suffirait | Model/copy_elements_between.py:102-103 | ouvert |
| R47 | familles | mineur | profil de sweep dans le plan du chemin (doute) | _family.py:626-643 | vérifié en recette T6 le 2026-12-14 (Revit 2026.3), rien à corriger |
| R48 | familles | mineur | `written:true` dès le pré-événement SavingAs : confirmer sur SavedAs | WriteGuard.cs:503-511 | corrigé (f12b4da) |
| R49 | familles | mineur | `edit_family` écrase la source par SaveAs vers son propre chemin (doute) | edit_family.py:44-45,62 ; WriteGuard.cs:501 | vérifié en recette T6 le 2026-12-14 (Revit 2026.3), rien à corriger |
| R50 | familles | mineur | famille par id avec `save_to` dossier : noms calculés différemment, refus systématique | typed.py:637-644 ; edit_family.py:41-43 | ouvert |
| R51 | familles | mineur | `nest` ignore `on` et laisse un SketchPlane orphelin | _family.py:938 | ouvert |
| R52 | familles | mineur | `shared` écrit côté hôte puis ignoré | _family.py:943-946 | ouvert |
| R53 | familles | mineur | annotation sans `view` : prend l'ActiveView du document affiché | _family.py:1035 | ouvert |
| R54 | familles | mineur | `LoadFamily` null en écrasement : renvoie l'ancienne famille au lieu de lever | _family.py:995-999 | corrigé (f12b4da) |
| R55 | familles | mineur | `box` verrouille dans la vue en plan, élévation en repli (doute) | _family.py:603-608 | vérifié en recette T6 le 2026-12-14 (Revit 2026.3), rien à corriger |
| R56 | familles | mineur | `set_type_layers` accepte des cores non contigus | set_type_layers.py:60-61 | ouvert |
| R57 | familles | mineur | `set_type_parameters` accepte un id d'instance | Elements/set_type_parameters.py:7-8 | ouvert |
| R58 | familles | mineur | `duplicate_family_type` ne trouve pas les familles système : repli `ElementType.FamilyName` | duplicate_family_type.py:5-7 | ouvert |
| R59 | interface | mineur | `UiWindows.Show` inscrit dans `s_open` avant `Show()` : si `Show()` lève, le panneau ne se rouvre plus | RiftWindow.cs:234-237 | ouvert |
| R60 | interface | mineur | `ThemeChanged`, `ViewActivated`, `DocumentClosing` jamais désabonnés | Ribbon.cs:149 ; Host.cs:118,128 | ouvert |
| R61 | interface | mineur | API de thème ≥ 2024, sans objet tant que les cibles restent ≥ 2025 | Ribbon.cs:366-376 | ouvert |
| R62 | interface | mineur | `Glass.Changed` statique désabonné seulement sur `Unloaded` (doute) | Kit/GlassButton.cs:94-99 | à vérifier en recette |
| R63 | interface | mineur | clic sur le flyout lance `DragMove`, Esc ferme la fenêtre au lieu du flyout (doute) | RiftWindow.cs:90-110 ; GlassButton.cs:57-75 | à vérifier en recette |
| R64 | interface | mineur | `TogglePause` touche un `PushButton` depuis un clic WPF hors contexte API (doute) | Host.cs:374-377,434 ; StatusWindow.cs:87 | à vérifier en recette |
| R65 | interface | mineur | icône et échelle mises en cache au premier DPI, non invalidées à `OnDpiChanged` | StatusWindow.cs:111 ; Ribbon.cs:64,76 | ouvert |
| R66 | interface | mineur | `Coexistence.Detect` (GetAssemblies) deux fois par seconde sur le thread UI | Host.cs:416 ; StatusWindow.cs:75-79 | ouvert |
| R67 | interface | mineur | largeurs fixes pensées pour Space Mono, à vérifier avec le repli Consolas | Look.cs:61 ; Design/tokens.xaml:13,65-66 | ouvert |
| R68 | sécurité | mineur | la politique Python passe quand l'analyse échoue (fail-open) : sûreté fondée sur l'identité de deux grammaires, pas d'exploitation démontrée | addin/src/Rift.Scripting/Python/PythonPolicy.cs:65-69 ; ExceptNarrower.cs:63-78 | corrigé (3faca69) |
| R69 | sécurité | mineur | `to_csv` ne neutralise pas les cellules commençant par `=`, `+`, `-` ou `@` (injection de formules à l'ouverture dans Excel) | server/src/rift_mcp/tools/ops.py:79-85 | corrigé (578b9d6) |
| R70 | sécurité | mineur | `field-report` décompresse `response.json` sans limite de taille (bombe de décompression) | server/src/rift_mcp/field.py:154 | corrigé (578b9d6) |
| R71 | modélisation | mineur | restes de Level.Elevation utilisé comme cote interne ou différence : dz de la copie entre étages (sans effet tant que les deux niveaux ont la même base), tri des niveaux du projet hôte dans _family.py (1200), sonde selftest_tools.py (niveaux au-dessus) | Model/copy_elements_between.py:99 ; Tools/_family.py:1200 ; server/src/rift_mcp/selftest_tools.py:264-265 | ouvert, après livraison |

Aucun constat bloquant `A-n` : toutes les commandes de l'audit automatique passent.
