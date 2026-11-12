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
