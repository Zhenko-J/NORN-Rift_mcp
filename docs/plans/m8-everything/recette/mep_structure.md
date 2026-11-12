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
