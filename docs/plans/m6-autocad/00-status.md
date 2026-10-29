# État : M6 — RIFT dans AutoCAD

Dossier ouvert le 2026-10-29. Question de départ : « tu serais capable de connecter RIFT à AutoCAD ? ». Réponse de faisabilité donnée en session : oui, le cœur de RIFT (tube signé, bail, journal, tâches, politique des scripts) ne dépend pas de Revit ; il faut un deuxième point d'entrée chargé dans AutoCAD et un jeu d'outils propre au dessin.

- Porte 1 — Produit : APPROUVÉE 2026-10-29 (option « une seule installation, deux logiciels » retenue)
- Porte 2 — Architecture : APPROUVÉE 2026-10-29 (les 8 points tels que proposés ; pas de pause à ce jalon)
- Porte 3 — Conception : APPROUVÉE 2026-10-29
- Porte 4 — Plan de tranches : APPROUVÉE 2026-10-29 — tranche 1 ouverte

## Tranches
- [x] Tranche 1 — balle traçante : `get_context` AutoCAD par le vrai tube, amorce + contexte isolé, `list_targets` montre Revit et AutoCAD ; preuve « une entrée d'annulation » (2026-10-29, recetté dans AutoCAD 2026 build 25.1.122 ; mesures dans ADR-039 **Evidence**)
- [x] Tranche 2 — `run_query` dans AutoCAD sous profil d'hôte et garde de lecture (2026-10-29, recettée : 8 contrôles sur 8 de `prototypes/acad_query_check.py`)
- [ ] Tranche 3 — lecture typée : `acad_describe_drawing` et les 5 outils de liste
- [ ] Tranche 4 — écritures gardées : calques et unités (`run_modify`, `acad_map_layers`…)
- [ ] Tranche 5 — cartouches et création simple
- [ ] Tranche 6 — suppressions confirmées dans le chat
- [ ] Tranche 7 — dessins et PDF
- [ ] Tranche 8 — installation, occupation, multi-logiciel complet
- [ ] Tranche 9 — recette, documentation, recette Revit

## Décisions reportées au journal
(aucune pour l'instant — le journal du dépôt est `docs/DECISIONS.md`, format ADR-NNN)

## Pour une session neuve
- Numéro du jalon : M6. Le dossier s'appelait `m5-autocad` jusqu'au 2026-10-29 ; renuméroté à la fin de la tranche 1, M5 étant déjà le jalon « ribbon and in-Revit UI » du README. Les commits antérieurs disent encore « M5 ».
- Repérages faits le 2026-10-29 : AutoCAD 2026 est installé sur le poste de développement avec son API .NET ; `Rift.Core` ne référence pas Revit ; dans `Rift.Scripting`, seuls `CSharp/CSharpEngine.cs`, `CSharp/CSharpPolicy.cs` et `CSharp/CheckpointRewriter.cs` citent l'API Revit ; `Rift.Revit` et `Rift.Addin` sont propres à Revit.
- Porte 1 tranchée le 2026-10-29 : RIFT devient multi-logiciel (une installation, l'assistant voit Revit et AutoCAD, mêmes modes Heimdall/Loki).
- Porte 2 rédigée le 2026-10-29 : profil d'hôte dans `Rift.Scripting`, nouveau projet `Rift.AutoCAD` + amorce, outils `acad_*`, protocole 2.1 additif ; 8 points à trancher et 3 incertitudes pour la balle traçante listés en fin de `02-architecture.md`.
- Porte 3 rédigée le 2026-10-29 : `HostProfile`, 20 outils `acad_*` (16 scripts + export PDF + 3 opérations de dessin), `resolve_target` côté serveur, 14 tests automatiques et 11 contrôles de recette, 6 décisions les moins sûres en fin de `03-conception.md`.
- Tranche 1, écarts au plan constatés en codant (2026-10-29) :
  - pas de configuration `A26` : une seule version d'AutoCAD, donc `Rift.AutoCAD` et son amorce se construisent dans toutes les configurations de la solution (`Release R26` compris) et se déposent dans `addin/dist/acad-2026/RIFT.bundle` ; la CI vérifie leurs empreintes ;
  - paquet `AutoCAD.NET` **25.1.0** (net8.0) : la 25.1.1 ne vise que net10.0 et ne correspond pas à l'AutoCAD 2026 du poste (.NET 8, build 25.1.122) ;
  - le refus « document changé » reprend le code existant `DOCUMENT_MISMATCH` au lieu d'un nouveau `DOCUMENT_CHANGED` ;
  - `ExecuteInCommandContextAsync` rend un `DocumentCollection.ExecutionResult` attendable (pas une `Task`) ; les tâches partent du `Dispatcher` du fil principal capturé au démarrage (priorité `ApplicationIdle`), avec reprise toutes les 250 ms tant qu'AutoCAD n'est pas au repos ;
  - le prototype d'annulation est une opération `probe.*` de l'add-in (refusée hors dessin SANDBOX, absente des outils MCP) pilotée par `prototypes/acad_undo_probe.py` ; elle disparaîtra ou deviendra un contrôle de `selftest` une fois ADR-039 complété.
- Tranche 1, résultats de la recette (2026-10-29) — à reprendre dans les tranches suivantes :
  - les trois incertitudes de la porte 2 sont levées : une tâche qui écrit = une entrée d'annulation (nommée `EXECUTEFUNCTION`, pas le titre) ; transaction possible sur un dessin non actif sous `LockDocument` ; contexte isolé et IronPython conformes ;
  - **toute tâche en contexte de commande laisse une entrée d'annulation et écrit deux `*Annuler*`** : les lectures doivent déclarer `MayWrite = false` (`IOperationHandler`, `IToolHandler`) ; en tranche 2, `run_query` (mode query) et les outils `# rift-tool: read` le déclarent ;
  - `SendStringToExecute` est perdu depuis le contexte de commande : envoyer une commande est une opération du contexte d'application ;
  - le bac à sable de Claude Code bloque l'écriture dans `%APPDATA%` : le déploiement de développement se lance hors bac à sable ; `Copy-Item -Path` lit les crochets du chemin du dépôt comme un motif — `setup.ps1` est à vérifier sur ce point en tranche 8 ;
  - un dessin de test doit porter le marqueur exact (`SANDBOX`…), une faute de frappe le classe « non marqué ».
- Tranche 2, résultats de la recette (2026-10-29) — à reprendre dans les tranches suivantes :
  - les événements d'objets d'AutoCAD ne partent qu'à la validation d'une transaction : une garde qui annule doit lire `TransactionManager.GetAllObjects()` (nouveaux, modifiés, effacés) avant d'annuler ; même méthode pour le reçu de la garde d'écriture (tranche 4) ;
  - `TopTransaction` rend un nouvel objet à chaque appel : jamais de comparaison par référence ; annuler par l'objet propriétaire ; un objet `Transaction` d'une transaction terminée ne doit jamais atteindre le finaliseur (plantage d'AutoCAD constaté une fois) ;
  - une écriture annulée met `DBMOD` à 1 : le critère A2 se mesure sur des lectures seulement, et `WRITE_IN_QUERY` fait foi pour A3 ;
  - décision n° 4 de la porte 3 tranchée : la liste AutoCAD refuse `DocumentManager` au lieu de `Add`, et laisse de côté les événements par objet (`Modified`, `Erased`…), trop courants comme noms ; la sentinelle entre deux runs arrête un gestionnaire laissé sur un objet ;
  - les scripts AutoCAD lisent par `db.TransactionManager.TopTransaction` (la transaction de la garde) ; `tx` n'est pas fourni.
- Règle du mainteneur : ne jamais retirer un élément existant sans demande explicite. D'où : `acad_map_layers` ne retire jamais un calque vidé ; le retrait passe par `acad_purge`, confirmé dans le chat.
- Dépôt public : aucun nom d'organisation, de client, de projet, de gabarit ni de chemin de poste dans ces documents.
