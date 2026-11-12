# Recette M8 — à jouer dans Revit

Fichier assemblé par `tools/assemble_m8.py` depuis `recette/<domaine>.md` et les notes
`to_check_in_revit` des fragments (`server/src/rift_mcp/m8/<domaine>.py`) : ne pas l'éditer à la
main, éditer la source du domaine puis relancer l'assembleur.

Règles communes : une copie SANDBOX d'un projet ou d'un gabarit ouverte dans Revit 2026 ; mode
Heimdall ; chaque écriture d'abord à blanc (reçu lu), puis gardée ; `rift-mcp selftest --write`
sur la copie avant et après la vague. Un point joué se coche ici avec la date et le résultat.

## core — le socle M8 et `list_scope_boxes`

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). À vérifier, sur une copie SANDBOX d'un projet :

1. `rift-mcp selftest` : la ligne `core.list_scope_boxes_page` est `ok` et compte les zones de définition du document.
2. Les points « to check in Revit » du fragment (`server/src/rift_mcp/m8/core.py`), repris ci-dessous par l'assembleur.
3. Le build installé contient `list_scope_boxes` : `get_context` ne le dit pas, mais `list_scope_boxes {limit: 1}` répond une page au lieu de `tool list_scope_boxes is not available in this build`.

Points déclarés par le fragment `core` :

- [ ] list_scope_boxes on a project with two scope boxes, one rotated: names, ids and the bounding box in mm match Revit's properties (a rotated box reports its axis-aligned extents, `rotated: true`).
- [ ] list_scope_boxes include_users: a plan whose Scope Box parameter names a box, and a grid limited by it, are listed under that box.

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

Dans `run_query`, mode Heimdall, `timeout_s: 60` :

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
- [ ] A catastrophic regular expression in a Heimdall run_query, `import re; result = re.match(r'^(a+)+$', 'a' * 40 + '!')` with timeout_s 60: error RegexMatchTimeout after about 5 s, Revit stays responsive; the same with System.Text.RegularExpressions.Regex.IsMatch.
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
