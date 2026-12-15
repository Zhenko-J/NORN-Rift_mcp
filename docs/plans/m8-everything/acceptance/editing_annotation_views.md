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
8b. **align_elements, murs et verrou (R15, R16)** — `reference` = un mur, `lock: true` dans un plan : les éléments sont déplacés, aucun verrou, `warnings` dit pourquoi (la ligne de justification d'un mur n'est pas une référence). Même essai avec `reference_face: exterior` (puis `interior`) : l'alignement existe, déplacer le mur entraîne l'élément. Un mur aligné avec `lock` sans `wall_face` : déplacé, avertissement. Une famille dont l'origine n'est pas sur son plan central, `center` + `lock: true` : déplacée par son point d'insertion, verrou refusé par Revit, `warnings` le dit et l'alignement n'est pas créé ; si Revit accepte, noter l'écart entre le point d'insertion et le plan.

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
17b. **create_dimension, murs (R14)** — deux murs parallèles sans `reference` : `reference: auto` au reçu, chaque mur donne ses deux faces (4 références, segments épaisseur / vide / épaisseur). `reference: exterior`, puis `interior` : une face par mur. `reference: center` sur un mur : refusé avec le message qui renvoie à `auto` ; si Revit rend une référence d'axe, le dire pour réactiver le centre. Un mur + une porte en `auto` : faces du mur, centre de la porte. `references: [{id: <mur>}, {id: <mur>}]` sans `kind` : faces (kind par défaut `auto`), `reference` null au reçu. Un mur empilé (parent) : `GetSideFaces` rend-il des faces utilisables ? Un mur-rideau en `auto` : noter le message de refus (ou la référence rendue).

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
