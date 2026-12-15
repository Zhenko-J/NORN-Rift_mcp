# Field delivery : recette T6 — ce qu'il faut jouer, dans l'ordre

Liste unique de la recette de livraison (revue finale I4, 2026-12-11). Rien de ceci n'a été joué dans Revit.
Document : une copie `SANDBOX` d'un projet désigné par le mainteneur (Task 6, Step 0 et 1). Mode demandé au mainteneur ;
Heimdall par défaut pour les points qui parlent d'accord ou d'essai à blanc. Chaque point se coche : réussi / échec
(`T-n` dans `01-audit.md`) / limite connue (écrite).

## 0. Préalable

1. `get_context` : document actif = la copie SANDBOX, sinon arrêt.
2. `uv run --directory server rift-mcp selftest --tools` : chaque échec devient un `T-n`.

## 1. Fichiers de recette M8 (`docs/plans/m8-everything/acceptance/`)

Jouer dans cet ordre, tous les points de chaque fichier :

1. `core.md`
2. `reliability.md` (dont §6 mode par le seul titulaire du bail, R7 ; §7 accord avant de garder du code qui supprime,
   R8/ADR-051, cas de cascade compris ; §8 interface, R23/R24)
3. `see.md`
4. `know.md`
5. `modelling.md` (dont §10 transaction annulée par Revit, R12 ; §11 altitudes de niveau et gabarit de plafond, R9/R10)
6. `editing_annotation_views.md` (cotes de murs et alignement, R14/R15/R16)
7. `settings_schedules_worksharing_documents.md` : **nomenclatures et `save_document_as` seulement**

## 2. Familles (`docs/plans/family-authoring/05-acceptance.md`)

1. Un aller-retour `create_family` → `edit_family` (table paramétrique, `save_to` vers un dossier temporaire).
2. Section « À rejouer après ADR-050 » : les **11** points, dans l'ordre. Points à risque : 3 (`SaveAs` vers le transit
   pendant que le groupe de la cible est ouvert), 8 (`LoadFamily` qui rend `null` sur un `edit_family` sans
   changement : noter ce que Revit rend et trancher), 9 (`e.PathName` de `DocumentSavingAs` = chemin de transit),
   10 (`written: false` visible, rien ne dit « enregistré »).
3. Section « À rejouer après les correctifs R12, R18, R20 » : les **6** points (préprocesseur de `flex` contre
   l'événement `FailuresProcessing` du garde : point 2).

## 3. Politique de script Heimdall (F1, fail-closed, revue finale I1)

1. Quelques scripts ordinaires en Heimdall (`run_query`, `run_modify`) et corps de famille : blocs `with`, classes avec
   `__init__`, f-strings, compréhensions. Attendu : ils compilent et tournent comme avant.
2. Un corps de `create_family` avec une faute de syntaxe délibérée (`x = (`) : attendu une `SyntaxError` avec sa ligne,
   pas « the policy could not analyse this script ».
3. Une chaîne constante contenant `__` (ex. `"____"`) : attendu `PolicyError` lisible (limite connue, ADR-048 §2).

## 4. Audit de gabarit

1. `audit_template` sur la copie : attendu les documents p1 à p6 et `00_TOUT` dans la réponse, aucune erreur.
2. `audit_template_write` vers un dossier temporaire : attendu les fichiers écrits à ce dossier seulement.

## 5. Doutes de l'audit « à vérifier en recette » (`01-audit.md`), R6 d'abord

| id | à faire | attendu |
|---|---|---|
| R6 | `run_modify` (essai à blanc, puis gardé) dont une **fonction** ouvre une `Transaction` sans la fermer ; puis un script qui ouvre une transaction et dépasse le délai (`timeout_s` court, boucle) | le run échoue proprement, le groupe est annulé, **aucune transaction ne reste ouverte** dans le document (un `run_query` suivant marche, Revit ne signale rien, la pile d'annulation n'a pas d'entrée orpheline). Sinon : `T-n` bloquant |
| R13 | `copy_elements_between` d'un mur vers un autre niveau, mur avec décalage de base et contrainte haute sur un niveau | mur copié de même hauteur, décalage et contrainte haute cohérents avec le niveau cible ; pas de hauteur nulle ou négative |
| R17 | `set_temporary_view_mode` en essai à blanc (Heimdall) sur la vue active | la vue n'a plus de mode temporaire après l'essai à blanc |
| R21 | corps de famille avec `F.ref_plane(..., reference=)` `strong`, `weak`, `none`, puis `left`, `front`, `bottom` | Propriétés de chaque plan dans Revit : « Est une référence » = Forte, Faible, Pas une référence, Gauche, Avant, Bas (table `REFERENCE` de `_family.py` juste) |
| R22 | `F.blend` (base et sommet tracés dans le même plan d'esquisse `ref_level`, `height_mm` donné) | raccord créé, hauteur juste ; sinon noter l'exception de `NewBlend` |
| R32 | `edit_wall_profile` sur un mur dont la justification n'est pas l'axe (nu extérieur) | profil appliqué, mur intact ; pas d'erreur « hors du plan d'esquisse » |
| R33 | `edit_slab_shape` sur un sol incliné ou décalé, points sans Z explicite | points ajoutés à la cote attendue, pas tous au `Max.Z` de la boîte |
| R34 | `edit_toposolid` en Revit 2026 : excavation (`ExcavateBy`, `RemoveExcavationBy`) et sous-division | les membres existent (pas d'`AttributeError`) ; sous-division créée dans l'ordre attendu |
| R40 | `place_view_on_sheet` d'une nomenclature à un point donné | noter si le point est le coin haut-gauche ou le centre ; le reçu et la description doivent dire le vrai |
| R42 | `reshape_elements` mise à l'échelle d'une image | l'image garde son centre (ou noter le point fixe réel) |
| R45 | `set_3d_view` `lock: true` sur une vue 3D déjà verrouillée | pas d'exception, reçu cohérent |
| R47 | `F.sweep` avec un profil dessiné dans le plan du chemin | balayage créé ; sinon noter le message et le plan attendu |
| R49 | `edit_family` sur un `.rfa` avec `path` = `save_to` = son propre chemin, `overwrite`, gardé | le fichier source est remplacé une fois, après fermeture du document de famille (ADR-050), sans erreur de verrou |
| R55 | corps de famille `F.box` verrouillé, gabarit sans vue en plan « Niveau de référence » | boîte verrouillée dans une élévation en repli, flexion `ok` |
| R62 | ouvrir puis fermer plusieurs fois la fenêtre Status et l'historique, changer l'opacité | pas de fuite visible (opacité toujours appliquée, aucun avertissement au journal), pas d'exception |
| R63 | cliquer dans le menu d'opacité, puis Échap | le clic ne déplace pas la fenêtre ; Échap ferme le menu, pas la fenêtre |
| R64 | `pause` / `resume` depuis le panneau RIFT (clic WPF) | le bouton du ruban suit l'état, aucune exception « hors contexte API » au journal |

## 6. Après la recette

`00-status.md` de M8 : tranche 11, ce qui est joué ; `01-audit.md` : chaque doute passe à « vérifié » ou devient un
`T-n`. Les `T-n` bloquants ou « à corriger » passent par la boucle de Task 4, puis on rejoue le point.
