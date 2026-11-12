## core — le socle M8 et `list_scope_boxes`

Rien n'a été joué dans Revit (Revit appartient à l'utilisateur pendant le chantier). À vérifier, sur une copie SANDBOX d'un projet :

1. `rift-mcp selftest` : la ligne `core.list_scope_boxes_page` est `ok` et compte les zones de définition du document.
2. Les points « to check in Revit » du fragment (`server/src/rift_mcp/m8/core.py`), repris ci-dessous par l'assembleur.
3. Le build installé contient `list_scope_boxes` : `get_context` ne le dit pas, mais `list_scope_boxes {limit: 1}` répond une page au lieu de `tool list_scope_boxes is not available in this build`.
