# Recette dans Revit — M7 (à jouer)

État au 2026-11-05 : **rien n'est encore joué dans Revit** (Revit fermé pendant le chantier). Le code est vérifié hors Revit : build, 1 833 tests xUnit (dont `TypedToolConventionTests` sur chaque script M7), 336 tests serveur (dont `test_m7.py`). La recette se joue sur une copie SANDBOX d'un gabarit, en mode choisi par l'utilisateur, avec le selftest d'abord.

## Premier passage dans Revit (2026-11-05, add-in `4e64932`)

Revit 2026.3, Heimdall, copie SANDBOX jamais enregistrée ; `rift-mcp selftest --write` : 26 ok, 3 sautés par conception (dont `paginated_read` et `model_create_dry_run` ok). `prototypes/model_recette.py` (chaque geste à blanc puis gardé, relu par un outil de lecture) : **21 étapes sur 24 ok en 30 s**.

| Étape | Résultat |
|---|---|
| Niveaux, axes, murs | 2 niveaux et leurs plans, 4 axes, 4 murs de 8000 / 5000 mm exacts |
| Sol, plafond | sol de 40,00 m² (contour sur axes), plafond à 2700 mm |
| Porte, fenêtre | posées dans leurs murs hôtes (types hébergés) |
| Pièces | séparateur, pièce manuelle, pièce automatique : 18,72 m² et 18,72 m² |
| Étiquettes, texte | pièces étiquetées, porte étiquetée, 0 étiquette vide ; note posée |
| Coupe, 3D, feuille, révision | créées ; feuille avec 2 fenêtres ; révision affectée (avant/après rendus) |
| Phase, groupe, sélection, matériau | faits, avant/après rendus ; couleur relue [217, 54, 17] |
| Mesures | distance entre murs en vis-à-vis : 4800 mm exacts |
| Collisions | une gaine qui traverse deux murs : 2 collisions, profondeur 200 mm ; deux murs croisés ne sont pas une collision (Revit les joint) |
| Épingler, joindre | faits |
| Lien | lié, 3 niveaux lus dans le lien, déchargé ; au passage suivant rechargé puis déchargé |
| Structure, MEP | poteau, poutre de 8000 mm, gaine 300 × 200, tuyau Ø50 |
| Pagination, survey | pages disjointes ; `survey` complet en 0,14 s (jonctions, cotes) |

Défauts trouvés et corrigés dans le code (**pas encore réinstallés** : il faut fermer Revit) :
- `create_dimension` : `DimensionStyleType` n'a pas de membre `Aligned` en Revit 2026 ; une cote alignée est de style `Linear`, une cote linéaire `LinearFixed`.
- `export_views` DWF / DWFx : Revit exige un document modifiable ; l'export tourne maintenant dans une transaction toujours annulée (comme IFC).

À reprendre :
- `create_mep_segment` échoue (« The referenced object is not valid ») quand une autre gaine existe déjà dans le modèle ; à reproduire après réinstallation.
- Avertissements : 0 → 2 après la recette (systèmes MEP sans équipement : sens d'écoulement non calculable) ; attendu pour des réseaux nus, à exclure du critère « zéro avertissement » ou à éviter en reliant les réseaux.

## Points marqués « to check in Revit » dans les scripts (43)

| Outil | Ligne | À vérifier |
|---|---|---|
| `arrange_viewports` | 47 | whether GetBoxOutline already includes the viewport title; the union covers both cases |
| `create_beam` | 21 | Z_JUSTIFICATION integer values (0 top, 1 center, 2 origin, 3 bottom, as the ZJustification enum) |
| `create_beam` | 43 | FamilyInstance.StructuralUsage setter for girder, joist, purlin and other |
| `create_callout` | 20 | CreateCallout in a section or elevation takes model points lying in the parent's plane |
| `create_ceiling` | 29 | Ceiling.Create takes the openings as inner loops of the same list, as Floor.Create does |
| `create_column` | 89 | NewFamilyInstance(Curve, symbol, level, StructuralType.Column) builds a slanted column |
| `create_dimension` | 135 | a wall's location line comes back as a referenceable Line in its non-visible view geometry |
| `create_dimension` | 184 | a grid's axis reference comes from its view geometry (Grid.Curve.Reference is None) |
| `create_foundation` | 131 | the footing keeps the Z of the point given (column base or at_mm z) rather than the level |
| `create_mep_fitting` | 95 | whether NewElbowFitting/NewTeeFitting accept segments whose ends do not meet (trim/extend) |
| `create_mep_segment` | 134 | a pipe connector's radius gives the nominal diameter the pipe size table expects |
| `create_rebar` | 182 | closed stirrup (StirrupTie, 4 lines) accepted without hooks by the 2026 overload |
| `create_rebar` | 186 | CreateFromRebarShape fits the shape in the box origin + x_vec, y_vec |
| `create_revision` | 53 | an invalid RevisionNumberingSequenceId gives a revision without number. |
| `create_roof` | 76 | NewFootPrintRoof returns (roof, ModelCurveArray) in IronPython; GetProfiles is the fallback |
| `create_roof` | 94 | SlopeAngle takes the slope as rise over run (tangent), not an angle |
| `create_room` | 95 | the room topology gives the circuits of spaces too (space separators aside) |
| `create_room` | 120 | the phase NewRoom(Level, UV) gives the room, and whether ROOM_PHASE can be set |
| `create_sheet_set` | 48 | PrintRange Select before ViewSheetSetting, then SaveAs (new) or Save (replace) inside the transaction |
| `create_view` | 87 | BasisZ = BasisX x BasisY makes the section look to the left of from->to (cut plane at Z=0, depth towards -Z) |
| `create_view` | 95 | marker index of each direction (the view direction is checked after creation and the index corrected) |
| `create_wall` | 57 | changing the location line keeps the wall in place, so the curve is set again on the points |
| `duplicate_sheet` | 136 | ScheduleSheetInstance.Point is the point Create expects (the schedule's top left corner) |
| `find_mep_disconnects` | 82 | electrical connectors of circuited fixtures may report IsConnected False (circuits are logical) |
| `get_project_coordinates` | 50 | direction of ProjectLocation.GetTotalTransform; settled here on the base point's Position/SharedPosition. |
| `get_schedule_data` | 47 | AsValueString matches the schedule's cell formatting on usual length/text fields |
| `get_schedule_definition` | 21 | ScheduleField.GetFormula() returns the formula text (column headings) in 2026 |
| `hide_elements` | 65 | the temporary hide/isolate is set inside the transaction and survives (or not) a dry run |
| `import_cad` | 20 | ImportPlacement.Site is the 'project base point' placement in 2026 |
| `import_cad` | 40 | doc.Link / doc.Import return the tuple (ok, element id) in IronPython 3.4 |
| `list_rooms` | 27 | BuiltInFailures.RoomFailures.RoomsInSameRegionRooms is the 'multiple rooms in one region' warning |
| `measure_distance` | 133 | Curve.ComputeClosestPoints (2023+) out list returned as the call's value in IronPython |
| `place_family_instance` | 84 | a ceiling- or floor-hosted family placed by (point, symbol, host, structural type) |
| `place_family_instance` | 123 | a work-plane-based family without host placed by (point, symbol, level) lands on the level |
| `set_element_keynote` | 65 | an empty string clears the keynote (no 'unknown key' left behind) |
| `set_material_assets` | 140 | PropertySetElement.Duplicate(doc, name) then SetThermalAsset/SetStructuralAsset on the copy |
| `set_material_properties` | 11 | the built-in parameters that carry a material's Comments and Keywords (first one found is used) |
| `set_mep_system` | 117 | ElectricalSystem.AddToCircuit(ElementSet) returns False when an element does not fit |
| `set_project_base_point` | 64 | direction of ProjectLocation.GetTotalTransform; settled on the base point's Position/SharedPosition. |
| `set_project_base_point` | 98 | BasePoint.Clipped is writable from the API (2021+). |
| `set_project_base_point` | 104 | SetProjectPosition at the base point gives these E/W, N/S, elevation and angle on the point. |
| `set_structural_load` | 99 | the 2026 setters of ForceVector/MomentVector (point), ForceVector1/2 and MomentVector1/2 (line), |
| `transform_elements` | 108 | a copy in place (zero translation) then rotated, in one transaction |

## Points des portes 2 et 3 à vérifier

| # | Point | Où |
|---|---|---|
| 1 | `RevitLinkType.Create` + `RevitLinkInstance.Create` dans une transaction (exemple du SDK) ; `Reload` / `Unload` hors transaction | `LinkOp` |
| 2 | `IsolateElementsTemporary` dans une transaction | `hide_elements` |
| 3 | Orientation de la boîte de coupe (`BasisZ`) | `create_view` |
| 4 | Compte des pièces avant création et `max_created` | `create_room` |
| 5 | Armatures sans crochets, cadres fermés | `create_rebar` |
| 6 | DWF, DWFx, DGN, FBX avec les options par défaut | `export.views` |
| 7 | Format du fichier de paramètres partagés (`DATATYPE` en ForgeTypeId) relu par Revit | `export_shared_parameters` |
| 8 | `ViewSheetSetting.Save` / `SaveAs` dans une transaction | `create_sheet_set` |
| 9 | Seuil d'accord Heimdall sur une vraie création massive (`tag_elements` sur un grand niveau) | serveur |

## Scénario de recette (note D § 3) : `prototypes/model_recette.py`

Même squelette que `family_recette.py` : `RIFT_PID` optionnel, document actif de classe `sandbox` obligatoire (sinon code 2), Heimdall (`ModeState(mode=HEIMDALL, chosen_by="recette")`), deux passes — **à blanc** (tout en `dry_run True`, rien ne reste) puis **`--keep`** (chaque étape essayée à blanc puis gardée avec les mêmes arguments, comme Heimdall l'exige) —, un JSON en sortie, code 0 si tous les `checks` sont vrais. Variables : `RIFT_OTHER` = chemin absolu d'une **seconde** copie SANDBOX (`.rvt`) pour le lien ; dossier temporaire `rift-model-recette-<stamp>` créé et retiré par la recette elle-même à la fin (il ne contient que ses propres fichiers). Toutes les étapes d'écriture portent `expected_document = <titre>`. Les lectures de vérification passent par un outil typé de lecture ; `run_query` n'est utilisé que pour une mesure que les outils ne rendent pas (noté *RQ*).

Géométrie de référence (tout en mm, origine au point de base du projet) : niveaux `RIFT L0` (0) et `RIFT L1` (3000) ; axes A (x = 0), B (x = 8000), 1 (y = 0), 2 (y = 5000) ; quatre murs de 200 mm d'épaisseur sur les lignes d'axes, hauteur 3000 ; donc intérieur 7800 × 4800. Les valeurs attendues s'expriment par formule, et la tolérance est **±0,5 mm** pour une longueur, **±0,01 m²** pour une surface.

| # | Étape | Outil (provisoire) | Arguments | Assertion mesurable (relue par) | À blanc | Après `--keep` |
|---|---|---|---|---|---|---|
| 0 | Base de référence | `get_warnings_summary`, `list_levels`, `survey`-stats (`analyze_model_statistics`) | — | mémoriser `warnings_before`, `levels_before`, `counts_before` par catégorie | — | — |
| 1 | Deux niveaux | `create_level` ×2 | `{name: "RIFT L0", elevation_mm: 0}`, `{name: "RIFT L1", elevation_mm: 3000, create_plan: true}` | `list_levels` contient les deux noms, `elevation_mm` = 0 et 3000 ; un plan d'étage `RIFT L1` existe (`list_views`) ; `changes.added >= 1` par appel | `list_levels` identique à `levels_before` | 2 entrées « Agent: create_level » ; rejouer `create_level {name: "RIFT L0"}` ⇒ `ValueError` dont le message contient `RIFT L0` et `exists` |
| 2 | Quatre axes | `create_grid` ×4 | `{name, start_mm: [x0,y0], end_mm: [x1,y1]}` : A (0,-1000)→(0,6000), B (8000,…), 1 (-1000,0)→(9000,0), 2 (…,5000) | `find_elements {category: "Grids"}` rend 4 noms A, B, 1, 2 ; *RQ* : `Curve.Length` de A = 7000 ±0,5 | 0 axe | 4 entrées |
| 3 | Quatre murs | `create_wall` ×4 (ou `batch` de 4) | `{start_mm, end_mm, level: "RIFT L0", height_mm: 3000, type: <premier type basique>, structural: false}` sur le rectangle A1→B1→B2→A2 | résultat `length_mm` = 8000 / 5000 ±0,5 ; `get_element` de chaque mur : `Length` paramètre = idem ; `find_elements {category: "Walls", view: "RIFT L0"}` total = 4 | `counts_before["Walls"]` inchangé | `batch` ⇒ 1 entrée « Agent: batch: create_wall ×4 » ; 4 appels séparés ⇒ 4 entrées |
| 4 | Un sol | `create_floor` | `{level: "RIFT L0", outline_mm: [[0,0],[8000,0],[8000,5000],[0,5000]], type: <premier type>}` | `get_element_parameters` : `Area` = 40,00 m² ±0,01 (contour sur axes) ; `changes.added >= 1` | 0 sol | 1 entrée |
| 5 | Un plafond | `create_ceiling` | `{level: "RIFT L0", outline_mm: <idem>, height_offset_mm: 2700, type: <premier>}` | `Area` = 40,00 ±0,01 ; `Height Offset From Level` = 2700 | 0 plafond | 1 entrée ; *à vérifier dans Revit* : `Ceiling.Create` (2022+) exige un type de plafond non « composé automatique » |
| 6 | Deux portes | `place_instance` ×2 (point dans un hôte) | `{family_type: <premier type de porte>, at_mm: [2000,0,0], host: <mur 1>, level: "RIFT L0"}` et `[6000,0,0]` | `get_family_instances` du type : total +2 ; `get_element` : `host_id` = mur 1 ; `Sill Height` = 0 | 0 porte | 2 entrées |
| 7 | Une fenêtre | `place_instance` | `{family_type: <premier type de fenêtre>, at_mm: [8000,2500,0], host: <mur 2>, sill_height_mm: 900}` | `Sill Height` = 900 ±0,5 ; hôte = mur 2 | 0 fenêtre | 1 entrée |
| 8 | Séparateurs de pièce | `create_room_separator` ×2 | `{view: "RIFT L0", start_mm: [4000,0], end_mm: [4000,5000]}` et `[4000,2500]→[8000,2500]` | `find_elements {category: "<Room Separation Lines>"}` total = 2 | 0 | 2 entrées |
| 9 | Pièce manuelle | `create_room` | `{level: "RIFT L0", at_mm: [6000,1250], name: "RIFT manual", number: "R-3"}` | `list_rooms` : `Area` = (3900 × 2400)/10⁶ = 9,36 m² ±0,01 ; `name`, `number` relus | 0 pièce | 1 entrée |
| 10 | Pièces automatiques | `auto_create_rooms` | `{level: "RIFT L0", limit_listed: 50}` | résultat `created` = 2, `skipped_existing` = 1, `listed` = 2 ids ; `list_rooms {level}` total = 3 ; surfaces 18,72 (3900 × 4800) et 9,36 | 0 | 1 entrée |
| 11 | Étiquettes de pièces | `tag_all` | `{category: "Rooms", view: "RIFT L0", limit_listed: 50}` | `created` = 3 ; `find_untagged_elements {category: "Rooms", view}` = 0 | 0 étiquette | 1 entrée |
| 12 | Étiquettes de portes | `tag_elements` | `{element_ids: [porte 1, porte 2], view: "RIFT L0"}` | `created` = 2 ; `find_untagged_elements {category: "Doors"}` = 0 ; *RQ* : `TagText` de chaque étiquette non vide | 0 | 1 entrée |
| 13 | Cotes des façades | `create_dimensions` ×2 | `{view: "RIFT L0", references: ["grid:A", "grid:B"], offset_mm: -1500}` et `["grid:1","grid:2"]` | résultat `value_mm` = 8000 et 5000 ±0,5 ; `find_elements {category: "Dimensions", view}` total = 2 | 0 cote | 2 entrées |
| 14 | Texte | `create_text_note` | `{view: "RIFT L0", at_mm: [4000,-2500], text: "RIFT recette <stamp>", type: <premier type>}` | `get_view_elements {view, category: "Text Notes"}` contient un élément dont `name`/`text` = la chaîne exacte | 0 | 1 entrée |
| 15 | Plan, coupe, 3D | `create_view` ×3 | `{kind: "plan", level: "RIFT L1", name: "RIFT L1 plan"}`, `{kind: "section", from_mm: [-1000,2500], to_mm: [9000,2500], depth_mm: 3000, name: "RIFT section"}`, `{kind: "3d", name: "RIFT 3D"}` | `list_views` contient les 3 noms avec `view_type` = FloorPlan / Section / ThreeD | 0 vue | 3 entrées |
| 16 | Feuille + 2 vues | `create_sheet`, `place_view_on_sheet` ×2 | `{number: "R-01", name: "RIFT recette"}` ; `{sheet: "R-01", view: "RIFT L0", at_mm: [200,150]}` ; `{view: "RIFT 3D", at_mm: [500,150]}` | `list_sheets` : `R-01` avec `viewports` = 2 (les deux noms) | 0 feuille | 3 entrées |
| 17 | Nomenclature sur feuille | `create_schedule`, `add_schedule_field` ×2, `place_schedule_on_sheet` | `{category: "Rooms", name: "RIFT rooms"}` ; champs `Number`, `Area` ; `{sheet: "R-01", schedule: "RIFT rooms", at_mm: [50,50]}` | `get_schedule_data` : 3 lignes, colonne `Area` somme = 37,44 ±0,03 ; `list_sheets` : `schedules` = 1 sur `R-01` | 0 | 4 entrées |
| 18 | Révision affectée | `create_revision`, `assign_revision_to_sheet` | `{description: "RIFT rev <stamp>", date: "2026-11-05", issued_by: "RIFT"}` ; `{sheet: "R-01", revision: <id>}` | `list_revisions` contient la description ; `list_sheets` : `revisions` de `R-01` contient l'id ; `get_titleblock_parameters` : `Current Revision` non vide | 0 révision | 2 entrées |
| 19 | Phase | `list_phases`, `set_element_phase` | `{element_ids: [mur 4], phase_created: <première phase>}` | `get_element_parameters` : `PHASE_CREATED` `value` = id de la phase | inchangé | 1 entrée (`destructiveHint` : écrase) |
| 20 | Groupe | `create_group` | `{element_ids: [4 murs], name: "RIFT walls"}` | `get_group_members {group: "RIFT walls"}` : 4 ids = les murs ; `list_groups` contient le nom | 0 groupe | 1 entrée |
| 21 | Sélection enregistrée | `save_selection`, `list_saved_selections`, `load_selection` | `{name: "RIFT walls sel", element_ids: [4 murs]}` ; `{name}` | `list_saved_selections` contient le nom avec `count` = 4 ; `load_selection` rend `selected` = 4 (lecture `ask`, hors annulation) | 0 (`save_selection` est une écriture : `SelectionFilterElement`) | 1 entrée |
| 22 | Matériau dupliqué + aspect | `duplicate_material`, `set_material_appearance` | `{material: <premier>, new_name: "RIFT mat <stamp>"}` ; `{material: "RIFT mat …", color: "#D93611", transparency: 0}` | `get_material_properties` : `color` = [217,54,17] ; `appearance_asset` non nul et **distinct** de celui du matériau source (dupliqué, pas partagé) | 0 matériau | 2 entrées |
| 23 | Mesures | `measure_distance`, `get_element_bbox`, `get_element_centroid` | `{a: mur 1, b: mur 3}` ; `{element: sol}` ; `{element: sol}` | distance = 4800 ±0,5 (faces intérieures ; *à vérifier dans Revit* : si l'outil mesure entre lignes d'implantation, 5000) ; bbox du sol `size_mm` = [8000, 5000, épaisseur du type] ±0,5 ; centroïde = [4000, 2500, z] ±0,5 | — (lectures) | — |
| 24 | Clash | `create_wall` ×2 puis `clash_detection` | deux murs sur `RIFT L1` qui se croisent en X : (1000,1000)→(7000,4000) et (1000,4000)→(7000,1000) ; `{category_a: "Walls", category_b: "Walls", level: "RIFT L1", limit: 50}` | résultat `pairs` = 1 exactement, les deux ids ; `truncated` = false ; les quatre murs de L0 (joints aux angles) ne comptent pas comme clash | 0 mur ; `clash_detection` sur L1 rend 0 paire | 2 entrées |
| 25 | Exports | `export_dwf`, `export_fbx` | `{folder: <temp>, views: ["R-01"], name: "rift-recette"}` ; `{folder, views: ["RIFT 3D"], name: "rift-recette"}` | fichier `rift-recette.dwf`/`.fbx` existe, `bytes > 0`, `files[0].written` = true ; second appel sans `overwrite` ⇒ erreur nommant le fichier ; avec `overwrite: true` en Heimdall ⇒ `CONFIRM_IN_CHAT` | pas d'essai à blanc (opération `ask`) : à blanc, la recette **saute** les exports et le note `skipped: "dry pass"` | fichiers écrits, puis retirés par la recette |
| 26 | Lien puis déchargement | `link_revit_model`, `list_linked_models`, `get_link_elements`, `unload_link` | `{path: RIFT_OTHER, placement: "origin"}` ; `{link: <nom>, category: "Levels", limit: 10}` ; `{link}` | `list_linked_models` : 1 lien, `status` = Loaded, `path` = `RIFT_OTHER` ; `get_link_elements` total ≥ 1 ; après `unload_link` : `status` = Unloaded, l'occurrence existe toujours | 0 lien | 2 entrées ; `unload_link` est un `write deletes` ⇒ accord répondu oui par la recette (`client.modes.confirm`) et consigné `agreed` |
| 27 | Poteau et poutre | `create_structural_column`, `create_structural_beam` | `{at_mm: [0,0], base_level: "RIFT L0", top_level: "RIFT L1", type: <premier>}` ; `{start_mm: [0,0,3000], end_mm: [8000,0,3000], level: "RIFT L1", type: <premier>}` | bbox du poteau `size_mm[2]` = 3000 ±0,5 ; poutre `length_mm` = 8000 ±0,5 ; `find_elements {category: "Structural Columns"}` +1 | 0 | 2 entrées ; **sauté avec motif** si le gabarit ne charge aucune famille de poteau/poutre |
| 28 | Gaine et tuyau | `create_duct`, `create_pipe` | `{start_mm: [0,6000,2500], end_mm: [8000,6000,2500], width_mm: 300, height_mm: 200, system_type: <premier>, duct_type: <premier>, level: "RIFT L0"}` ; `{…, diameter_mm: 50, …}` | `length_mm` = 8000 / 5000 ±0,5 ; `get_element_parameters` : `Width` = 300, `Height` = 200 ; `Diameter` = 50 (ou le diamètre nominal le plus proche du type : `value` ≥ 50) | 0 | 2 entrées ; **sauté avec motif** sur un gabarit sans types MEP (gabarit d'architecture) |
| 29 | Analyses | `analyze_model_statistics`, `find_undimensioned_elements`, `find_empty_tags`, `wipe_empty_tags` | `{}` ; `{view: "RIFT L0", category: "Walls"}` ; `{view}` ; `{view, limit_listed: 50}` | stats : `by_category["Walls"]` = `counts_before + 6` (keep) ; non cotés = 4 murs (les cotes portent sur les axes) ; `find_empty_tags` = 0 ; `wipe_empty_tags` à blanc : `deleted` = 0 et `changes.deleted` = 0 | identiques à la base (stats : +0) | — |
| 30 | Pagination | `find_elements` | `{category: "Walls", limit: 2, offset: 0}` puis `{…, offset: next_offset}` | page 1 : 2 ids, `truncated` = true, `next_offset` = 2 ; page 2 : ids disjoints de la page 1 ; dernière page : `truncated` = false, `next_offset` = null ; l'union des pages = `total` | — | — |
| 31 | Survey avec budget | `survey` | `{element_ids: [<type de mur>], budget_ms: 2000, max_per_group: 3}` | `coverage.complete` est un booléen ; si `false`, `coverage.groups_truncated` non vide ; chaque groupe listé ≤ 3 | — | — |
| 32 | Bilan | `get_warnings_summary`, `get_change_records`, `analyze_model_statistics` | — | `warnings_after - warnings_before` = **0** (keep) ; à blanc : `counts_after == counts_before` pour toutes les catégories, `list_levels`/`list_views`/`list_sheets`/`list_materials` identiques ; keep : `get_change_records` contient une entrée par étape gardée avec son `history_id` et un titre `Agent: <outil>` | tout identique à la base | un enregistrement par étape |

Ce que la recette **ne vérifie pas** (à dire dans le rapport comme pour les familles) : l'aspect à l'écran, la pile d'annulation (pas d'API ; le selftest `model_create_undo` donne une entrée à vérifier à la main), les boîtes de dialogue (un dialogue modal fait échouer l'étape par `TIMEOUT`, ce qui est le comportement voulu).

### Critères d'acceptation « mieux qu'un expert BIM »

| Critère | Mesure | Seuil |
|---|---|---|
| Temps | durée totale de la passe `--keep` (étapes 1–32), chronométrée par la recette | ≤ 5 min sur un gabarit vide (un dessinateur expérimenté met 45 à 60 min pour la même maquette à la main) ; chaque lecture ≤ 3 s, chaque écriture typée ≤ 10 s (exports exclus), `clash_detection` ≤ 20 s |
| Exactitude | toutes les longueurs relues (murs, axes, cotes, poutre, gaine, bbox, centroïde, distance) | ±0,5 mm ; surfaces ±0,01 m² ; aucune valeur arrondie « à l'œil » : ce sont des relectures par outil |
| Zéro avertissement Revit | `get_warnings_summary` avant/après | delta = 0 ; un mur non joint, une pièce non fermée, une étiquette vide sont des échecs |
| Zéro dialogue | aucune étape en `TIMEOUT` ni en `SCRIPT_ERROR` lié à `FailuresProcessing` | 0 |
| Essai à blanc stérile | étape 32, passe à blanc | 0 élément, 0 fichier, 0 lien, 0 matériau, 0 vue, 0 feuille de plus |
| Une entrée d'annulation par geste | `get_change_records` | exactement une par étape gardée, titrée `Agent: <outil>` ; un `batch` = une |
| Refus clairs | rejouer 1, 16, 22 avec le même nom | `ValueError` dont le message nomme l'élément et le conflit, aucune transaction ouverte derrière (relecture inchangée) |
| Reçus exacts | `changes.added` de chaque écriture | ≥ nombre d'éléments demandés ; `created` = nombre réel pour les créations en masse ; `listed` ≤ `limit_listed` |
| Non-régression | `rift-mcp selftest --write --keep` et `family_recette.py` | inchangés, tous `ok` |
| Portabilité de gabarit | gabarit d'architecture sans types MEP ni familles structurelles | les étapes 27–28 sont `skipped` avec motif, jamais `failed` ; les 30 autres passent |
