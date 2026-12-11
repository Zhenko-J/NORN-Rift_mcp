# Recette dans Revit — création de familles (2026-11-05)

Revit 2026.3 (build 26.3.0.37), add-in `1.0.0+dcde3e9` puis correctifs serveur du même jour, mode Heimdall, document : une copie jetable du gabarit français par défaut (`RIFT_SANDBOX_family.rte`, jamais enregistrée). Scripts : `rift-mcp selftest --write --keep --pid <pid>` et `prototypes/family_recette.py` (à blanc, puis `--keep`), épinglés sur le Revit de la recette (`RIFT_PID`). Rien n'a été fait dans un document de l'utilisateur.

## Résultat par critère de la porte 1

| # | Critère | Résultat | Preuve |
|---|---|---|---|
| 1 | Une famille paramétrique en une demande | **OK** | `create_family` « Metric Furniture » + corps `rift_family` (18 plans de référence, 7 paramètres, 10 cotes étiquetées dont 2 EQ, 2 sous-catégories, plateau + 4 pieds en boîtes verrouillées), 3 types (1600x800, 1200x600, 2000x900) tous flexés `ok` ; instance posée mesurée **1600 × 800 × 750 mm** exactement ; après `--keep` : `.rfa` écrit au chemin déclaré, famille dans le projet, 1 instance ; 1200x600 posée mesure 1200 × 600 × 720. Un seul meuble sur les trois prévus (les deux autres suivent la même voie). |
| 2 | Familles d'annotation | **OK, avec une limite** | Symbole d'annotation générique (lignes de détail + texte) créé et posé ; étiquette de porte créée depuis « Metric Door Tag » avec un **label copié** depuis « Etiquette de porte » de la bibliothèque, posée ; cartouche A3 créé (cadre, cartouche, texte). Limite confirmée (décision incertaine 1) : l'API ne crée pas de label et ne lit ni ne change le paramètre qu'il affiche ; `F.label()` le copie depuis une famille **de même catégorie** (porte → porte, cartouche → cartouche : testé) et refuse clairement sans source ou entre catégories. Les valeurs affichées n'ont pas été vérifiées à l'écran. |
| 3 | Types système | **OK** | Mur « Ext. Voile BA 20 » dupliqué en 5 couches (finition 15, substrat 20, **structure 200 noyau**, isolant 100, finition 15 : 350 mm, enveloppement ouvertures ExteriorAndInterior, extrémités Exterior), validé par `CompoundStructure.IsValid`, gardé et relu : épaisseurs exactes. Sol dupliqué en 2 couches (270 mm). Types de texte et de cote non rejoués (outils existants). |
| 4 | Modifier puis recharger | **OK** | Table gardée, posée 20 fois de plus (21 instances), `edit_family` ajoute « Shelf » (oui/non), « Shelf height », deux plans, une cote, une étagère associée à « Visible », change « Top thickness » à 40 ; flexion `ok`, rechargement : **21 instances avant et après**, 3 types conservés, une entrée « Agent: edit_family ». La conservation des valeurs d'instance n'a pas été vérifiée (pas de paramètre d'instance dans le scénario). |
| 5 | Les 30 gestes | **OK** | Rejoués par `family_recette.py` : 1, 4, 5, 6, 9, 10, 14, 15 ; par `family_gestures.py` (18/18, essais à blanc sauf 26-27) : 2, 3, 7, 8, 11, 12, 16–23, 25, 26, 27 ; existants et déjà en recette M3 : 13, 24 ; 28, 29, 30 : refus avec équivalent, rédigés dans les instructions MCP et `first-session.md`. Détail ci-dessous. |
| 6 | Rien n'est perdu ni écrasé | **OK** | Essai à blanc de `create_family` avec `save_to` : nombre de familles et de documents identique avant/après, dossier vide, reçu `file.written: false`, document de famille `closed: true`. Après `--keep` : un seul fichier, celui annoncé. Pile d'annulation non lue (pas d'API) : le selftest `family_keep_undo` confirme une entrée « Agent: create_family ». |

## Les gestes 2, 3, 7, 8, 11, 12, 16–23, 25–27 (`prototypes/family_gestures.py`, 2026-11-05)

| # | Geste | Résultat |
|---|---|---|
| 2 | Modèle générique basé sur une face | créé depuis « Metric Generic Model face based », boîte verrouillée, flexé ok |
| 3 | Luminaire avec source lumineuse | créé depuis « Metric Lighting Fixture », flexé, posé (boîte englobante élargie par la source lumineuse du gabarit) |
| 7 | Composant de détail paramétrique | « Metric Detail Item » : paramètre, plan de référence, cote étiquetée, lignes de détail, région ; posé dans la vue |
| 8 | Profil | « Metric Profile » : boucle fermée de lignes de détail, flexé |
| 11 | Imbriquer une famille | `F.nest` charge la table `.rfa` de la recette dans une famille neuve et la pose ; posée dans le projet : 1600 × 800 × 750 |
| 12 | Enregistrer une famille chargée dans la bibliothèque | `edit_family` sans corps, `save_to` dossier, `reload: false` : fichier annoncé `<dossier>\<famille>.rfa` |
| 16 | Type de texte | `duplicate_family_type` sur « Note textuelle 1 » |
| 17 | Type de cote | `duplicate_family_type` par id (trois types partagent le nom « Linear Dimension Style » : RIFT demande l'id ; le premier id est un style interne de Revit, copié tel quel) |
| 18 | Style de ligne | `run_modify` : sous-catégorie de Lignes, épaisseur 5, couleur, motif |
| 19 | Type de mur-rideau | `duplicate_family_type` sur « 1m x 2m » |
| 20 | Type de garde-corps | `duplicate_family_type` sur « Type Bateau » |
| 21 | Murs, sol, porte | `run_modify` : 4 murs, 1 sol, 1 porte dans un mur |
| 22 | Cotes et étiquettes | `run_modify` : cote entre les faces d'un mur (5000 mm lue), porte étiquetée avec `F.tag` (texte « 1 ») |
| 23 | Plan, coupe, élévation | `run_modify` : `ViewPlan.Create`, `ViewSection.CreateSection`, `ElevationMarker` |
| 25 | Vue de légende | refus rédigé : l'API ne crée pas de légende vide et le document n'en a aucune à dupliquer |
| 26 | Autre projet en arrière-plan | `open_document background` sur une seconde copie SANDBOX, puis `duplicate_family_type` avec `expected_document` = ce document non affiché |
| 27 | Enregistrer sous | `save_document save_as` sur ce document (fichier écrit), puis `close_document` après l'accord Heimdall |

## Contrôles du selftest

`family_lifecycle` ok (« family created, loaded and rolled back; 1 family document(s) closed »), `family_keep_undo` ok, `kept_change` ok, `dry_run_*` ok. Les lectures ont répondu `MODE_CHANGED` tant que le selftest ne déclarait aucun mode alors que l'add-in en tenait un (choisi par la session MCP en cours) : corrigé le même jour, le selftest suit le mode tenu.

## Décisions incertaines de la porte 3, tranchées

1. **Labels** : copie depuis une famille source de même catégorie ; pas de création, pas de lecture du paramètre affiché. Critère 2 tenu, pas de retour en porte 1.
2. **`LoadFamily` sous le groupe ouvert** : fonctionne (R1), pas de repli en deux temps.
3. **Corps en script** : une table paramétrique complète tient en 32 lignes d'appels `rift_family` ; pas de description JSON nécessaire.
4. **`SaveAs` brut en essai à blanc** : non exercé (les outils passent par `rift_family.save_as`).
5. **Repérage des documents possédés** : `DocumentCreated` est bien levé ; `EditFamily` donne un document au titre vide, suivi et refermé quand même.
6. **Cible non affichée** : non exercée dans Revit.
7. **Préprocesseur** : le garde (`FailuresProcessing`) a suffi ; aucune flexion n'a levé d'avertissement.

## Défauts trouvés dans Revit et corrigés le jour même

- Comparer un document fermé lève une exception (`Document.Equals`) : le garde marque un document possédé fermé avant de le fermer et compare sans erreur.
- `op: compile` compilait en usage « query » et refusait `NewFamilyDocument` à `run_modify` : il suit maintenant `args.mode`.
- Les familles 2D dessinent dans une vue `DrawingSheet` ; un plan de référence créé dans la transaction n'a pas de référence géométrique avant régénération ; `OpeningWrappingCondition.ExteriorAndInterior` ; `CompoundStructure.IsValid` renvoie un triplet en IronPython ; un cartouche se pose en créant une feuille.
- `call_typed` perdait `outcome` quand `save_to` manquait (variable masquée) ; le selftest lisait `documents` au mauvais niveau ; le rechargement d'une famille du modèle par `edit_family` demandait un accord d'écrasement.

## Non vérifié

Le corps en C#, les valeurs d'instance conservées au rechargement, et l'aspect des familles à l'écran (vérifications par mesures et reçus seulement).

## À rejouer après ADR-050 (audit field-delivery R2, R3, R19, R48, R54 ; recette T6)

Code et tests hors Revit le 2026-12-11 ; rien de ceci n'a été joué dans Revit.

1. `create_family` avec `save_to` vers un dossier temporaire, gardé : le `.rfa` apparaît à `save_to` seulement après le choix de garder ; `files[0].written` vrai ; le dossier `%TEMP%\RIFT\stage\<run>` a disparu.
2. Même appel avec un `body` qui lève après `save_as`, puis avec un Discard (politique `ask`) : `save_to` absent (ou, avec `overwrite` sur un fichier existant, inchangé octet pour octet) ; `files[0].written` faux ; dossier de transit supprimé.
3. `SaveAs` d'un document possédé vers un chemin de transit pendant que le groupe de la cible est ouvert : accepté par Revit ; titre du document après coup = nom du fichier de transit (avec ou sans `.rfa` selon l'Explorateur).
4. `create_family` sans `save_to` dans un projet qui contient déjà une famille « Family1 » : la nouvelle famille est chargée sous `name`, « Family1 » est intacte ; même nom en essai à blanc et en run.
5. `run_modify` qui appelle `rift_family.save_as` vers un fichier existant de `writes` en essai à blanc : le reçu porte `files[].existed: true` et Heimdall demande l'accord au moment de garder.
6. `run_modify` qui appelle `fdoc.SaveAs(chemin_de_writes)` directement, run gardé : annulé (`blocked: save_as`, note `save_as_not_staged`), rien d'écrit.
7. `edit_family` sur un `.rfa` (`path`, `overwrite`, `body`) : le fichier source est remplacé seulement si le run est gardé (déplacement après fermeture du document).
8. `edit_family` d'une famille du modèle **sans aucun changement** (pas de `body`) : si Revit renvoie `null` à `LoadFamily` pour une famille identique, `rift_family.load` lève désormais (« did not reload ») au lieu de renvoyer l'ancienne famille. Noter ce que Revit renvoie ; si c'est `null`, décider entre accepter ce refus ou reconnaître le cas « rien à recharger ».
9. `DocumentSavingAs` : `e.PathName` égal, après `Path.GetFullPath`, au chemin de transit passé à `SaveAs` (sinon le garde bloque : `blocked: save_as` sans la note `save_as_not_staged`). Essayer aussi un `%TEMP%` en chemin court 8.3 si le poste en a un.
10. Run gardé dont le déplacement échoue (cible en lecture seule, ou ouverte dans une autre application) : le client voit `outcome: committed`, `files[].written: false` et `guard_notes: [file_move_failed]` ; vérifier que l'assistant et la carte d'activité ne disent pas « enregistré » et que la famille est bien chargée dans le modèle.
11. Deux `rift_family.save_as` vers la même cible dans un même run : le second remplace le fichier de transit, un seul fichier arrive à la cible.

## À rejouer après les correctifs R12, R18, R20 (audit field-delivery, 2026-12-11 ; recette T6)

Code et tests hors Revit (`ScriptTransactionTests`) ; rien de ceci n'a été joué dans Revit.

1. **R12** `create_family` avec un `body` qui pose une contrainte impossible dans la transaction de construction (deux cotes verrouillées contradictoires) : erreur « Revit rolled back the transaction 'rift: create_family: build' in the family » ; aucun fichier transité, rien chargé.
2. **R18** famille à deux types dont l'un viole une contrainte (ex. « Width » = 100 alors que deux plans verrouillés imposent 300) : `flex` rend `ok` pour le type sain et le message de Revit pour l'autre ; `create_family` échoue avec « the family does not flex: … ». Vérifier dans le reçu que le garde **n'a pas** marqué `failure_rolled_back` ni `failures: true` à cause de la flexion (hypothèse : un préprocesseur qui rend `ProceedWithRollBack` avec `SetClearAfterRollback(true)` arrête le traitement avant l'événement `FailuresProcessing`) ; sinon le noter (sans conséquence pour les outils de famille, qui échouent de toute façon, mais un script `run_modify` qui appelle `F.flex` puis continue finirait en `revit_failure`).
3. **R18** après la flexion, le type courant de la famille est celui d'avant (groupe annulé), aucune entrée ne reste dans le document de famille, aucune boîte de dialogue d'erreur n'est apparue (`dialogs` vide).
4. **R18** un `body` qui appelle `F.flex(fdoc)` (dans la transaction de construction) : refus « call it outside a transaction » — vérifier que `Document.IsModifiable` est vrai à ce moment.
5. **R20** `F.visibility(fdoc, solide, plan=False, coarse=False, when_cut=False)` sur une extrusion d'une famille de mobilier : boîte « Visibilité/Graphismes » de l'élément conforme (Plan/RCP décoché, Grossier décoché, « Lorsque coupé en plan/RCP » décoché). Sur une catégorie non coupable, noter si `IsShownInPlanRCPCut = False` est accepté ou lève.
6. **R20** `F.visibility(fdoc, ligne_symbolique, fine=False)` : accepté avec le type `ViewSpecific` (sinon `ArgumentException` « not valid for symbolic curves » : essayer `Model` et corriger `_view_specific`) ; « Uniquement si l'occurrence est coupée » reste décoché par défaut ; `only_when_cut=True` le coche.
