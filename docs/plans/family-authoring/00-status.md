# État : création de familles et parité avec l'utilisateur

Ouvert le 2026-11-04 à la demande du mainteneur : « RIFT doit permettre de faire tout ce qu'un humain pourrait faire », à commencer par créer n'importe quel type de famille (chargeable, système, annotation…). Points de départ : bimwright/rvt-mcp et l'extension MCP de pyRevit.

- Porte 1 — Produit : APPROUVÉE 2026-11-04
- Porte 2 — Architecture : APPROUVÉE 2026-11-04 (30 gestes de l'annexe validés avec)
- Porte 3 — Conception : APPROUVÉE 2026-11-04
- Porte 4 — Plan de tranches : APPROUVÉE 2026-11-04

## Tranches
- [ ] 1 — Balle traçante : famille vide créée, chargée, annulable (ADR-041 avant le code ; R1 tranche les incertitudes 2 et 5)
  - 2026-11-04 : code et tests faits hors Revit (ADR-041 au journal ; `OwnedDocuments`, `WritePermits.None`, garde qui possède et referme, `RunModify`, `create_family.py`, registre, `ARGS`, selftest `family_lifecycle` / `family_keep_undo`). 577 tests add-in, 209 serveur, listes générées à jour. **Reste** : R1 et R3 dans Revit (`rift-mcp selftest --write --keep` sur une copie SANDBOX) après installation du nouvel add-in, Revit fermé.
  - Écart à la porte 3 : le selftest travaille sur la copie SANDBOX affichée, pas sur « un projet neuf créé par le selftest » (la cible non affichée n'arrive qu'en tranche 7).
- [ ] 2 — Famille paramétrique par corps de script, flexion, pose
- [ ] 3 — Enregistrer le `.rfa`, essai à blanc sans fichier, accord sur écrasement
- [ ] 4 — Modifier puis recharger une famille
- [ ] 5 — Familles d'annotation et cartouche (vérifier les labels d'abord ; retour porte 1 si impossible)
- [ ] 6 — Types système (`set_type_layers`)
- [ ] 7 — Travailler dans un autre document
- [ ] 8 — Les 30 gestes rejoués et la documentation

## Décisions reportées au journal
(aucune encore — le journal de RIFT est `docs/DECISIONS.md`, format ADR-NNN)

## Pour une session neuve
- Constat du 2026-11-04 (lecture du code, rien d'essayé dans Revit) : ce qui empêche aujourd'hui de créer une famille.
  1. Aucun outil dédié : la création d'éléments est hors catalogue (ADR-027 §4).
  2. Heimdall refuse `NewFamilyDocument` et toute ouverture ou création de document dans un script (`ScriptPolicy.DeferredMembers`, ADR-036). Trou repéré : `EditFamily` n'y est pas.
  3. Dans les deux modes, le garde d'écriture annule enregistrer, enregistrer sous, fermer, synchroniser et exporter sur **tous** les documents pendant un script (`WriteGuard.Block`) ; les groupes posés sur les autres documents sont toujours annulés.
  4. Le lint serveur arrête `run_modify` sur `Save/SaveAs/Close` (E011) et sur `IFailuresPreprocessor` (E014) même en Loki (seules E012 et W005 sautent en Loki) — or un préprocesseur d'échecs est nécessaire pour certaines familles (luminaires).
  5. `save_document` refuse un document jamais enregistré ; pas d'enregistrer-sous. `open_document` sur un `.rft` ouvre le gabarit lui-même (un enregistrement l'écraserait).
  6. Les boîtes de dialogue levées par un script sont annulées (ADR-009), `PostCommand` est refusé : les commandes qui n'existent que dans l'interface restent hors de portée.
- Recherche bimwright / pyRevit : `00-recherche.md` (2026-11-04). En bref : aucun des deux n'a d'outil de création de famille ni de couches ; les motifs à reprendre sont le cycle complet d'un document de famille dans un appel (créer ou éditer → transaction → charger → fermer dans un `finally`), les options de chargement paramétrées, l'essai à blanc en deux temps et le repérage des documents ouverts. In situ : impossible par l'API.
