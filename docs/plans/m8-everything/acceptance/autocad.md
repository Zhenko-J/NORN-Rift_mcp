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
