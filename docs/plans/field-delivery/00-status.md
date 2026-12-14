# field-delivery — état courant

Mis à jour le 2026-12-14. Branche `field-delivery` (rien poussé). Add-in installé et joué : `1.1.0+cce7a0e` (Revit 2026.3, mode Loki, projet vierge de recette). Les correctifs postérieurs à `cce7a0e` (T-5, T-7, T-8, T-10, T-11, T-12, T-14, T-15, T-16) sont fusionnés (`47bb27b`) et testés hors Revit seulement : **pas rejoués dans Revit** tant que l'add-in n'est pas réinstallé.

## Recette T6 — joué dans Revit 2026.3 le 2026-12-14

| Point | Résultat | Remarque |
|---|---|---|
| T-6 escalier, profil de mur | réussi | `EditScope.Commit` répond `void` en 2026 ; corrigé `277f2ae` |
| §10.2 escalier impossible | non concluant | Revit n'émet que des avertissements, repris dans `failure_messages` |
| §10.3 profil auto-intersecté | réussi avec réserve | annulé proprement, mais message générique (T-12, corrigé hors Revit) |
| T-9 cotation | réussi | mur empilé et mur-rideau refusés d'emblée ; `create_dimension` rend les valeurs |
| `save_document_as`, `audit_template(_write)` | réussi | six fichiers écrits dans le dossier demandé seulement |
| R6 transaction laissée ouverte, boucle | réussi | `rolled_back` / `TIMEOUT` coopératif, document intact |
| ADR-050 points 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 | réussi | |
| ADR-050 point 11 | échec joué, corrigé hors Revit | second `save_as` vers la même cible : `Saving failed.` (T-16) |
| R12, R18 (points 2-4), R20 (point 5) | réussi | refus lisibles, `flex` ne marque pas le run en échec |
| R21 rôles de plans | défaut trouvé, corrigé hors Revit | valeurs décalées d'un cran (T-14) |
| R22 `F.blend` | défaut trouvé, corrigé hors Revit | `code 1` pour toute forme (T-15) |
| R33 forme de dalle, R34 toposolid | réussi | décalages distincts par point ; subdivision, excavation, retrait d'excavation |
| R47 balayage, R49 écrasement de la source, R55 verrous de `box` | réussi | |

## À jouer encore

- R20 point 6 (ligne symbolique), R42 (image), doutes restants du tableau `01-audit.md`.
- Politique de script en Heimdall, R8, R17 : demandent le mode Heimdall (accord de l'utilisateur).
- Points manuels de l'utilisateur : fiabilité §8 (R23/R24), R62 à R64, boîtes de dialogue 10 à 15, `rift-mcp selftest --tools` sans session Claude connectée.

## Reste avant livraison

1. Réinstaller l'add-in (Revit fermé par l'utilisateur), rejouer dans Revit T-5, T-7, T-8, T-10 à T-12 et T-14 à T-16.
2. Passe complète faite le 2026-12-14 après fusion, sans autre charge : `Rift.Tests` 4044 réussis, `pytest` 894 réussis, `ruff`, listings `--check` et build `Release R26` sans avertissement. À refaire après tout nouveau correctif.
3. T7 : PR `field-delivery` → `main` en 1.1.0, `Release R26`, `addin/dist/2026` rebuilt (accord de l'utilisateur avant push et fusion).
4. T14 : installateur construit depuis la branche du dépôt d'installation, installé Revit fermé, jonctions vérifiées.
