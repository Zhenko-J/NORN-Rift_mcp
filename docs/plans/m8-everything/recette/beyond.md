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
