# Recette dans Revit — création de familles (2026-11-05)

Revit 2026.3 (build 26.3.0.37), add-in `1.0.0+dcde3e9` puis correctifs serveur du même jour, mode Heimdall, document : une copie jetable du gabarit français par défaut (`RIFT_SANDBOX_family.rte`, jamais enregistrée). Scripts : `rift-mcp selftest --write --keep --pid <pid>` et `prototypes/family_recette.py` (à blanc, puis `--keep`), épinglés sur le Revit de la recette (`RIFT_PID`). Rien n'a été fait dans un document de l'utilisateur.

## Résultat par critère de la porte 1

| # | Critère | Résultat | Preuve |
|---|---|---|---|
| 1 | Une famille paramétrique en une demande | **OK** | `create_family` « Metric Furniture » + corps `rift_family` (18 plans de référence, 7 paramètres, 10 cotes étiquetées dont 2 EQ, 2 sous-catégories, plateau + 4 pieds en boîtes verrouillées), 3 types (1600x800, 1200x600, 2000x900) tous flexés `ok` ; instance posée mesurée **1600 × 800 × 750 mm** exactement ; après `--keep` : `.rfa` écrit au chemin déclaré, famille dans le projet, 1 instance ; 1200x600 posée mesure 1200 × 600 × 720. Un seul meuble sur les trois prévus (les deux autres suivent la même voie). |
| 2 | Familles d'annotation | **OK, avec une limite** | Symbole d'annotation générique (lignes de détail + texte) créé et posé ; étiquette de porte créée depuis « Metric Door Tag » avec un **label copié** depuis « Etiquette de porte » de la bibliothèque, posée ; cartouche A3 créé (cadre, cartouche, texte). Limite confirmée (décision incertaine 1) : l'API ne crée pas de label et ne lit ni ne change le paramètre qu'il affiche ; `F.label()` le copie depuis une famille **de même catégorie** (porte → porte, cartouche → cartouche : testé) et refuse clairement sans source ou entre catégories. Les valeurs affichées n'ont pas été vérifiées à l'écran. |
| 3 | Types système | **OK** | Mur « Ext. Voile BA 20 » dupliqué en 5 couches (finition 15, substrat 20, **structure 200 noyau**, isolant 100, finition 15 : 350 mm, enveloppement ouvertures ExteriorAndInterior, extrémités Exterior), validé par `CompoundStructure.IsValid`, gardé et relu : épaisseurs exactes. Sol dupliqué en 2 couches (270 mm). Types de texte et de cote non rejoués (outils existants). |
| 4 | Modifier puis recharger | **OK** | Table gardée, posée 20 fois de plus (21 instances), `edit_family` ajoute « Shelf » (oui/non), « Shelf height », deux plans, une cote, une étagère associée à « Visible », change « Top thickness » à 40 ; flexion `ok`, rechargement : **21 instances avant et après**, 3 types conservés, une entrée « Agent: edit_family ». La conservation des valeurs d'instance n'a pas été vérifiée (pas de paramètre d'instance dans le scénario). |
| 5 | Les 30 gestes | **Partiel** | Rejoués par la recette : 1, 4, 5, 6, 9, 10, 14, 15 ; existants et déjà en recette M3 : 13, 24 ; 28, 29, 30 : refus avec équivalent, rédigés dans les instructions et `first-session.md`. Non rejoués : 2, 3, 7, 8, 11, 12, 16–23, 25–27 (même voie, non exercée). |
| 6 | Rien n'est perdu ni écrasé | **OK** | Essai à blanc de `create_family` avec `save_to` : nombre de familles et de documents identique avant/après, dossier vide, reçu `file.written: false`, document de famille `closed: true`. Après `--keep` : un seul fichier, celui annoncé. Pile d'annulation non lue (pas d'API) : le selftest `family_keep_undo` confirme une entrée « Agent: create_family ». |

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

Le corps en C#, la cible non affichée (`expected_document` sur un document ouvert en arrière-plan), `save_document` avec `save_as`, les gestes non rejoués ci-dessus, et l'aspect des familles à l'écran (vérifications par mesures et reçus seulement).
