# Field delivery : audit

Branche `field-delivery`, 2026-12-11. Rien n'a été corrigé pendant l'audit : un échec devient un constat.

## Automatique

Aucune commande n'a parlé à Revit. Poste de l'audit : le serveur MCP RIFT de la session tournait et verrouillait
`server/.venv/Scripts/rift-mcp.exe`, si bien que `uv run` (qui resynchronise l'environnement) échouait avec
`os error 32`. Les commandes `uv` ont donc été lancées avec `--no-sync` (même résultat, sans réinstallation).
Ce n'est pas un défaut du dépôt (voir constat `N-1`).

| Commande | Résultat | Remarque |
|---|---|---|
| `dotnet build addin/rift.sln -c "Release R26"` | OK, 0 avertissement | déjà vérifié le même jour sur ce commit, non rejoué |
| `dotnet test addin/tests/Rift.Tests -c "Release R26"` | OK, 3900 réussis | déjà vérifié le même jour sur ce commit, non rejoué |
| `dotnet build addin/rift.sln -c "Release R25"` | OK, 0 avertissement, 0 erreur | |
| `uv run --directory server pytest -q` | OK, 853 réussis (2 min 46) | avec `--no-sync` |
| `uv run --directory server ruff check .` | OK, « All checks passed! » | avec `--no-sync` |
| `uv run --directory server ruff format --check .` | OK, 95 fichiers déjà formatés | avec `--no-sync` |
| `uv run --directory server rift-mcp tools --check` | OK | avec `--no-sync` |
| `uv run --directory server rift-mcp schemas --check` | OK | avec `--no-sync` |
| `uv run --directory server rift-mcp permissions --check` | OK | avec `--no-sync` |
| `uv run --directory server python ../tools/gen_pamphlet.py --check` | OK | invocation de la CI (`.github/workflows`, étape « schemas, permissions and generated tool listings ») |
| `dotnet run --project tools/revit_api_years -- --check` | OK, « revit-api-years.json is up to date » | |

Les commandes `uv ... ` sans `--no-sync` ont toutes échoué avec le même message (fichier utilisé par un autre
processus) tant que le serveur MCP tenait l'exécutable : c'est un effet de poste, pas un échec de vérification.

## Relectures

Non faites dans cette tâche (relectures de code et de documents : tâches suivantes du plan).

## Recette

Non jouée dans Revit : Revit appartient à l'utilisateur pendant le chantier.

## Constats

| id | zone | gravité | constat | preuve | état |
|---|---|---|---|---|---|
| N-1 | poste / outillage | mineur | `uv run` sans `--no-sync` échoue quand le serveur MCP RIFT tourne : l'exe du venv est verrouillé | `error: failed to remove file ...\server\.venv\Scripts\rift-mcp.exe ... (os error 32)` | ouvert, à noter dans la documentation de vérification si utile |

Aucun constat bloquant `A-n` : toutes les commandes de l'audit automatique passent.
