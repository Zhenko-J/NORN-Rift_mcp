# Recette M8 — à jouer dans Revit

Fichier assemblé par `tools/assemble_acceptance.py` depuis `recette/<domaine>.md` et les notes
`to_check_in_revit` des fragments (`server/src/rift_mcp/domains/<domaine>.py`) : ne pas l'éditer à la
main, éditer la source du domaine puis relancer l'assembleur.

Règles communes : une copie SANDBOX d'un projet ou d'un gabarit ouverte dans Revit 2026 ; mode
Heimdall ; chaque écriture d'abord à blanc (reçu lu), puis gardée ; `rift-mcp selftest --write`
sur la copie avant et après la vague. Un point joué se coche ici avec la date et le résultat.

## Par où commencer (une fois Revit fermé)

1. Installer l'add-in de la bonne année : `pwsh -File setup.ps1 -CheckOnly`, puis
   `pwsh -File setup.ps1 -Year 2026` (Revit et AutoCAD fermés) ; relancer Revit, « Always Load ».
2. `rift-mcp doctor` : une instance Revit vivante, la bonne version, aucun enregistrement ignoré.
3. `rift-mcp selftest` sur n'importe quel document (lectures seules), puis ouvrir une copie
   SANDBOX et `rift-mcp selftest --write`.
4. `rift-mcp selftest --tools` sur la copie SANDBOX : chaque outil typé joué une fois, écritures à
   blanc ; lire les `failed`, puis les `skipped` faute d'élément (ajouter l'élément à la copie et
   rejouer avec `--only`).
5. `prototypes/model_recette.py` (M7) : les 3 étapes encore à passer.
6. Les points M8 dont un mauvais comportement rendrait l'outil dangereux ou inutile, dans cet
   ordre :
   1. un escalier à blanc (`create_stairs`) ne laisse rien dans le modèle ;
   2. `capture_view` avec une région : le cadrage se fait dans une transaction annulée, la vue de
      l'utilisateur est inchangée ;
   3. `cancel_job` pendant l'attente d'un `run_modify` long : le travail s'arrête, rien n'est
      gardé ;
   4. AutoCAD : un `acad_*` gardé s'annule d'un seul `U` ; un essai à blanc ne laisse aucune entrée
      d'annulation ;
   5. `for_each_document` laisse ouverts et intacts les documents que l'utilisateur avait ouverts,
      ne referme que ce qu'il a ouvert ;
   6. worksharing (`enable_worksharing`, `worksharing_operation`) seulement sur une paire
      central/local jetable, jamais sur un modèle partagé réel ;
   7. `print_sheets` jamais vers une vraie imprimante (une imprimante PDF virtuelle est refusée) ;
   8. `get_activity` : une modification faite à la main apparaît, une modification de RIFT
      n'apparaît pas ; `watch_activity: false` coupe l'enregistrement.
7. Puis le reste, domaine par domaine, dans l'ordre de ce fichier.

## autocad — écritures gardées dans AutoCAD

Rien n'a été joué dans AutoCAD ni dans Revit (ils appartiennent à l'utilisateur pendant le chantier). Toutes les vérifications ci-dessous se font sur une **copie jetable** d'un dessin (nom marqué `SANDBOX`), le mode choisi par l'utilisateur, après installation du build par l'utilisateur. Chaque nom de l'API AutoCAD utilisé par les scripts a été vérifié par réflexion sur les assemblages de référence `AutoCAD.NET` 25.1.0 ; le C# est compilé contre eux. Ce qui suit ne se vérifie qu'en exécutant.

### Chemin de modification (ADR-044)

1. **Une entrée d'annulation.** `acad_edit_layers {operation: create, items: [{name: "RIFT-TEST"}]}` à blanc puis gardé (mêmes arguments, `dry_run: false`) : la ligne de commande affiche une ligne `RIFT kept "acad_edit_layers": 1 added…` ; un seul `U` fait disparaître le calque (`acad_list_layers` identique à avant).
2. **Essai à blanc sans trace.** Après un essai à blanc de chaque écriture : la liste déroulante d'annulation ne gagne aucune entrée `EXECUTEFUNCTION` (l'essai tourne dans le contexte d'application) ; `acad_describe_drawing` est identique ; aucun `*Annuler*` sur la ligne de commande.
3. **Reçu.** `acad_create_entities` de trois lignes sur un calque `A` : `changes.added == 3`, `by_category.LINE.added == 3`, `by_layer.A.added == 3`, trois échantillons portant `handle` et `layer` ; les handles répondent à `acad_get_entities`.
4. **Pas de finaliseur.** Enchaîner 20 lectures et 10 écritures à blanc puis forcer un ramasse-miettes (laisser AutoCAD tourner 2 min) : aucune boîte « unhandled exception » (ADR-039 : le prélude passe maintenant par `rift_tx`, l'enveloppe propriétaire de la transaction).
5. **Transaction imbriquée.** Quand `run_modify` sera ouvert à AutoCAD (voir le changelog, « Pour l'intégrateur ») : un script qui ouvre et valide une transaction imbriquée doit être gardé. S'il revient `rolled_back` avec la note `outside_transaction:N`, AutoCAD émet des événements d'objet à la validation imbriquée : le noter, la garde devra ignorer les événements tant que sa transaction est ouverte.
6. **Mauvais dessin.** Deux dessins ouverts, essai à blanc sur A, l'utilisateur active B, garder : `DOCUMENT_MISMATCH`, B intact.
7. **Annulation en cours.** `cancel_job` sur une écriture longue (2000 entités) : `rolled_back`, raison `cancelled`, rien ne reste.

### Outils

8. `acad_transform_entities mirror` d'un cercle et d'un texte : le cercle copié garde une normale `(0,0,1)` (miroir par un plan vertical, pas par une droite 3D).
9. `acad_insert_block` d'un bloc à attributs : les valeurs données sont visibles, les autres gardent la valeur par défaut de la définition.
10. `acad_set_block_attributes {items: [{block: "<cartouche>", layout: "A1", values: {...}}]}` : seules les valeurs qui changent sont réécrites ; une étiquette absente est dans `skipped`, le reste est fait.
11. `acad_edit_layouts create` puis `add_viewport` (échelle 0.01) : la fenêtre est allumée et montre le modèle autour de `view_center` à 1:100 ; la présentation active ne change pas ; à blanc, la présentation n'est pas créée (LayoutManager sous la transaction de la garde, à vérifier).
12. `acad_replace_text` à blanc : la liste `changes` (ancien → nouveau) est complète ; un MText formaté dont la correspondance est coupée par un code est dans `skipped`.
13. `acad_purge` à blanc liste les calques vides ; gardé (Heimdall demande l'accord), ils disparaissent ; un `U` les ramène.
14. `acad_get_selection` après une sélection faite à la main : les handles correspondent ; la sélection reste.

### Opérations hors annulation

15. `acad_export_pdf` de deux présentations dans un dossier choisi : deux PDF, `BACKGROUNDPLOT` revient à sa valeur, aucune fenêtre de progression ne reste, les présentations ne changent pas (mise en page intacte).
16. `acad_edit_xrefs reload` puis `detach` d'une référence externe ; `attach` d'un DWG au point `[0,0]` : la référence est insérée dans l'espace objet. Heimdall demande l'accord avant chacune.
17. `acad_save_drawing save_as` vers un nouveau `.dwg` ; `acad_close_drawing save: false` sur un second dessin, puis sur le dessin actif (accord demandé en Heimdall).
18. `acad_open_drawing` d'un `.dwg` : il devient actif ; un `.dwt` est refusé.

Ajouté à l'intégration (routage et nom du dessin) :

19. Revit et AutoCAD ouverts, aucun `pid` : `acad_save_drawing` va à AutoCAD, `save_document` à Revit ; avec le `pid` de l'autre hôte, `WRONG_HOST` sans rien envoyer.
20. `run_modify`, `get_change_records`, `record_change`, `list_jobs` et `cancel_job` avec le `pid` d'AutoCAD : servis par AutoCAD.
21. `expected_document: "plan.dwg"` (le nom du fichier seul) sur `run_modify` et sur une écriture `acad_*` : accepté pour le dessin actif `plan.dwg`, `DOCUMENT_MISMATCH` pour `autre.dwg` ; le chemin complet marche aussi.
22. `get_context` dans AutoCAD : `policy.milestone` vaut `M8`, `run_modes` `[query, modify]`.

Points déclarés par le fragment `autocad` :

- [ ] AutoCAD (copie jetable d'un dessin) : acad_edit_layers create puis keep, un seul U efface le calque ; la ligne « RIFT kept » apparaît sur la ligne de commande.
- [ ] AutoCAD : un essai à blanc de chaque écriture (dry_run true) ne laisse aucune entrée EXECUTEFUNCTION dans la liste d'annulation et acad_describe_drawing reste identique.
- [ ] AutoCAD : le reçu d'acad_create_entities (3 lignes sur un calque) donne added 3, by_category LINE 3, by_layer <calque> 3 et des échantillons avec handle.
- [ ] AutoCAD : run_modify (une fois run_modify multi-hôte) qui ouvre et valide une transaction imbriquée est gardé ; s'il est condamné « outside_transaction », noter le cas (les événements d'objet partiraient à la validation imbriquée).
- [ ] AutoCAD : acad_export_pdf de deux présentations écrit deux PDF, BACKGROUNDPLOT revient à sa valeur, aucune fenêtre de progression ne reste ouverte.
- [ ] AutoCAD : acad_edit_xrefs reload et detach sur une copie jetable ; acad_close_drawing save false sur un second dessin ouvert.

## beyond — instantanés, comparaison, plusieurs documents, règles, retour arrière

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). Tout ce qui suit est **non vérifié** et se joue sur des copies SANDBOX, dans un dossier de travail jetable.

### Préparation
- Une copie SANDBOX d'un projet de quelques centaines d'éléments (murs, portes, pièces, vues sur feuilles), ouverte et affichée.
- Deux copies fermées du même projet (`A_SANDBOX.rvt`, `B_SANDBOX.rvt`) et un fichier d'une année antérieure (`OLD_SANDBOX.rvt`, par ex. 2024).
- Un dossier de sortie vide choisi pour l'essai.

### 1. Instantané et comparaison
1. `rift-mcp selftest` : `beyond.snapshot_elements_page` et `beyond.rules_on_views` sont `ok`.
2. `snapshot_elements {categories: ["Walls"], limit: 200}` : `total` = nombre de murs ; un mur a `unique_id`, `type`, `level`, `curve_mm` (extrémités en mm comme dans Revit, à 0,1 mm près), `bbox_mm`, et ses paramètres Commentaires et Hauteur non contrainte avec `u: "mm"`. Mesurer : la page de 200 éléments avec tous les paramètres reste en ligne (pas de `result_ref`) et répond en moins de 10 s.
3. `snapshot_model {folder}` sur tout le projet : le fichier existe, `coverage.*.complete` est vrai, noter durée et taille. Deux instantanés successifs sans changement ne diffèrent que par `taken_utc`.
4. Déplacer un mur de 1000 mm, changer la Marque d'une porte, ajouter un mur, supprimer une porte. `compare_snapshots {before}` (sans `after`) : exactement ce mur `moved_mm: 1000.0`, la Marque avant → après, un mur `added`, une porte `removed`, rien d'autre dans Murs et Portes ; `summary.elements.by_category` le confirme.
5. Le prompt `model_diff` « depuis ce matin » conduit l'assistant à ces appels sans écrire.

### 2. Retour arrière
1. `revert_to_snapshot {snapshot, expected_document}` (essai à blanc) : `plan.set_values` = 1 (la Marque), le déplacement compté dans `not_revertable.moved`, la porte supprimée dans `not_revertable.removed`, le mur ajouté dans `added_left_in_place`.
2. Même appel avec `delete_added: true` : en Heimdall, l'essai à blanc puis la conservation demandent l'accord (suppression). Conservé : **une** entrée d'annulation, la Marque est revenue, le mur ajouté a disparu.
3. Vérifier qu'une valeur de type `Double` sans unité de longueur (ex. une surface saisie) revient par sa valeur affichée.

### 3. Plusieurs documents
1. `open_background_document {path: A}` : aucune fenêtre ne s'ouvre, aucun dialogue ne reste ; `close_background_document {handle}` ferme. Sur le document affiché ou avec un mauvais handle : refusé.
2. `open_background_document` sur `OLD_SANDBOX.rvt` : `upgraded: true`, `saved_in_version` = l'ancienne année. Noter s'il apparaît un dialogue de mise à niveau.
3. `for_each_document {files: [A, B], tool: "get_warnings_summary"}` : deux résultats, `closed: true` pour chacun, les documents ouverts dans Revit après = ceux d'avant.
4. `for_each_document {files: [A, B], tool: "set_element_parameters", arguments, save: true}` en Heimdall : essais à blanc des deux fichiers d'abord, **une seule** question (formulaire ou `CONFIRM_IN_CHAT`) listant les fichiers et les reçus, puis chaque fichier conservé et enregistré sans nouvelle question ; rouvrir A : la valeur est là.
5. Même chose avec un fichier de la liste déjà ouvert par l'utilisateur : il reste ouvert, il est enregistré, il n'est pas fermé.
6. `for_each_document {files: [OLD], mode: "upgrade", save_to}` : nouveau fichier dans l'année courante (BasicFileInfo), source intacte. Puis `overwrite: true` sans `save_to` : `Document.Save()` réussit-il sur un fichier mis à niveau ? (sinon : passer par `save_as` sur le même chemin — à corriger).
7. Fichier partagé (central) sans `detach_workshared` : refusé ; avec : ouvert détaché, jamais enregistré sur le central.

### 4. Règles
1. `check_rules` avec la règle Portes / « Fire Rating » `has_value` : les portes sans valeur listées avec leur id.
2. Pièces : `Area greater 0` signale une pièce non fermée (surface 0) ; `Number has_value` une pièce sans numéro.
3. Copie partagée : `Workset not_equals "<nom>"` compare le nom affiché du sous-projet.
4. `save_rules_to` puis `rules_file` : même résultat.

### 5. Activité de l'utilisateur (`get_activity`, ajouté à l'intégration)
1. `get_activity` (curseur 0) : `enabled: true`, `recording_since` à l'heure du démarrage de Revit.
2. À la main dans Revit : déplacer un mur, annuler, rétablir, changer de vue, sélectionner deux portes, enregistrer. `get_activity` avec le curseur précédent : une entrée `change` (catégorie Murs, 1 modifié, l'id du mur, le nom d'annulation de Revit), `undo`, `redo`, `view_activated` (type de vue, jamais son nom), une seule `selection` (2, Portes), `saved`. Aucune valeur de paramètre ni texte du modèle.
3. Un `create_wall` à blanc puis gardé par RIFT, et un `for_each_document` en lecture : rien de tout cela n'apparaît (ni changement, ni ouverture de document en arrière-plan).
4. 600 sélections successives sur deux documents en alternance : 500 entrées au plus, `lost: true` pour un curseur trop ancien.
5. `"watch_activity": false` dans `config.json`, Revit relancé : `enabled: false`, aucune entrée.

Points déclarés par le fragment `beyond` :

- [ ] snapshot_elements on a project of a few hundred elements: total equals the elements with a category; a wall has unique_id, type, level, curve_mm (ends in mm as in Revit), bbox_mm, and its Comments and Unconnected Height parameters with u: mm; a page of 200 elements with every parameter stays inline (no result_ref) and takes under 10 s.
- [ ] snapshot_model then move one wall 1000 mm and change a door's Mark: compare_snapshots (no after) reports exactly that wall moved_mm 1000.0 and that door's Mark before -> after, nothing else under Walls and Doors.
- [ ] revert_to_snapshot on that state: the dry run lists one value to set (the Mark) and the wall's move under not_revertable; kept, it is one undo entry and the Mark is back.
- [ ] open_background_document on a closed .rvt of an older Revit year: upgraded true, saved_in_version is the old year, no window opens, no dialog stays open; close_background_document closes it; a document shown in Revit is refused.
- [ ] for_each_document with tool get_warnings_summary on two closed files: each opened and closed (closed true), Revit's open documents afterwards are the same as before.
- [ ] for_each_document upgrade of two files of an older year to a save_to folder: two new files in the current year (BasicFileInfo), sources untouched; saving an upgraded file in place (overwrite, no save_to) succeeds with Document.Save().
- [ ] for_each_document set_element_parameters with save in Heimdall: dry runs of every file first, one question (form or CONFIRM_IN_CHAT) listing the files, then each file kept and saved, none asked again.
- [ ] check_rules with a Workset rule on a workshared copy: the Workset parameter is compared by its displayed workset name; a rule on Rooms Area greater 0 flags an unenclosed room.

## core — le socle M8 et `list_scope_boxes`

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). À vérifier, sur une copie SANDBOX d'un projet :

1. `rift-mcp selftest` : la ligne `core.list_scope_boxes_page` est `ok` et compte les zones de définition du document.
2. Les points « to check in Revit » du fragment (`server/src/rift_mcp/m8/core.py`), repris ci-dessous par l'assembleur.
3. Le build installé contient `list_scope_boxes` : `get_context` ne le dit pas, mais `list_scope_boxes {limit: 1}` répond une page au lieu de `tool list_scope_boxes is not available in this build`.

Points déclarés par le fragment `core` :

- [ ] list_scope_boxes on a project with two scope boxes, one rotated: names, ids and the bounding box in mm match Revit's properties (a rotated box reports its axis-aligned extents, `rotated: true`).
- [ ] list_scope_boxes include_users: a plan whose Scope Box parameter names a box, and a grid limited by it, are listed under that box.

## editing_annotation_views — édition, annotation et vues

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). Les noms de l'API (types, méthodes, surcharges, propriétés, valeurs d'énumération) des 25 scripts ont été vérifiés par réflexion sur `RevitAPI.dll` 2026.3 ; ce qui reste à voir, c'est le comportement. À jouer sur une copie SANDBOX d'un projet qui a des murs, des portes, des poteaux, un sol, des grilles sur deux niveaux, des gaines et des canalisations, des pièces avec un schéma de couleurs, une feuille avec deux fenêtres et une révision non émise.

Chaque écriture se joue d'abord à blanc (`dry_run` vrai, reçu lu), puis gardée ; Ctrl+Z annule l'entrée « Agent: … » en une fois.

### Édition (`model`)

1. **reshape_elements** — `trim_corner` sur deux murs en L qui dépassent de 300 et 500 mm : les deux extrémités sur l'intersection des lignes de justification, Revit les joint. `extend_to` de trois murs vers une grille : chaque extrémité la plus proche sur la grille. Mesurer à la cote.
2. `split` d'un mur sans inserts en deux points : trois murs dont les longueurs font l'original ; d'un mur qui porte une porte : refusé avec le message « Split Element ». `split` d'une gaine : `BreakCurve` donne deux gaines ; noter si Revit pose un raccord et quel morceau garde l'id d'origine (le script retrouve le bon morceau à chaque coupure).
3. `offset` de 1000 mm d'un mur droit avec porte : la copie est à 1000 mm à gauche du sens du mur, porte comprise ; d'un arc de ligne de détail : même côté. `copy: false` déplace.
4. `scale` 2 d'une ligne de détail : longueur doublée, milieu fixe ; d'une image : largeur doublée, centre fixe.
5. **align_elements** — trois poteaux sur une grille (`center`), puis `lock: true` dans un plan : déplacer la grille entraîne les poteaux. `wall_face: exterior` d'un mur dont la ligne de justification n'est pas l'axe : la face extérieure sur la grille. Vérifier qu'un poteau dont le point d'insertion n'est pas sur son plan de référence central se verrouille (sinon le message de Revit est rendu).
6. **array_elements** — linéaire 5 × 1000 mm d'un bureau, `associate: false` : 4 copies ; `associate: true` : un groupe de réseau dont Revit change le nombre ; radial 6 × 60° autour d'un point ; vérifier qu'un réseau d'éléments de modèle accepte la vue active passée à l'API.
7. **match_element_properties** — d'une porte vers trois portes d'un autre type, `parameters: ["Comments"]` : types et commentaires identiques ; d'un mur vers une porte : refusé (catégorie).
8. **copy_elements_between** — `to_views` : lignes de détail et texte d'un plan collés dans deux autres plans aux mêmes coordonnées. `to_levels` : murs et sol du niveau 1 vers le niveau 2 : sur le niveau 2, décalage de base conservé, portes une seule fois ; noter ce que devient un mur contraint en haut à un niveau (le script recale la position, la hauteur est à regarder).

### Annotation (`annotation`)

9. **create_spot_dimension** — `elevation` sur un sol dans un plan, 3 points : trois cotes lisant le dessus du sol ; `coordinate` : N/E ; `kind: slope` : le refus. Essayer une famille (table) : les faces d'une instance viennent de `GetInstanceGeometry`, vérifier que leurs références sont acceptées.
10. **create_revision_cloud** — sur une feuille autour d'une fenêtre (`around_element_ids`), et dans un plan à partir d'un polygone : le nuage porte la révision, le cartouche la liste ; une révision émise est refusée.
11. **place_line_based_detail** — une ligne de coupure à travers une coupe : une instance par segment, longueur donnée ; un composant de détail ponctuel renvoie vers `place_family_instance`. Isolant : si c'est une famille de détail linéaire chargée, elle passe ici.
12. **edit_text_notes** — `find: "EXIST"`, `replace_with: "EXISTING"` dans une vue : à blanc, la liste des notes et le nombre d'occurrences ; gardé, le gras et le souligné des notes restent. `add_leader`, `remove_leaders`, `type`, `align`.
13. **edit_dimensions** — `prefix` et `value_override: "EQ"` sur le segment 1 d'une chaîne de trois : seul ce segment change ; `""` rend la valeur ; `reset_text_position`.
14. **edit_tags** — `move_by_mm [500, 0, 0]` et `leader: true` sur des étiquettes de porte ; `leader_end: free` ; changement de type ; une étiquette de pièce prend `move_by_mm` et `head_mm`.
15. **list_annotations** — relit ce qui précède (surcharges par segment, têtes d'étiquettes).
16. **set_datum_extents** / **get_datum_extents** — dans un plan : grilles en `view_specific`, bulles au début seulement, `propagate_all_parallel` : les plans des autres niveaux montrent les mêmes étendues 2D ; `curve_mm` raccourcit une grille dans la vue ; `get_datum_extents` relit le tout.
17. **create_keynote_legend** — une légende de notes clés avec ses champs par défaut ; `place_view_on_sheet` la pose.

### Vues et feuilles (`views and sheets`)

18. **set_plan_view_range** — `cut {offset_mm: 1500}`, `depth {level: "below", offset_mm: 0}` : la boîte « Plage de vue » de Revit montre la même chose ; une plage invalide (haut sous la coupe) est refusée avant tout ; `underlay: "none"` vide le calque de fond ; un gabarit qui contrôle la plage : refus.
19. **set_3d_view** — `orientation: iso_sw`, puis `section_box {mode: elements, element_ids: [murs d'une pièce], margin_mm: 500}`, puis `lock: true` : vue verrouillée, boîte serrée sur les murs ; dans une vue en perspective, `eye_mm`/`target_mm` déplacent la caméra.
20. **duplicate_views** — `as_dependent`, `copies: 2` sur un plan : deux vues dépendantes « <plan> - 1/2 » ; `duplicate` d'une légende : une nouvelle légende.
21. **set_view_crop_shape** — polygone en L dans un plan : Revit montre le cadrage en L (vérifier l'altitude que Revit attend pour les courbes de cadrage d'un plan : le script reprend celle du cadrage courant) ; `reset_shape` rend le rectangle ; décalages du cadrage d'annotation en mm papier ; `scope_box` affecte, `"none"` retire.
22. **list_color_fill_schemes** / **edit_color_fill** — schémas des pièces avec entrées et couleurs ; `set_scheme` sur un plan montre le remplissage ; `set_entries` change une couleur ; `place_legend` pose la légende au point.
23. **set_temporary_view_mode** — `temporary_properties` avec un gabarit, `reveal_hidden`, puis les fins : noter si Revit garde un mode temporaire posé dans une transaction après un essai à blanc.
24. **set_viewport_properties** — type de fenêtre, `label_offset_mm` et longueur du trait déplacent le titre, `rotation: clockwise`, numéro de détail unique sur la feuille.
25. **set_sheet_titleblock** — autre type de cartouche sur trois feuilles ; sur une feuille sans cartouche il est posé à l'origine ; `guide_grid` affecte une grille de guidage existante.
26. **get_view_settings** — sur un plan, une coupe et une vue 3D : plage, cadrage, zone de définition, caméra et boîte de coupe identiques aux propriétés de Revit.

Points déclarés par le fragment `editing_annotation_views` :

- [ ] reshape_elements trim_corner on two walls meeting at an L, one 300 mm short and one 500 mm long past the corner: both ends land on the intersection of their location lines and Revit joins them; extend_to on three walls to a grid: each nearer end on the grid.
- [ ] reshape_elements split of a wall without inserts at two points: three walls whose lengths add up to the original; split of a duct at one point: BreakCurve leaves two ducts (and a union fitting?) and the response lists the new id.
- [ ] reshape_elements offset of a straight wall by 1000 mm: the copy is 1000 mm to the left of the wall's direction, doors copied with it; of an arc detail line: same side.
- [ ] reshape_elements scale 2 of a detail line about its midpoint: length doubled, midpoint fixed; of an image: width doubled, centre fixed.
- [ ] align_elements of three columns to a grid (center) then with lock true in a plan: they sit on the grid and moving the grid drags them; wall_face exterior of a wall whose location line is not its centre: the exterior face lands on the grid.
- [ ] array_elements linear count 5 by_mm [1000, 0, 0] of a desk, associate false: 4 copies 1000 mm apart; associate true: an array group whose number Revit can edit; radial 6 at 60 degrees about a point.
- [ ] match_element_properties from a door to three doors of another type with parameters ['Comments']: types and comments match; a wall to a door is refused (category).
- [ ] copy_elements_between to_views: detail lines and a text note of a plan pasted into two other plans at the same coordinates; to_levels: walls and a floor of level 1 copied to level 2 sit on level 2 with their base offset kept (doors come once, with their walls).
- [ ] create_spot_dimension elevation on a floor in a plan at 3 points: three spots reading the top of the floor; coordinate in a plan reads N/E; kind slope answers the refusal.
- [ ] create_revision_cloud on a sheet around a viewport (around_element_ids) and in a plan from a polygon: the cloud carries the revision and the sheet lists it in its revision block.
- [ ] place_line_based_detail with a break line family across a section: one instance per segment, length as given; a point-based detail component is refused towards place_family_instance.
- [ ] edit_text_notes find 'EXIST' replace_with 'EXISTING' in a view: dry run lists each note and the count of matches; kept, bold and underline of the notes survive.
- [ ] edit_dimensions prefix 'EQ' and value_override 'EQ' on segment 1 of a three-segment string: only that segment changes; '' restores the value.
- [ ] edit_tags move_by_mm [500, 0, 0] and leader true on door tags; leader_end free; type change to another door tag type.
- [ ] list_annotations kinds ['dimension'] contains 'EQ' in the view above: lists the string edited by edit_dimensions with its segment overrides; kinds ['tag'] gives head positions matching Revit's.
- [ ] set_datum_extents in a plan: grids switched to view_specific, bubbles at start only, propagated to the plans of the other levels (propagate_all_parallel): the other plans show the same 2D extents; get_datum_extents reads them back.
- [ ] set_plan_view_range cut {offset_mm: 1500}, depth {level: 'below', offset_mm: 0}: Revit's View Range dialog shows the same; an invalid range (top below cut) is refused before anything changes; underlay 'none' clears the underlay.
- [ ] set_3d_view orientation iso_sw then section_box {mode: elements, element_ids: [a room's walls], margin_mm: 500} then lock true: the view is locked and the box hugs the walls; eye_mm/target_mm in a perspective view moves the camera.
- [ ] duplicate_views option as_dependent copies 2 on a plan: two dependents named '<plan> - 1/2'; option duplicate of a legend: a new legend (an empty one cannot be created).
- [ ] set_view_crop_shape shape_mm an L-shaped polygon in a plan: Revit shows the L crop (check the Z Revit wants for plan crop curves); reset_shape gives back the rectangle; annotation_crop offsets in paper mm; scope_box assigns and 'none' clears.
- [ ] list_color_fill_schemes category Rooms: the schemes, their parameter and entries with colours; edit_color_fill set_scheme on a plan shows the fill, set_entries changes a colour, place_legend places the legend at the point.
- [ ] set_temporary_view_mode temporary_properties with a template, reveal_hidden, then end: check whether Revit keeps a temporary mode made inside a transaction after a dry run.
- [ ] set_viewport_properties on a sheet: viewport type change, label_offset_mm and line length move the title, rotation clockwise, detail number unique on the sheet.
- [ ] set_sheet_titleblock to another A1 title block type on three sheets; on a sheet without one it is placed at the origin; guide_grid assigns an existing guide grid.
- [ ] create_keynote_legend name 'Keynotes': a keynote legend schedule with its default fields; place_view_on_sheet places it.
- [ ] get_view_settings on a plan, a section and a 3D view: view range, crop shape, scope box, camera and section box match Revit's properties.

## know — savoir plutôt que deviner

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). Vérifié hors Revit : la logique de `describe_api` sur l'assemblage de référence Revit 2026.3 (`DescribeApiTests`, `ApiIndexTests`), le serveur (`test_m8_know.py`). À jouer, dans l'ordre, sur le projet ouvert (lecture) puis sur une copie SANDBOX (import) :

1. **Build installé.** `describe_api {name: "Wall"}` répond (et non `tool api.describe is not available in this build`). Mesurer la durée du premier appel (lecture des métadonnées de RevitAPI.dll et RevitAPIUI.dll) et du second (cache) : attendu < 2 s puis < 0,3 s. Noter `api_version` (attendu 26.x pour Revit 2026).
2. **Type.** `describe_api {name: "Wall"}` : `kind` class, `base` `Autodesk.Revit.DB.HostObject`, `api_bases` contient `Element` ; chaque surcharge de `Create` est `static`, avec ses paramètres nommés et `returns: Wall` ; `Flipped` `get: true, set: false` ; `Name` `declared_in: Element`.
3. **Membre absent.** `describe_api {name: "DimensionStyleType.Aligned"}` : `total: 0`, `suggestions` non vide ; `describe_api {name: "DimensionStyleType"}` : `Linear`, `Angular`… avec leurs entiers (comparer à `int(DimensionStyleType.Linear)` lu par `run_query`).
4. **Politique.** `describe_api {name: "UIApplication.PostCommand"}` : `heimdall` dit refusé ; `{name: "Document.Save"}` : `blocked_in_run` dit `save` ; `{name: "Autodesk.Revit.DB.IUpdater"}` : `type.heimdall.python` et `.csharp` renseignés. Un script `run_query` qui nomme `PostCommand` est bien refusé (PolicyError) : la réponse de `describe_api` dit la même chose que la garde.
5. **Hors API.** `describe_api {name: "System.IO.File"}` : `found: false`, note « only the Revit API assemblies ». Aucun autre assemblage n'est décrit.
6. **Assemblages chargés plus tard.** Après un export IFC (qui charge `RevitAPIIFC` s'il ne l'est pas), `describe_api {name: "IFCExportOptions"}` le trouve ; noter si `assemblies` (dans une réponse `found: false`) liste RevitAPIIFC.
7. **Lint W040.** `run_query` avec `x = DimensionStyleType.Aligned` : avertissement W040 dans la réponse, puis l'erreur d'IronPython (`AttributeError`) ; avec `DimensionStyleType.Linear` : pas de W040.
8. **`find_elements_by_key`.** Sur trois murs dont on lit les UniqueId (`run_query`), `{keys: [<uid1>, <uid2>, "inconnu"], by: "unique_id"}` : deux `ids` d'un élément, un vide ; `{keys: ["A101"], by: "parameter", parameter: "Sheet Number", category: "Sheets"}` trouve la feuille.
9. **Aller-retour CSV (copie SANDBOX).** `export_elements_csv {category: "Walls", parameters: ["Comments", "Mark", "Unconnected Height"]}` ; modifier dans le fichier les Comments de trois lignes, la hauteur d'une ligne (même unité que l'export), supprimer un mur du modèle ; `import_parameters {path, expected_document}` : `summary` = 4 `to_apply` au plus, 1 `not_found`, le reste `unchanged` ; reçu de modification ; `dry_run: false` (Heimdall : après l'essai à blanc) : **une seule** entrée d'annulation `Agent: set_element_parameters`, valeurs comme dans le fichier ; un second import du même fichier : tout `unchanged`, rien n'est envoyé.
10. **Type.** Export avec `include_type: true`, changer une colonne `Type: Type Mark` : la valeur va au type (tous ses murs), une seconde ligne du même type avec une autre valeur est `conflict`.
11. **XLSX.** Le même fichier enregistré par Excel en .xlsx (avec une feuille avant celle des données, `sheet` nommé) : même résultat qu'en CSV ; une cellule nombre (hauteur) saisie dans Excel arrive sans `.0`.
12. **Clé par paramètre.** `match_by: "parameter", key_column: "Mark"` avec deux murs de même Mark : la ligne est `ambiguous_key` ; une colonne `Area` : `read_only`.
13. **Accord au-delà de mille éléments.** Un import qui modifie plus de 1000 murs en Heimdall : l'essai à blanc passe, la conservation demande l'accord (formulaire ou CONFIRM_IN_CHAT), comme pour `set_element_parameters`.
14. **Jeux d'outils en session.** Claude Code avec `rift-mcp serve --toolsets-on-demand` : la première liste ne contient que le cœur (environ 40 outils) ; `list_toolsets` montre `model` désactivé ; `enable_toolsets ["model"]` ; `create_wall` devient appelable sans redémarrer le client (notification `tools/list_changed` prise en compte). Noter si le client ne la prend pas en compte (dans ce cas : redémarrer la session, et le signaler).
15. **`describe_tool`.** `describe_tool {name: "set_element_parameters"}` en mode à la demande : schéma complet, exemple avec `dry_run: true`, `listed: false` et l'indice `enable_toolsets`.

Points déclarés par le fragment `know` :

- [ ] describe_api name 'Wall' in Revit 2026: kind class, base HostObject, every Wall.Create overload static with its parameters; the answer comes in under 2 s on the first call and under 0.3 s afterwards (metadata cached).
- [ ] describe_api name 'DimensionStyleType.Aligned': total 0 and suggestions; 'DimensionStyleType' lists Linear, Angular... with their integers.
- [ ] describe_api name 'UIApplication.PostCommand': heimdall says refused; 'Document.Save': blocked_in_run says save.
- [ ] import_parameters on a CSV written by export_elements_csv (Walls, Comments changed on three rows, one id deleted from the model): dry run reports 3 to_apply, 1 not_found, the rest unchanged; kept with dry_run false: one undo entry 'Agent: set_element_parameters', Comments as in the file.
- [ ] import_parameters on an XLSX saved by Excel with match_by parameter, key_column Mark: a duplicated Mark is reported ambiguous_key; a read-only column (Area) read_only.
- [ ] serve --toolsets-on-demand in Claude Code: the first tool list holds the core only; enable_toolsets ['model'] makes create_wall callable without restarting the client (tools/list_changed honoured).

## mep_structure — MEP (circuits, isolation, dimensions, réseaux, zones) et structure (fermes, armatures surfaciques, modèle analytique, charges)

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). Les noms d'API ont été vérifiés par réflexion sur les assemblages de référence Revit 2025, 2026 et 2027 (paquets NuGet de l'API) ; le comportement reste à constater. Tout se joue sur une **copie SANDBOX** d'un gabarit MEP (types de gaines, tuyaux, isolants, tableaux) et d'un gabarit de structure (fermes, armatures, natures de charge), en Heimdall : chaque écriture à blanc d'abord, relue, puis gardée avec les mêmes arguments.

### 0. Défaut M7 de `create_mep_segment` (« The referenced object is not valid »)

Cause retenue (lecture du code et de l'API) : le script lisait avant la transaction les objets `Connector` des extrémités ouvertes voisines (`open_at`), créait la gaine, régénérait le document, puis se reconnectait à ces objets ; un `Connector` est un objet transitoire de l'API qui ne survit pas forcément à la régénération. Quand la connexion échouait, la branche `except` relisait `other.Owner.Id` sur l'objet invalide : l'exception « The referenced object is not valid » remontait alors hors du `try` et faisait échouer tout l'outil. Le cas se produit dès qu'une autre gaine a une extrémité ouverte au point de départ ou d'arrivée (passage répété de la recette M7 : même gaine aux mêmes points). Correction : les connecteurs sont mémorisés par (id du propriétaire, id du connecteur, index) avant la transaction et retrouvés après la régénération ; les messages n'utilisent que ces identifiants ; une gaine dont les deux bouts rencontreraient le même élément (gaine superposée) n'est reliée qu'au départ, avec un avertissement.

À jouer :
1. Gaine A `[0,6000,2500] → [8000,6000,2500]`, 300 × 200 : gardée.
2. Gaine B `[8000,6000,2500] → [8000,9000,2500]` : gardée, `connected` = `[{end: start, element_id: A}]`, pas d'erreur.
3. Gaine C aux mêmes points que A : gardée, `warnings` contient « overlapping segment », jamais « The referenced object is not valid ».
4. Si l'étape 2 échoue encore : noter le message exact et l'état de `A` (connecteurs ouverts via `get_mep_connectors`) — hypothèse suivante : `Duct.Create` refuse un point de départ confondu avec une extrémité ouverte (dans ce cas, passer par `from_connector`).

### 1. Électricité

1. `create_circuit` sur deux prises (`element_ids`), `panel` = un tableau, `load_name` « RIFT test », `rating_a` 16 : `get_panel_schedule` du tableau liste le circuit, son nom de charge, 16 A.
2. `edit_circuit add` d'une troisième prise, puis `remove` de celle-ci : membres relus ; `remove` des deux restantes refusé (« would delete circuit »).
3. `edit_circuit wires` dans le plan du niveau : des fils apparaissent (nombre dans `wires.count`) ; en 2027 `set wire_type` est refusé (la propriété a disparu de l'API).
4. `create_panel_schedule` sans gabarit puis avec : vue créée, `panel_shown` = id du tableau.
5. `get_electrical_settings` : tensions en V, classifications de charge et facteurs de demande conformes à « Paramètres électriques ».

### 2. Ventilation et plomberie

1. `set_mep_insulation add` (25 mm) sur une gaine et son coude, `set` 40 mm, `remove` : épaisseurs relues ; `remove` ne supprime que l'isolant (Heimdall demande l'accord). Idem `kind lining` sur une gaine ; refus sur un tuyau.
2. `create_mep_flex flex_duct` d'une bouche (connecteur ouvert) à l'extrémité d'une gaine : `connected` a deux entrées.
3. `create_mep_placeholder` ×2 en L, `edit_mep_network placeholder_elbow`, puis `convert_mep_placeholders` : gaines et coude réels, ids listés, aucune ébauche restante.
4. `set_mep_size` d'un tuyau à Ø 50 puis Ø 47 (refusé avec un message clair) ; `slope_pct` 1 : extrémité déplacée, pente relue 1 % (−1 % si `slope_down`), `disconnected` signale un bout qui aurait lâché.
5. `create_mep_system mechanical` avec une CTA en `base_equipment` et deux bouches : `BaseEquipment` relu.
6. `edit_mep_system_type duplicate` puis `set` couleur `#D93611`, abréviation, `calculation flow` : relus sur le type.
7. `edit_mep_zone create` avec deux espaces, `remove` d'un ; `get_space_loads` : W, L/s, m² égaux aux propriétés des espaces.
8. `get_routing_preferences` d'un type de tuyau ; `set_routing_preference add` d'un coude (plage 15–50 mm) puis `remove` : visible puis absent dans « Préférences de routage ».
9. `edit_mep_network connect_terminal` (bouche sur la face d'une gaine), `break` à mi-longueur (deux gaines), `tap` d'une gaine sur une principale, `cap` sur les bouts ouverts d'un tuyau puis d'une gaine (`PlaceCapOnOpenEnds` est une méthode de `PlumbingUtils` : à constater pour une gaine).
10. `get_mep_sections` d'un réseau calculé : débit et perte de charge par tronçon en L/s et Pa, chemin critique.

### 3. Structure

1. `create_truss` de 8000 mm sur un niveau, puis à une hauteur hors niveau (plan horizontal) : membrures créées.
2. `create_beam_system` dans une travée 6000 × 4000, `direction_edge` 0, type de poutre donné : poutres parallèles au premier côté.
3. `create_surface_reinforcement` `area`, `path`, `fabric_area`, `fabric_sheet` dans une dalle structurelle : chacun créé ; pour `fabric_sheet`, constater si le panneau est placé dans l'hôte (`FabricSheet.Create(doc, host, type)`), sinon il faudra `PlaceInHost`.
4. `set_rebar_cover cover_mm 35` : type « Cover 35 mm » trouvé ou créé, enrobage commun relu ; `get_rebar_details` le rend.
5. `set_rebar_visibility unobscured` dans une vue 3D, `presentation first_last` sur un jeu : visible.
6. `create_structural_connection` générique poutre/poteau, puis avec un type.
7. `create_analytical_element member` associé à une poutre : `get_analytical_model` rend l'association dans les deux sens ; `panel` sur un contour plan.
8. `create_structural_load point` libre (sans hôte : `InvalidElementId` à constater), `line` sur un élément analytique, `area` sur un panneau : relus par `list_structural_loads` en kN.
9. `edit_load_cases create_nature`, `create_case`, `create_combination` 1,35 G + 1,5 Q : facteurs relus par `get_structural_settings` ; en 2025, `state accidental` refusé proprement.
10. `create_boundary_condition point` à l'extrémité d'un élément analytique (référence de fin de sa courbe, à constater) et `area` sur un panneau.
11. `edit_structural_framing set` (prolongements 100 mm, décalages), `release pinned`, `cope` par un poteau, `join_end` désactivé, `attach` d'un poteau à une dalle puis `detach`.

### 4. Bilan

`get_warnings_summary` avant/après sans nouvel avertissement inattendu ; une entrée d'annulation « Agent: <outil> » par écriture gardée ; à blanc, aucun élément ajouté.

Points déclarés par le fragment `mep_structure` :

- [ ] create_mep_segment (M7 defect fixed in M8): on a SANDBOX copy with a duct [0,6000,2500]->[8000,6000,2500] already there, create a second duct from [8000,6000,2500] to [8000,9000,2500]: kept, connected at its start to the first one, no 'referenced object is not valid'; repeat with the same points as the first duct: kept with a warning, not an error (the end over the first duct is listed in not_connected with the reason).
- [ ] create_circuit on two receptacles with a panel: get_panel_schedule lists the circuit with its load name and rating; edit_circuit remove of the last element is refused.
- [ ] edit_circuit wires in a plan view: NewWires draws one wire run per circuit (arc or chamfer); when it draws none, the call is refused with the members visible in the view.
- [ ] create_panel_schedule without a template: the view is created and GetPanel() is the panel.
- [ ] set_mep_insulation add then set then remove on a duct and its elbow: thickness read back in mm; remove deletes the insulation only (Heimdall asks first).
- [ ] create_mep_flex from an air terminal connector to a duct end: both ends connected.
- [ ] create_mep_placeholder then convert_mep_placeholders: the placeholders are replaced by ducts with fittings and the new ids are listed.
- [ ] set_mep_size on a pipe with slope_pct 1: the end point moves, the slope parameter reads 1 %; a size outside the pipe segment's table is refused with the sizes.
- [ ] create_mep_system with base_equipment: BaseEquipment of the new system is that equipment.
- [ ] edit_mep_system_type set line_color and calculation: read back on the type.
- [ ] edit_mep_zone create with two spaces: the zone lists them; remove one.
- [ ] get_space_loads: values in W, L/s and m2 match the space properties in Revit.
- [ ] set_routing_preference add then remove an elbow rule: the type's routing preferences show it, then not.
- [ ] edit_mep_network connect_terminal (air terminal on a duct face), break at a point (two ducts), tap, cap on a pipe's open ends (and on a duct: PlaceCapOnOpenEnds is a PlumbingUtils method).
- [ ] get_mep_sections on a calculated duct system: flow and pressure loss per section in L/s and Pa.
- [ ] create_truss on a level and create_beam_system in a 6000 x 4000 bay: members created.
- [ ] create_surface_reinforcement area, path, fabric_area and fabric_sheet in a structural floor: each created, bar type and type read back.
- [ ] set_rebar_cover cover_mm 35: a cover type of 35 mm is found or created and the host's common cover reads it.
- [ ] set_rebar_visibility unobscured in a 3D view, presentation first_last on a set.
- [ ] create_structural_connection generic between a beam and a column.
- [ ] create_analytical_element member with physical: the association reads back both ways.
- [ ] create_structural_load point and line on an analytical member: kN values read back by list_structural_loads.
- [ ] edit_load_cases create_case then create_combination 1.35 G + 1.5 Q: factors read back by get_structural_settings.
- [ ] create_boundary_condition point at the end of an analytical member (end reference from AnalyticalElement.GetReference with a start/end point selector) and area on an analytical panel.
- [ ] edit_structural_framing set extensions, release pinned, cope, join_end, attach a column top to a floor and detach it.

## modelling — escaliers, garde-corps, ouvertures, murs-rideaux, toposolides, formes, toits par extrusion, lignes de modèle, plans de référence, DirectShape, murs, pièces et assemblages

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). Les noms d'API ont tous été vérifiés par réflexion sur l'assemblage de référence Revit 2026.3 que la solution référence ; ce qui suit est du **comportement**, à jouer sur une **copie SANDBOX** d'un projet qui a deux niveaux à 3000 mm d'écart (« Niveau 1 », « Niveau 2 »), un mur de base droit, un mur-rideau sans réseau, un plancher, un toit en pente, une poutre et un type de mur empilé avec une occurrence. Mode Heimdall : chaque écriture d'abord à blanc, puis gardée avec les mêmes arguments.

### 0. Préalable
1. `rift-mcp selftest --write` sur la copie SANDBOX : `modelling.list_stairs_page` et `modelling.list_openings_page` sont `ok` ; `modelling.direct_shape_dry_run` est `ok` (volume 1,0 m³, rien ne reste dans le modèle).
2. Les 22 outils répondent (`list_stairs {limit: 1}` rend une page, pas « tool … is not available in this build »).

### 1. Escaliers (`StairsEditScope`, point d'architecture)
1. `create_stairs {kind: straight, base_level: "Niveau 1", top_level: "Niveau 2", start_mm: [0, 0], riser_count: 18, width_mm: 1000}` **à blanc** : la réponse donne 18 contremarches, hauteur 166,7 mm, une volée ; **après** l'appel, aucun escalier dans le modèle (`list_stairs` total inchangé), aucune transaction restée ouverte (une seconde écriture passe). Cela prouve que la portée d'édition s'emboîte dans le groupe de transactions du run et qu'elle est annulée avec lui.
2. La même, **gardée** : une seule entrée d'annulation « Agent: … » ; Ctrl+Z la retire entière.
3. `kind: l_shape`, puis `u_shape` (`gap_mm: 200`) : deux volées et un palier ; `landing: automatic` attendu. Mesurer que la seconde volée part du côté `turn` et que le palier fait `landing_depth_mm` (défaut : la largeur).
4. Hauteur relative : refaire 1. avec un niveau de base à +3000 mm (Niveau 2 → Niveau 3) ; l'escalier ne doit **pas** être décalé de 3000 mm (le z de la ligne de volée est relatif à la base de l'escalier, comme les paramètres « Hauteur de base relative »).
5. `kind: sketched` : une volée (limites gauche/droite, 18 lignes de contremarche, chemin) et un palier à `base_offset_mm: 1500` ; Revit accepte l'esquisse.
6. `railings: true` : noter si les garde-corps sont créés **dans** la portée (champ `railings.count > 0`) ou si l'avertissement renvoie vers `create_railing` ; noter aussi si Revit ajoute de lui-même des garde-corps quand `railings: false`.
7. Une erreur volontaire (`first_run_risers: 17` pour 18 contremarches) : refus lisible, et la portée est annulée (une écriture suivante passe, pas d'escalier fantôme).

### 2. Garde-corps
1. `create_railing {path_mm: [[0,0],[3000,0],[3000,2000]], level: "Niveau 1"}` : un garde-corps au niveau, longueur 5000 mm.
2. `create_railing {host: <id de l'escalier>, position: stringer}` : posé sur le limon.

### 3. Ouvertures
1. `create_opening {kind: shaft, base_level, top_level, boundary_mm: carré 1000}` : la trémie coupe les planchers entre les deux niveaux.
2. `kind: host` sur le plancher, puis sur le toit en pente avec `perpendicular: true` et `false` : découpe verticale ou perpendiculaire.
3. `kind: wall, along_mm: 1000, width_mm: 900, height_mm: 2100` sur le mur droit : ouverture mesurée 900 × 2100 à 1000 mm de l'origine du mur.
4. `kind: structural, face: y` sur la poutre avec un profil dans son plan.
5. `list_openings` : les quatre, avec hôte, niveaux (trémie) et emprise.

### 4. Murs-rideaux
1. `edit_curtain_grid {operation: add_grid_lines, direction: horizontal, positions_mm: [1200]}` puis `vertical, [1500]` sur le mur-rideau **sans** réseau : vérifier que la ligne est bien horizontale puis verticale (le script lit l'orientation et inverse U/V une fois si besoin) ; `get_curtain_grid` rend `position_mm` 1200 et 1500.
2. `add_mullions` (toutes les lignes) : meneaux sur chaque ligne.
3. `remove_segments {grid_lines: [id], near_mm: [...]}` : un seul segment disparaît ; `add_segments` sans point le restaure.
4. `set_panel_types` vers une famille de porte de mur-rideau : panneau remplacé ; un panneau épinglé est désépinglé (avertissement).
5. `get_curtain_grid {part: panels}` : `u_line` et `v_line` renseignés (paramètres `ref` de `Panel.GetRefGridLines` rendus en tuple par IronPython) ; s'ils restent `null`, le noter.

### 5. Toposolide et formes
1. `create_toposolid {level, boundary_mm: carré 20 m, points_mm: 5 points dont [10000, 10000, 1500]}` : le point culmine à cote du niveau + 1500 mm.
2. `edit_toposolid subdivide` (sous-région) puis `excavate` par un plancher : le terrain est creusé ; `remove_excavation` le rebouche.
3. `edit_slab_shape add_points [[x, y, 300]]` sur un plancher : le point est 300 mm **au-dessus** du dessus non modifié (sémantique de `ModifySubElement`) ; `set_offsets` déplace le sommet le plus proche ; `add_split_lines` entre deux coins ; `reset` ; `get_slab_shape` les liste.

### 6. Toit par extrusion, lignes, plans de référence
1. `create_extrusion_roof {level, from_mm: [0,0], to_mm: [8000,0], profile_mm: [[0,3000],[4000,5000],[8000,3000]], end_mm: 10000, name: "RP pignon"}` : plan de référence nommé créé dans le plan du niveau, toit à deux pentes sur 10 m.
2. `create_model_lines` sur un niveau, sur « RP pignon », et sur trois points 3D ; `create_reference_plane` vertical puis par un troisième point ; un nom déjà pris est refusé.

### 7. DirectShape
1. Une boîte, une extrusion et un tétraèdre fermé (`solid: true`) en Modèles génériques, nommés : sélectionnables, nomenclaturables, volume rendu.

### 8. Murs
1. `attach_walls {walls: [mur], target: toit, location: top}` puis `detach` : hauteur rendue avant/après.
2. `edit_wall_profile set` sur le mur droit **sans** profil (`SketchEditScope.StartWithNewSketch` dans le groupe du run) avec un pignon et une ouverture ; à blanc d'abord (mur inchangé après), puis gardé, puis `reset`. Si Revit refuse `StartWithNewSketch`, le message demande un « Modifier le profil » manuel : le noter.
3. `create_wall_sweep` horizontal à 900 mm côté extérieur ; un `reveal` vertical à 1200 mm.
4. `list_stacked_walls` : le type empilé, ses membres de bas en haut lus sur l'occurrence ; `{wall: id}` rend les murs membres.

### 9. Pièces et assemblages
1. `create_parts {elements: [mur]}` puis `divide` par un niveau et une ligne esquissée : pièces listées.
2. `create_assembly {elements: [...], name: "ASM-01"}` : noter si le nom s'applique avant validation ou si l'avertissement renvoie vers `rename_family_type` ; garder.
3. `create_assembly_views {assembly, views: [3d, elevation_front, part_list], sheet: true}` : vues et feuille créées ; sur un assemblage non gardé, refus lisible.

Points déclarés par le fragment `modelling` :

- [ ] create_stairs straight (base Level 1, top Level 2, 3000 mm apart, riser_count 18, width 1000) as a dry run: the answer gives 18 risers, riser height 166.7 mm, one run, and nothing remains in the model afterwards (the stairs edit scope is rolled back with the run's transaction group); kept: one undo entry 'Agent: ...' removes the whole stairs.
- [ ] create_stairs l_shape and u_shape: the two runs meet an automatic landing (landing: automatic), the second run starts at the landing on the turn side; the run line's z is taken relative to the stairs base (a stair whose base level is not at 0 is not shifted).
- [ ] create_stairs sketched: one run from left/right boundaries, 18 riser lines and a path, plus a landing at base_offset_mm 1500: Revit accepts the sketch, risers counted 18.
- [ ] create_stairs railings true: say whether Revit creates the railings inside the stairs edit, or the answer's warning sends to create_railing; and whether Revit adds default railings on its own (railings listed with railings false).
- [ ] create_railing on a path of 3 points on a level (height and base level right) and on a stairs host (treads and stringer).
- [ ] create_opening: shaft between two levels cuts the floors between; host opening in a floor and in a sloped roof (perpendicular true and false); wall opening 900 x 2100 at along 1000 mm; a beam opening with face y; list_openings lists all four with host and extents.
- [ ] edit_curtain_grid add_grid_lines horizontal at 1200 mm and vertical at 1500 mm on a curtain wall without grid: lines are horizontal and vertical as asked (the U/V mapping is read back, and swapped once on an empty grid); add_mullions on them; remove_segments near a point removes one segment; set_panel_types to a door panel family (pinned panels are unpinned first).
- [ ] get_curtain_grid panels: u_line and v_line come back from Panel.GetRefGridLines (ref parameters returned as a tuple in IronPython).
- [ ] create_toposolid from a boundary and 5 points (z above the level): the points' z land at level elevation + z; edit_toposolid subdivide and excavate by a floor.
- [ ] edit_slab_shape add_points [x, y, 300] on a floor: the point is 300 mm above the unmodified top (ModifySubElement offset semantics); set_offsets moves the nearest vertex; add_split_lines between two corners; get_slab_shape lists them.
- [ ] create_extrusion_roof with from_mm/to_mm and a gable profile: the reference plane is created in the level's plan, named, and the roof spans start_mm to end_mm across it.
- [ ] create_model_lines on a level, on a named reference plane and on three 3D points; create_reference_plane vertical and through a third point, name unique.
- [ ] create_direct_shape: a box, an extrusion and a closed tetrahedron mesh (solid true) in Generic Models, named; volume reported; the shape is selectable and scheduled.
- [ ] attach_walls top to a sloped roof then detach; edit_wall_profile set on a straight wall without a profile (SketchEditScope.StartWithNewSketch inside the run's group) and reset; dry run leaves the wall unchanged.
- [ ] create_wall_sweep horizontal at 900 mm, exterior, and a vertical reveal at 1200 mm; list_stacked_walls on a stacked type with one instance lists its members bottom up.
- [ ] create_parts on a wall then divide by a level and a sketched line; create_assembly (name applied before commit, or the warning), kept, then create_assembly_views 3d, elevation_front, part_list and a sheet.

## reliability — rendre fiable ce qui existe

Rien n'a été joué dans Revit (Revit et AutoCAD appartiennent à l'utilisateur pendant le chantier). Tout ce qui suit est **non vérifié dans Revit** ; ce qui est prouvé hors Revit l'est par `test_m8_reliability.py` (faux add-in, vrai canal nommé) et `ReliabilityTests.cs` (vrai `PipeListener`, vrai moteur IronPython, vrai moteur C#). À jouer sur une copie SANDBOX d'un projet, avec l'add-in de cette branche installé (pas de build de test dans le Revit de travail : version distincte, Revit redémarré).

### 1. Annuler pendant l'attente (`list_jobs`, `cancel_job`)

1. Mode Heimdall. Appel A : `run_query {script: "i = 0\nwhile True:\n    i += 1\n", timeout_s: 120}`.
2. Pendant qu'il tourne (dans les 10 s), appel B : `list_jobs`. Attendu : `waiting` contient une ligne `tool: run_query`, `job_id` non vide, `state: running`, `age_s` qui croît d'un appel à l'autre ; `jobs` (côté add-in) contient le même `job_id`, `tool: run_query`.
3. Appel C : `cancel_job {job_id}`. Attendu : `cancel: requested` en moins de 3 s (le canal n'est plus tenu 25 s par l'appel A).
4. Attendu sur l'appel A : il se termine dans les 3 s qui suivent, sur un arrêt (`TIMEOUT`/`cancelled`, selon la réponse actuelle du moteur), Revit réactif.
5. Même chose avec un `run_modify` qui crée des niveaux dans une boucle de 30 s : après l'annulation, aucune entrée `Agent: …` dans la pile d'annulation, aucun niveau créé.
6. Client MCP qui affiche la progression (Claude Code) : pendant l'attente de l'appel A, une notification du type `run_query: job <id> running; cancel_job <id> stops it`. À noter si le client ne l'affiche pas (non bloquant : `list_jobs` suffit).
7. Carte d'activité Revit : pendant un travail long, plus de ligne `running` toutes les deux secondes ; la fin du travail s'affiche une fois.

### 2. Redécouverte dans le même appel

1. `get_context` (sans `pid`), noter `target.pid`.
2. Fermer Revit (par l'utilisateur), le relancer, rouvrir la copie SANDBOX, attendre le ruban RIFT.
3. `get_context` sans `pid` : attendu `ok: true` **au premier appel**, avec `rediscovered: {from_pid, to_pid, reason: TARGET_LOST}` ; plus de `TARGET_LOST` suivi d'un second appel.
4. Avec `switch_target` épinglé sur l'ancien pid : attendu `TARGET_LOST` (la redécouverte ne déplace jamais une cible choisie par l'utilisateur).
5. Un `run_modify` en cours au moment de la fermeture de Revit : attendu une erreur, jamais une seconde exécution sur la nouvelle instance (l'historique de la nouvelle instance ne contient pas ce changement).

### 3. Délais du canal et rotation du secret

1. `rift-mcp doctor` répond comme avant (sonde `health` bornée à 10 s).
2. Rotation : envoyer 25 trames mal signées en moins d'une minute (script de test hors Revit sur le nom du canal) ; attendu une seule rotation (`generation` +1 dans le fichier de découverte), le journal de l'add-in trace la retenue ; le client MCP continue de fonctionner. Après 5 minutes, dix nouveaux échecs font tourner le secret une seconde fois.
3. Un client qui se connecte au canal sans rien envoyer est déconnecté après 10 s (journal : `the client stalled`) ; pendant ces 10 s les appels de RIFT attendent puis passent.

### 4. Expressions régulières et autres appels sans événement de trace

Dans `run_query`, mode Heimdall et Loki (ADR-052 : le délai de correspondance vaut aussi en Loki ; jouer les points 1, 2 et 5 dans les deux modes), `timeout_s: 60` :

1. `import re\nresult = re.match(r'^(a+)+$', 'a' * 40 + '!')` → erreur `RegexMatchTimeout` (« a regular expression ran longer than 5 s… ») en 5 s environ ; Revit reste réactif.
2. `from System.Text.RegularExpressions import Regex\nresult = Regex.IsMatch('a' * 40 + '!', r'^(a+)+$')` → même erreur.
3. `import re\nresult = re.sub(r'\s+', ' ', 'a  b')` → `'a b'` (les motifs ordinaires marchent, sans coût visible sur `audit_families`, qui en compile beaucoup : comparer sa durée avant et après).
4. `import time\ntime.sleep(600)` avec `timeout_s: 3` → `TIMEOUT` en 3 à 4 s.
5. C# : `return System.Text.RegularExpressions.Regex.IsMatch("aaa", "a+");` → refus de compilation « needs a match timeout » ; avec `TimeSpan.FromSeconds(1)` en dernier argument, le script s'exécute.
6. Outil typé qui compile un motif fourni par l'assistant : `analyze_view_names {pattern: "^(a+)+$"}` sur un projet dont une vue s'appelle `aaaa…a!` (40 a) → erreur de script en 5 s environ au lieu d'un Revit figé.

### 5. `rift-mcp selftest --tools`

1. Sur la copie SANDBOX, mode Heimdall ou Loki tenu par l'add-in : `rift-mcp selftest --tools`. Attendu : une ligne `probe` (`n reference(s)`), puis **une ligne par outil typé** (≈160), chacune `ok`, `refused`, `failed` (avec l'erreur) ou `skipped` (avec la raison : « the model has no link… », « changes the user's active view… »).
2. Après coup : la pile d'annulation de Revit est inchangée ; `get_change_records` ne montre que des reçus `dry_run`.
3. Sur un document qui n'est pas une copie SANDBOX : une seule ligne `tools failed: needs a SANDBOX copy…`, aucun outil joué.
4. Relever les `failed` : ce sont des outils cassés **ou** des arguments minimaux à corriger dans `SELFTEST_ARGS` (`server/src/rift_mcp/selftest_tools.py`). Les arguments non vérifiables hors Revit, à confirmer ici : modèle de famille `Metric Generic Model` (nom selon la langue installée), `set_material_assets {thermal: {conductivity}}`, `create_rebar` sur le premier sol (doit être un hôte béton), `create_dimension` sur les deux premiers murs (parallèles ou non), `create_mep_fitting` sur les deux premières gaines.
5. `rift-mcp selftest --tools --only create_wall,list_levels` : deux lignes outils seulement.

Points déclarés par le fragment `reliability` :

- [ ] cancel_job while a call waits: run_query `while True: pass` with timeout_s 120; while it runs, list_jobs (another call) shows the job (tool run_query, state running, age growing); cancel_job with its job_id answers cancel requested and the first call ends within 3 s with outcome cancelled.
- [ ] A long run_modify (a 30 s loop that creates levels) cancelled by cancel_job: the answer says cancelled, no 'Agent: ...' undo entry appears, no created level stays.
- [ ] Rediscovery: get_context once, close and restart Revit (same document), wait for the RIFT ribbon, call get_context without pid: ok at the first call, with rediscovered {from_pid, to_pid}; no TARGET_LOST.
- [ ] A catastrophic regular expression in a Heimdall run_query, then in a Loki one (ADR-052), `import re; result = re.match(r'^(a+)+$', 'a' * 40 + '!')` with timeout_s 60: error RegexMatchTimeout after about 5 s, Revit stays responsive; the same with System.Text.RegularExpressions.Regex.IsMatch.
- [ ] Activity card: during a long job it no longer shows a 'running' line every two seconds (quiet polls are not reported).
- [ ] rift-mcp selftest --tools on a SANDBOX copy: every typed tool appears once as ok, refused, failed or skipped; afterwards Revit's undo list is unchanged and RIFT's history holds dry-run receipts only.

## see — voir Revit, lire et répondre à une boîte de dialogue modale

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier) : tout ce qui suit est **non vérifié**. Vérifié hors Revit : décisions pures (`DialogInspectorTests`, `CaptureMathTests`), routage sur le fil du canal pendant qu'une tâche ne démarre pas (`DialogInspectorTests.Dialog_tools_answer_on_the_pipe_thread…`), outils côté serveur (`test_m8_see.py`). Noms de l'API Revit vérifiés dans la documentation de référence 2026.3 (`ImageExportOptions.FitDirection`, `FitDirectionType`, `View.CropBox`, `BuiltInParameter.VIEWER_VOLUME_OF_INTEREST_CROP`, `WorksharingUtils.GetCheckoutStatus`, `UIApplication.DialogBoxShowing`, `TaskDialogShowingEventArgs.Message`, `MessageBoxShowingEventArgs.Message`). À jouer sur une copie SANDBOX d'un projet, le build installé contenant la tranche :

### capture_view
1. `rift-mcp selftest` : `see.capture_active_view` est `ok` (« 256xN px of <vue> ») et `see.dialog_read` est `ok` (« no dialog »).
2. `capture_view` sans argument sur un plan d'étage : l'image reçue montre la vue active comme à l'écran (style visuel de la vue), côté long 1568 px (`width` ou `height`), `bytes` < 655 360, `downscaled` false pour un plan au trait. La liste Annuler de Revit n'a pas changé ; `%TEMP%` ne contient aucun dossier `rift-capture-*`.
3. Même appel sur une vue 3D ombrée puis réaliste, et sur une feuille A0 : l'image arrive (pas de `PAYLOAD_TOO_LARGE`) ; si `downscaled` est true, `bytes` reste < 655 360. Noter la durée.
4. `capture_view {view: "<numéro de feuille>"}` et `{view: <id>}` : la bonne feuille ; `{view: "inexistante"}` : `BAD_REQUEST` lisible.
5. `capture_view {elements: [<id d'un mur>], margin_mm: 1000}` sur un plan qui a une zone de définition et une zone cadrée visible : l'image est cadrée autour du mur (marge 1 m). **Point à vérifier en priorité** : `Document.ExportImage` accepte-t-il d'être appelé dans une transaction ouverte, et l'image reflète-t-elle la zone cadrée modifiée avant l'annulation ? Si Revit refuse (`EXPORT_FAILED` avec « Exporting is not allowed… »), noter le message : la capture par région devra passer autrement (rognage de l'image). Après l'appel : zone cadrée, visibilité de la zone cadrée et paramètre « Zone de définition » de la vue identiques à avant ; liste Annuler inchangée.
6. `capture_view {region_mm: [[0, 0], [10000, 8000]]}` sur un plan : la région correspond aux coordonnées internes du projet (vérifier avec une cote).
7. Même région sur une coupe : refus lisible si la région est vue par la tranche (« flat in this view ») ; région 3D `[[0,0,0],[10000,0,3000]]` acceptée sur une coupe parallèle à X.
8. Modèle partagé : une vue empruntée par un autre utilisateur → refus « borrowed by another user » ; une vue libre → capture faite **et** la vue n'est plus empruntée par nous après l'appel (Gestionnaire des sous-projets / « Afficher l'historique »). À vérifier : une transaction annulée ne garde pas d'emprunt.
9. Vue en perspective, nomenclature, légende : refus clair pour une région ; la vue entière s'exporte (ou `EXPORT_FAILED` explicite pour une nomenclature).

### get_dialog / answer_dialog (boîte modale)
10. Ouvrir à la main une boîte modale de Revit (ex. Gérer > Paramètres du projet, ou un avertissement « Les éléments se chevauchent » en dessinant deux murs superposés) puis appeler `get_context` : `REVIT_BUSY` avec le titre. `get_dialog` répond **sans attendre** (< 5 s) : `open: true`, `title`, `message`, `buttons` avec `answerable`, `kind`, `reader` (`uia` attendu ; noter si `win32` ou `none`), `revit_window` (la légende de la fenêtre principale contient-elle bien le titre du document ? sinon `answer_dialog` refusera avec `DOCUMENT_MISMATCH` : noter la légende exacte).
11. Pour chaque genre, noter ce que `get_dialog` lit : avertissement jaune de Revit (boutons « OK », « Supprimer les éléments », « Annuler »), `TaskDialog` de Revit (liens de commande), boîte Windows (`MessageBox`), boîte WPF de Revit, dialogue « Enregistrer sous » (doit sortir `file_dialog`), invite « Enregistrer les modifications ? » à la fermeture d'une famille modifiée (doit sortir `save_prompt`), boîte avec zone de saisie (ex. renommer : `form`).
12. Heimdall : `answer_dialog {button: "OK", dialog_key, expected_document}` → formulaire ou `CONFIRM_IN_CHAT` ; après le oui, le bouton est pressé, la boîte se ferme (`closed: true`) et `get_context` ne répond plus `REVIT_BUSY`. Le journal de l'add-in porte « dialog answered: OK in "<titre>" ».
13. Loki : même appel pressé aussitôt. Sans mode choisi : `MODE_REQUIRED`.
14. Refus sans rien presser : `dialog_key` d'une boîte précédente (`DIALOG_CHANGED`), « Enregistrer » dans « Enregistrer sous » (`DIALOG_REFUSED`), « OK » dans une boîte à saisie (`DIALOG_REFUSED`), « Non » à une invite d'enregistrement sans `confirm_button` (`DIALOG_REFUSED`), puis avec `confirm_button: "Non"` : pressé.
15. `dialog_id` : l'enregistreur est armé au démarrage de l'add-in (intégration M8 ; journal de l'add-in : « dialog events recorded (DialogBoxShowing) at start-up »). Sans aucun `capture_view` préalable, provoquer un avertissement : `get_dialog` donne `dialog_id` et `id_source: DialogBoxShowing` ; noter les identifiants vus (ex. `TaskDialog_…`). `dialog_id_note` n'apparaît que si l'armement a échoué (journal : « dialog events unavailable »).
16. Robustesse : appeler `get_dialog` pendant un long calcul sans boîte (régénération d'un gros modèle) : réponse rapide, `open: false` ou la fenêtre de progression de Revit (noter laquelle), Revit non perturbé. Vérifier qu'aucune autre application (AutoCAD ouvert à côté) n'est touchée : seules les fenêtres du processus Revit sont lues.

Points déclarés par le fragment `see` :

- [ ] capture_view on a floor plan, a 3D view and a sheet: the image shows what Revit shows, its long side is 1568 px by default, the undo list is unchanged and no file is left in %TEMP% (rift-capture-*).
- [ ] capture_view with elements=[a wall id] margin_mm 1000 on a plan with a scope box: the image is cropped around the wall, and afterwards the view's crop region, crop visibility and scope box are as before (nothing in the undo list).
- [ ] With a Revit warning dialog open, get_dialog answers within 5 s with its title, message and buttons (reader uia or win32), and answer_dialog presses the chosen button: the dialog closes and the next call no longer answers REVIT_BUSY.
- [ ] In Heimdall, answer_dialog asks first (form or CONFIRM_IN_CHAT); a Save As dialog is only cancelled; a 'save changes?' prompt is refused without confirm_button.

## settings_schedules_worksharing_documents — nomenclatures, réglages et normes du projet, travail partagé, fichiers de documents

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). Les noms d'API des scripts ont été vérifiés par réflexion sur l'assemblage de référence Revit 2026.3 ; le code C# compile contre lui. À jouer sur une **copie SANDBOX** d'un projet (et, pour le travail partagé, sur un couple central/local SANDBOX créé pour l'essai), en Heimdall puis en Loki. Jamais d'impression sur une vraie imprimante pendant la recette : `print_sheets` se joue vers une imprimante PDF avec `to_file`.

1. `rift-mcp selftest` : lignes `settings_schedules_worksharing_documents.project_units` et `.worksharing_state` à `ok`.
2. Lecture : `get_project_standards` pour chacun des 14 `kind` répond une page ; comparer `units`, `line_styles`, `object_styles`, `fill_patterns` (grilles en mm d'un motif `.pat` connu) aux boîtes de dialogue de Revit ; `line_weights` répond les numéros utilisés et la note sur la table non exposée.
3. Nomenclatures : clés (Pièces, `key_parameter`), métré de matériaux (Murs), liste de feuilles, liste de vues, bloc de notes, légende de notes d'identification ; nomenclature de révisions dans un cartouche ouvert en arrière-plan. `edit_key_schedule` : une ligne ajoutée par clé, `Key Name` renseigné, puis `assign` sur deux pièces dont les valeurs suivent la clé. **Point d'API à confirmer** : `TableSectionData.InsertRow(LastRowNumber + 1)` sur la section corps d'une nomenclature de clés crée bien l'élément-ligne, possédé par la vue (`OwnerViewId`).
4. `add_schedule_calculated_field` : pourcentage de Surface par Niveau, paramètre combiné Numéro + Nom ; `kind formula` refusé sans rien changer. `set_schedule_appearance` : totaux généraux avec titre et nombre, en-têtes groupés (ligne d'en-têtes = dernière ligne de la section en-tête : à confirmer), style gras rouge d'une colonne, visible aussi sur la feuille. `remove_schedule_field` demande l'accord en Heimdall. `duplicate_schedule`. `split_schedule segments 3` puis placement du segment 1 sur une autre feuille.
5. Réglages : style de ligne (poids 3, rouge, motif), motif de ligne, motifs de remplissage (lignes, hachures croisées, grilles), styles d'objets (poids en coupe, sous-catégorie nouvelle), unités (Longueur en m à 0,01, virgule décimale), types de texte et de cote (`DIM_LEADER_ARROWHEAD` est-il bien « Marque de cote » ? lire le nom rendu dans `changed`), emplacement (nord géographique 30°, nouveau site nommé, latitude/longitude), vue de démarrage, filtre de phase, paramètre global (création, valeur 3000 mm, formule, cote étiquetée, paramètre de mur associé).
6. `transfer_standards` entre deux projets ouverts : essai à blanc (liste copy/skip/rename), puis conservation ; gabarits de vue, filtres, types de texte, vue de dessin avec son contenu. Vérifier : le document source n'est pas modifié (rien à enregistrer) ; `rename` laisse au document de destination son propre élément sous son nom ; les styles de ligne passent-ils par `CopyElements` de leur `GraphicsStyle` (sinon le noter) ; les légendes se copient-elles entre documents.
7. Travail partagé (couple SANDBOX) : `enable_worksharing` demande l'accord, crée deux sous-projets ; `save_document_as as_central` écrit le central ; `edit_worksets` (création, renommage, visibilité par défaut, masqué dans une vue ; l'annulation de Revit les retire) ; `set_active_workset` (barre d'état) ; `worksharing_operation` borrow (propriétaire vu par `get_worksharing_info`), relinquish, sync avec commentaire et compactage, reload_latest. Refus `AGENT_CONFLICT` quand une autre extension d'agent est chargée.
8. Documents : `new_document` avec un gabarit et sans (métrique) — fichier écrit, refermé, rouvert et affiché ; refus sur un fichier existant. `save_document_as` (compactage, `max_backups 1`), écrasement seulement avec `overwrite` et l'accord. `open_document_with_options` détaché en gardant les sous-projets, audit, `worksets these`. `get_file_info` sur un fichier d'une version antérieure sans l'ouvrir.
9. `print_sheets` vers une imprimante PDF virtuelle (avec ou sans `to_file`) : refus clair qui renvoie vers `export_pdf`, rien n'est imprimé, l'imprimante de la session est remise (joué dans Revit 2026 : une telle imprimante ignore le nom de fichier et ouvre une fenêtre Windows) ; imprimante injoignable : erreur, pas un reçu.

Points déclarés par le fragment `settings_schedules_worksharing_documents` :

- [ ] get_project_standards: every kind answers a page on a project; units match Manage > Project Units; line_styles match Manage > Additional Settings > Line Styles (weight, colour, pattern); fill_patterns grids in mm match a known .pat pattern.
- [ ] create_special_schedule: key (Rooms) with key_parameter, material_takeoff (Walls), sheet_list, view_list, note_block (a generic annotation family), keynote_legend; revision_schedule inside a title block family opened in the background.
- [ ] edit_key_schedule add_rows adds exactly one row per key (InsertRow on the body section at LastRowNumber + 1), its Key Name is set; assign gives rooms the key and their keyed values follow.
- [ ] add_schedule_calculated_field: combined of Number and Name with a separator (no trailing separator); kinds formula and percentage are refused before anything changes.
- [ ] set_schedule_appearance: grand totals with count and title; group_headers groups the two columns' headers (header section last row); a field style in bold red shows in the schedule and on the sheet.
- [ ] remove_schedule_field asks in Heimdall (CONFIRM_IN_CHAT), removes the column and its sorting; duplicate_schedule copies fields, sorting and filters.
- [ ] split_schedule segments 3, then place segment 1 on another sheet: segments listed with their heights in mm; ScheduleSheetInstance.Create with a segment index.
- [ ] set_line_style creates a style under Lines (weight 3, red, Dash) visible in Line Styles; create_line_pattern and create_fill_pattern (lines, crosshatch, grids from a .pat line) appear in their dialogs with the lengths given (drafting on paper, model real size).
- [ ] set_object_style: Walls cut weight and a new subcategory of Doors, as Object Styles shows; set_project_units Length in m with 0.01 and the symbol; decimal comma.
- [ ] set_annotation_type: text type duplicated, font, 2.5 mm, bold, colour; the dimension 'tick mark' is DIM_LEADER_ARROWHEAD (check the parameter label reported); units format of a dimension type in cm.
- [ ] set_project_location: angle to true north 30 deg on a new named site; latitude and longitude show in Manage > Location; set_starting_view and set_phase_filter (Phase Filters dialog).
- [ ] set_global_parameter: Length created, value 3000 mm, formula, labels a dimension, a wall parameter associated follows the value.
- [ ] transfer_standards between two open projects: dry run lists copy/skip/rename; kept, view templates, filters, text types and a drafting view with its content arrive; rename keeps the destination's name on its own element; the source document shows no change (not modified, nothing to save); check whether line styles copy (GraphicsStyle ids).
- [ ] edit_worksets on a workshared copy: create two, rename, default visibility off, hidden in one view; Revit's undo removes them.
- [ ] enable_worksharing on a SANDBOX copy: asks in Heimdall, two worksets exist, then save_document_as as_central writes a central model.
- [ ] worksharing_operation on a central/local pair: borrow elements and a workset (owner shown by get_worksharing_info), relinquish, sync with comment and compact, reload_latest.
- [ ] set_active_workset changes the active workset shown in the status bar; refused for a closed workset.
- [ ] new_document with a template and with none (metric): the file is written, closed, then opened and shown; refused over an existing file.
- [ ] save_document_as with compact and max_backups 1, and over an existing file only with overwrite after agreement.
- [ ] open_document_with_options: detach preserve_worksets, audit, worksets these; the document opens detached with only those worksets open.
- [ ] get_file_info on a central model of an older version: version, central path, worksets, without opening it.
- [ ] print_sheets to a virtual PDF printer (to_file or not) is refused with a pointer to export_pdf, nothing is printed and the session printer is back as it was; an unreachable printer answers an error. Never on a real printer in tests.

## years — RIFT pour Revit 2025, 2026 et 2027

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier ; seul Revit 2026 est installé sur le poste du mainteneur). Ce qui est prouvé hors Revit : `Release R25` et `Release R26` se construisent sans avertissement ni erreur et sont mis en place dans `addin/dist/2025` et `addin/dist/2026` avec leur `SHA256SUMS.txt` ; le code C# de `Rift.Revit` et `Rift.Addin` compile sans erreur ni avertissement contre l'API 2027 et les assemblages de référence de .NET 10 (vérification Roslyn hors SDK, le SDK .NET 10 n'étant pas installé) ; `ScriptApiYearsTests` passe sur les scripts embarqués ; `install.ps1` pose chaque année dans son dossier sur des dossiers temporaires.

À vérifier, année par année, sur une copie SANDBOX d'un projet :

### Revit 2026 (non-régression)

1. `dotnet build addin/rift.sln -c "Release R26"`, Revit fermé, `pwsh -File install.ps1 -Years 2026` : le ruban `NORN` / `RIFT` apparaît, `get_context` répond `version: 2026`.
2. `rift-mcp selftest` puis `rift-mcp selftest --write` sur la copie SANDBOX : mêmes résultats qu'avant la vague (aucune ligne nouvellement en échec).
3. `create_rebar` sur un poteau ou une poutre en béton (forme droite, `layout: single`), à blanc puis gardé : la barre est créée comme avant (chemin `RebarHookOrientation` inchangé en 2026).

### Revit 2025 (poste où Revit 2025 est installé)

4. `pwsh -File setup.ps1 -CheckOnly -Year 2025` : toutes les vérifications passent (« Revit 2025 installed (Release R25) », SDK 8.0.400 ou plus).
5. `pwsh -File setup.ps1 -Year 2025` (Revit fermé) : `%APPDATA%\Autodesk\Revit\Addins\2025\rift.addin` et `rift\SHA256SUMS.txt` présents ; Revit 2025 démarre, « Always Load » une fois, le panneau `RIFT` apparaît.
6. `rift-mcp doctor` : l'instance porte `"revit": "2025"` ; `get_context` répond `version: 2025`.
7. `rift-mcp selftest` puis `--write` sur une copie SANDBOX : compter les lignes `ok`, `skip` et `fail` ; toute ligne en échec qui passe en 2026 est une différence d'API à noter ici avec le message.
8. `run_query` avec `result = doc.Application.VersionNumber` : `"2025"` ; `list_view_templates`, `list_sheets`, `audit_template` preset `all` : réponses complètes (aucun `AttributeError` dans le journal du run).
9. `create_rebar` (forme droite) : chemin `RebarHookOrientation` (2025 n'a pas `BarTerminationsData`), barre créée.

### Revit 2027 (poste où Revit 2027 et le SDK .NET 10 sont installés)

10. `dotnet --list-sdks` montre un SDK 10 ; `dotnet build addin/rift.sln -c "Release R27"` : 0 avertissement, 0 erreur (les règles d'analyse du SDK 10 sont épinglées au jeu 8.0 ; si une règle IDE nouvelle casse le build, la noter ici).
11. `dotnet test addin/tests/Rift.Tests -c "Release R27"` : les tests tournent sous .NET 10 (moteur IronPython 3.4.2 compris) ; noter le total et les échecs.
12. `pwsh -File setup.ps1 -Year 2027` (Revit fermé) puis démarrer Revit 2027 : le panneau `RIFT` apparaît, la carte d'activité et la fenêtre Status s'ouvrent (WPF sous .NET 10), `get_context` répond `version: 2027`.
13. `rift-mcp selftest` puis `--write` sur une copie SANDBOX : comme au point 7.
14. `create_rebar` (forme droite et étrier) : chemin `BarTerminationsData` (sans crochet) ; vérifier que la barre a bien les terminaisons par défaut et la bonne orientation.
15. Un script C# (`run_query` `language: csharp`) : il compile en mémoire sous .NET 10 (Roslyn 4.8 embarqué) et répond.
