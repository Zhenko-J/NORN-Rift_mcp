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

### 10. Transaction annulée par Revit (audit field-delivery R12, 2026-12-11 ; rien de joué dans Revit)
1. Un outil `with tx(...)` dont la validation provoque une erreur Revit (ex. `create_wall` dont la courbe chevauche exactement un mur existant de même type, ou une jointure impossible) : la réponse est une erreur « Revit rolled back the transaction 'rift: …' (status RolledBack) … » avec `failure_messages` dans le reçu, `outcome` non gardé, `reason: revit_failure` ; plus aucun reçu qui annonce l'élément.
2. `create_stairs` avec une volée trop courte pour la hauteur (ou un palier impossible) : erreur « Revit rolled back the transaction 'create_stairs' » qui cite le message Revit relevé par `WarningsRemover.errors` ; plus d'`AttributeError` sur `stairs.GetStairsRuns()`.
3. `edit_wall_profile set` avec un contour ouvert ou qui se recoupe : même forme d'erreur (« 'edit_wall_profile' ») avec le message de Revit.
4. Vérifier que `EditScope.Commit(pre)` rend bien `TransactionStatus` (et non `None`) dans les trois années : sinon le test de statut lève à tort ; le noter.

### 11. Altitudes de niveau et gabarit de plan de plafond (audit field-delivery R9, R10, 2026-12-11 ; rien de joué dans Revit)
1. Projet dont le type de niveau est en « Survey Point » (ou dont le point de base du projet est déplacé en Z) : `list_levels` rend `elevation_mm` (valeur affichée par Revit) et `internal_elevation_mm` (coordonnées internes : origine interne, celle du Z des points [x, y, z]) ; les deux diffèrent du décalage. `create_level {elevation_mm: <cote interne d'un niveau existant>}` avertit « already at » et le reçu rend les deux valeurs de la même façon.
2. Même projet : `create_level {elevation_mm: 5000}` crée un niveau dont le Z d'un point posé dessus (`place_family_instance` avec `level`, `create_wall` sur ce niveau) est bien 5000 ; `create_room {all_enclosed: true}` et `create_room_separator` trouvent les pièces et tracent au bon Z ; `place_family_instance` sans niveau choisit le niveau situé juste sous la cote demandée.
3. `create_level {view_plans: true, plan_template: <gabarit de plan d'étage>}` : plan d'étage avec le gabarit, plan de plafond sans gabarit et un avertissement qui cite `ceiling_template`, sans erreur. Avec `ceiling_template: <gabarit de plan de plafond>` : le plafond le reçoit. Un gabarit d'un autre type de vue : avertissement « not valid for the … », niveau et plans créés.
