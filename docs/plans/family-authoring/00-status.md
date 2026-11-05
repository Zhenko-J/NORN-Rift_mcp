# État : création de familles et parité avec l'utilisateur

Ouvert le 2026-11-04 à la demande du mainteneur : « RIFT doit permettre de faire tout ce qu'un humain pourrait faire », à commencer par créer n'importe quel type de famille (chargeable, système, annotation…). Points de départ : bimwright/rvt-mcp et l'extension MCP de pyRevit.

- Porte 1 — Produit : APPROUVÉE 2026-11-04
- Porte 2 — Architecture : APPROUVÉE 2026-11-04 (30 gestes de l'annexe validés avec)
- Porte 3 — Conception : APPROUVÉE 2026-11-04
- Porte 4 — Plan de tranches : APPROUVÉE 2026-11-04

## Tranches
- [x] 1 — Balle traçante : famille vide créée, chargée, annulable (ADR-041 avant le code ; R1 tranche les incertitudes 2 et 5)
  - 2026-11-04 : code et tests faits hors Revit (ADR-041 au journal ; `OwnedDocuments`, `WritePermits.None`, garde qui possède et referme, `RunModify`, `create_family.py`, registre, `ARGS`, selftest `family_lifecycle` / `family_keep_undo`). 2026-11-05 : R1 et R3 passés dans Revit (`05-recette.md`).
  - Écart à la porte 3 : le selftest travaille sur la copie SANDBOX affichée, pas sur « un projet neuf créé par le selftest » (la cible non affichée n'arrive qu'en tranche 7).
- [x] 2 — Famille paramétrique par corps de script, flexion, pose — code et tests hors Revit faits le 2026-11-05 (`_family.py` = module `rift_family`, `body` en Python seulement, C# reporté ; politique par usage `RunPurpose`)
- [x] 3 — Enregistrer le `.rfa`, essai à blanc sans fichier, accord sur écrasement — code et tests faits le 2026-11-05 (`WritePermits`, `args.writes`, `files` dans le reçu, W006, accord Heimdall sur `files[].existed` et `replaced`)
- [x] 4 — Modifier puis recharger une famille — code fait le 2026-11-05 (`edit_family`)
- [x] 5 — Familles d'annotation et cartouche — code fait le 2026-11-05 ; `label()` ne sait que copier un label d'une famille source (l'API n'en crée pas) : **à vérifier en premier dans Revit, retour porte 1 si la copie échoue**
- [x] 6 — Types système — code fait le 2026-11-05 (`set_type_layers`)
- [x] 7 — Travailler dans un autre document — code fait le 2026-11-05 (`TargetResolver`, `open_document background`, `save_document save_as/overwrite`, `.rft` refusé)
- [ ] 8 — Les 30 gestes rejoués et la documentation — documentation faite le 2026-11-05 (README, PROTOCOL, SECURITY, first-session, instructions MCP, CHANGELOG) ; les 30 gestes restent à rejouer dans Revit (`05-recette.md` à écrire)

Écarts à la conception (porte 3) notés le 2026-11-05 : le `body` n'accepte que l'IronPython (C# reporté) ; `label()` copie depuis une famille source au lieu d'un gabarit ; pas de classe `DocumentArgs` ni de test A11 côté add-in (validation testée côté serveur, S3) ; les outils de famille tournent avec la confiance de l'assistant (le préambule `_common.py` a dû éviter le nom `GetField`, confondu avec la réflexion par la politique).

**Acceptation dans Revit faite le 2026-11-05** (`05-recette.md`) : selftest `family_lifecycle` / `family_keep_undo` ok ; recette `prototypes/family_recette.py` 13/13 à blanc, 18/18 en `--keep` ; critères 1, 3, 4, 6 tenus, 2 tenu avec la limite des labels (copie de même catégorie), 5 partiel (11 gestes sur 30 rejoués, 3 refus rédigés). Six défauts trouvés dans Revit, corrigés et commités le jour même. Restent non vérifiés : corps C#, cible non affichée, `save_as`, les 16 gestes non rejoués.

Tranches 1 à 7 : code, tests et acceptation dans Revit faits (hors les points « non vérifiés » ci-dessus). Tranche 8 : documentation faite, gestes partiellement rejoués.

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
