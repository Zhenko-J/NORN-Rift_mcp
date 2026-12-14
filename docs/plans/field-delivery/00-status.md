# field-delivery — état courant

Mis à jour le 2026-12-14. Branche `field-delivery` (rien poussé). Add-in installé et joué : `1.1.0+fb25d22` (tous les correctifs T-5 à T-16 rejoués dans Revit le 2026-12-14) (Revit 2026.3, mode Loki, projet vierge de recette). Les correctifs postérieurs à `cce7a0e` (T-5, T-7, T-8, T-10, T-11, T-12, T-14, T-15, T-16) sont fusionnés (`47bb27b`) et **rejoués dans Revit 2026.3 sur l'add-in `fb25d22`** (voir le tableau ci-dessous).

## Recette T6 — joué dans Revit 2026.3 le 2026-12-14

| Point | Résultat | Remarque |
|---|---|---|
| T-6 escalier, profil de mur | réussi | `EditScope.Commit` répond `void` en 2026 ; corrigé `277f2ae` |
| §10.2 escalier impossible | non concluant | Revit n'émet que des avertissements, repris dans `failure_messages` |
| §10.3 profil auto-intersecté | réussi avec réserve | annulé proprement ; message générique corrigé (T-12, rejoué) |
| T-9 cotation | réussi | mur empilé et mur-rideau refusés d'emblée ; `create_dimension` rend les valeurs |
| `save_document_as`, `audit_template(_write)` | réussi | six fichiers écrits dans le dossier demandé seulement |
| R6 transaction laissée ouverte, boucle | réussi | `rolled_back` / `TIMEOUT` coopératif, document intact |
| ADR-050 points 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 | réussi | |
| ADR-050 point 11 | réussi après correctif | échec joué (`Saving failed.`, T-16), rejoué ensuite avec succès |
| R12, R18 (points 2-4), R20 (point 5) | réussi | refus lisibles, `flex` ne marque pas le run en échec |
| R21 rôles de plans | réussi après correctif | valeurs décalées d'un cran (T-14), rejoué |
| R22 `F.blend` | réussi après correctif | `code 1` pour toute forme (T-15), rejoué |
| T-5 `describe_api` | réussi | `DimensionStyleType.Aligned` : propose Linear, Angular, Radial |
| T-7 `create_assembly` | réussi | l'avertissement cite le type réel (4483) |
| T-8 `extend_to` d'une extrémité jointe | réussi | avertissement « end joined to wall … Revit kept it on the join » |
| T-10 `set_view_crop_shape` | réussi | cadrage inactif activé, `crop_activated: true`, forme posée |
| T-11 `place_view_on_sheet` | réussi | `anchor` : `center` pour une vue, `top_left` pour une nomenclature ; positions relues (200, 150 et 50, 250) |
| T-12 profil auto-intersecté | réussi | message avec le texte de Revit (« Lines cannot intersect each other ») ; mur intact (18 m²) |
| T-14 rôles de plans | réussi | `Is Reference` relu : strong, weak, none conformes |
| T-15 `F.blend` | réussi | carré vers petit carré (500×500×600) et triangle (500×400×400) |
| T-16 double `save_as` | réussi | un seul fichier arrive à la cible, dossier de transit vide |
| Politique de script Heimdall §3 | réussi | scripts ordinaires ; `SyntaxError` avec sa ligne ; `"____"` refusé lisiblement. `import clr` est refusé en Heimdall (E012) : importer depuis `Autodesk.Revit.DB` |
| R17 mode temporaire en essai à blanc | réussi | `reveal_hidden` ; `temporary_properties` non joué (exige un gabarit de vue) |
| R8 / ADR-051 : accord avant suppression par script (§7 points 1 et 4) | réussi | essai à blanc `deleted: 2` ; gardé : `CONFIRM_IN_CHAT` avec les bons ids ; supprimé après accord ; `edit_wall_profile` gardé sans question |
| R33 forme de dalle, R34 toposolid | réussi | décalages distincts par point ; subdivision, excavation, retrait d'excavation |
| R47 balayage, R49 écrasement de la source, R55 verrous de `box` | réussi | |

## À jouer encore

- R20 point 6 (ligne symbolique), R42 (image), doutes restants du tableau `01-audit.md`.
- R8 §7 points 2 (commande figée qui supprime), 3 (mur-rideau) et 5 (Loki) ; R17 `temporary_properties`.
- Points manuels de l'utilisateur : fiabilité §8 (R23/R24), R62 à R64, boîtes de dialogue 10 à 15, `rift-mcp selftest --tools` sans session Claude connectée.

## Reste avant livraison

1. Fait le 2026-12-14 : add-in réinstallé et correctifs rejoués dans Revit.
2. Passe complète faite le 2026-12-14 après fusion, sans autre charge : `Rift.Tests` 4044 réussis, `pytest` 894 réussis, `ruff`, listings `--check` et build `Release R26` sans avertissement. À refaire après tout nouveau correctif.
3. T7 : PR `field-delivery` → `main` en 1.1.0, `Release R26`, `addin/dist/2026` rebuilt (accord de l'utilisateur avant push et fusion).
4. T14 : installateur construit depuis la branche du dépôt d'installation, installé Revit fermé, jonctions vérifiées.
