# Plan de tranches : M6 — RIFT dans AutoCAD

Rédigé le 2026-10-29 après approbation de la porte 3. Chaque tranche va de l'assistant au dessin et se termine par quelque chose qu'on peut lancer. Numéros de tests et de contrôles : ceux de `03-conception.md`.

**Avant la première ligne de code** : ADR-038 (RIFT multi-logiciel, profil d'hôte, outils `acad_*`, protocole 2.1) et ADR-039 (garde et annulation dans AutoCAD, limites) entrent dans `docs/DECISIONS.md`, avec les points tranchés en portes 2 et 3. Les incertitudes y sont écrites comme telles ; la tranche 1 les met à jour.

**Règles communes à toutes les tranches**
- Build `dotnet build addin/rift.sln -c "Release R26"` **et** `-c "Release A26"` ; `dotnet test addin/tests/Rift.Tests` ; `uv run --directory server pytest -q` ; `rift-mcp tools --check`. Rouge = la tranche n'est pas finie.
- Aucun test Revit existant n'est modifié pour passer ; s'il casse, c'est le code qui est faux.
- Essais dans AutoCAD sur un DWG dont le nom porte `SANDBOX`, jamais sur un dessin reçu original.
- Charger une nouvelle version de l'add-in demande qu'AutoCAD soit fermé puis rouvert : **c'est toi qui fermes AutoCAD**, je te le demande en fin de build et j'attends ; je ne ferme jamais AutoCAD ni un dessin.
- En fin de tranche : case cochée dans `00-status.md`, CHANGELOG, commit ; liste des modifications.

## Tranche 1 — balle traçante : AutoCAD répond à `get_context`

**But** : lever les trois incertitudes de la porte 2 avant d'écrire le reste.

- `Rift.AutoCAD.Bootstrap` (amorce, `RiftLoadContext` copié, `PackageContents.xml`) et `Rift.AutoCAD` minimal : `AcadHost.Start/Stop`, `AcadDispatcher` (`Idle` → contexte de commande), `AcadContextOp`, `RIFTSTATUS`.
- Cœur : `DiscoveryFile` à préfixe, `InstanceInfo.host/host_version`, `busyCode` du routeur. Tests 6, 7, 9, 10.
- Serveur : `Instance.host`, lecture de `acad-*.json`, `resolve_target` (cas utiles à `get_context` et `list_targets`), `ToolSpec.hosts`. Tests 11, 12 (partiel). `Rift.PipeHost --host autocad` et test 14.
- Configuration `Release A26` ; déploiement de développement du paquet par un script `tools/dev-deploy-acad.ps1` (l'étape `setup.ps1` vient en tranche 8).
- **Prototype d'annulation** (`prototypes/acad-undo/`, jetable, hors livraison) : commande de test qui, depuis `Idle` et `ExecuteInCommandContextAsync`, ajoute une ligne dans une transaction validée ; on regarde la liste d'annulation. Même essai avec une transaction ouverte sur un second dessin non actif. Même essai avec le repli `RIFTRUN`.

**Fini quand** : AutoCAD ouvert sur un dessin `SANDBOX`, l'assistant appelle `list_targets` (Revit et AutoCAD listés si les deux sont ouverts) puis `get_context` sur AutoCAD et reçoit `host: "autocad"`, la version 25.1 et le chemin du dessin ; `RIFTSTATUS` affiche l'assistant connecté ; le journal montre IronPython chargé dans le contexte isolé avec l'auto-test de trace > 0. ADR-039 est mis à jour avec le résultat du prototype (chemin principal ou repli retenu).

## Tranche 2 — `run_query` dans AutoCAD

- `HostProfile` (Revit et AutoCad) ; `ScriptPolicy`, `BlockedCalls`, `CSharpPolicy`, `CheckpointRewriter`, `RunQueryOp`, `CSharpEngine` lisent le profil. Tests 1 à 5.
- `AcadRunHost`, `AcadReadGuard`, `ObjectWatch`, `AcadJson` ; `CSharpHostShape.AutoCad`.
- Vérification de la précision des noms courts (`Add`, `Open`, `Save`) — décision la moins sûre n° 4 ; la liste est qualifiée si besoin avant d'être figée.

**Fini quand** : `run_query` Python et C# lit le dessin (nombre de calques, liste d'objets) ; contrôles **A2** (partie lecture), **A3** et **A4** passent ; une écriture déguisée est rendue `WRITE_IN_QUERY` avec `DBMOD` à 0.

## Tranche 3 — lecture typée

- Catalogue AutoCAD (`Load(asm, HostProfile)`, exclusion du sous-dossier pour Revit, `PreludeLines` d'instance) ; `_common.py`.
- `acad_describe_drawing`, `acad_list_layers`, `acad_list_blocks`, `acad_list_xrefs`, `acad_list_layouts`, `acad_find_entities` ; déclarations dans `registry.py`. Tests 8, 13 (lecture).

**Fini quand** : contrôle **A7** sur les trois DWG reçus (copies `SANDBOX`) — zéro écart avec le gestionnaire des calques, `COUNT` et le gestionnaire des références externes ; la convention de comptage (décision n° 6) est écrite dans la description de l'outil.

## Tranche 4 — écritures gardées : calques et unités

- `AcadWriteGuard` ; `run_modify` vers AutoCAD (Heimdall : essai à blanc puis garde ; Loki : direct) ; `DOCUMENT_CHANGED`.
- `acad_map_layers`, `acad_set_layer_properties`, `acad_move_to_layer`, `acad_set_units`.
- Décision n° 2 tranchée sur `INSUNITS` : défait par l'annulation de la transaction ou restauré par l'outil.

**Fini quand** : contrôles **A1**, **A2** (écriture) et **A5** passent ; le reçu donne les objets modifiés par calque ; une table de correspondance de calques appliquée à un DWG `SANDBOX` se défait d'un seul `U`.

## Tranche 5 — cartouches et création simple

- `acad_set_block_attributes`, `acad_add_text`, `acad_add_line`, `acad_insert_block`.

**Fini quand** : sur un dessin de 10 présentations, les 10 cartouches sont remplis à partir d'une liste en une demande, essai à blanc puis garde, et se défont d'un seul `U` ; une étiquette absente est signalée sur l'élément concerné sans bloquer les autres.

## Tranche 6 — suppressions confirmées

- `acad_erase_entities`, `acad_purge` (`write deletes`) ; `CONFIRM_IN_CHAT` et `confirm_change` existants ; règles de permission en `ask`. Test 13 (suppressions).

**Fini quand** : en Heimdall, `acad_purge` à blanc liste ce qui partirait ; à `dry_run: false` RIFT renvoie `CONFIRM_IN_CHAT`, rien n'est supprimé sans le jeton ; avec le jeton, un seul `U` rétablit tout. En Loki, la suppression part directement, comme pour Revit.

## Tranche 7 — dessins et PDF

- `AcadDocumentOp` (`acad_open_drawing`, `acad_save_drawing`, `acad_close_drawing` confirmé en Heimdall) ; `AcadPlotOp` (`acad_export_pdf`, `BACKGROUNDPLOT` remis à sa valeur, `ExportPaths`).

**Fini quand** : contrôle **A8** (10 PDF, un par présentation, dans le dossier choisi) ; une présentation sans mise en page valide est sautée et nommée dans la réponse ; fermer un dessin en Heimdall passe par le chat.

## Tranche 8 — installation, occupation, multi-logiciel complet

- `setup.ps1` : détection d'AutoCAD 2026, dépôt du paquet, AutoCAD fermé exigé ; `rift-mcp doctor` par logiciel ; `selftest --host autocad` (A1 à A6) ; `ACAD_BUSY` avec la raison ; `WRONG_HOST` et `AMBIGUOUS_TARGET` complets (test 12 entier) ; `Coexistence` par hôte.

**Fini quand** : sur le poste, `pwsh -File setup.ps1` installe les deux côtés ; `doctor` les montre ; contrôles **A6** et **A9** passent ; `selftest --host autocad` est vert.

## Tranche 9 — recette et documentation

- `docs/PROTOCOL.md` 2.1, `SECURITY.md` (limite de la garde AutoCAD, variables système si elles restent hors transaction), README (feuille de route M6, table des outils générée), `agents/install.md`, `agents/first-session.md`, CHANGELOG.
- Contrôle **A10** : `rift-mcp selftest` Revit et la recette Revit rejoués sans écart, sur une copie `SANDBOX`.
- Contrôle **A11** : nettoyage des trois DWG chronométré à la main puis avec l'assistant (critère 2 : moins de 5 minutes au lieu de 30) ; c'est toi qui fais la partie « à la main ».

**Fini quand** : les 11 contrôles et les 14 tests sont verts, les six critères de la porte 1 sont mesurés et leurs chiffres sont écrits dans `00-status.md`.

## Ce qui peut faire bouger le plan

- Si la tranche 1 montre qu'aucune des deux voies ne donne une seule entrée d'annulation, on s'arrête : la porte 1 (critère 3) et ADR-039 repassent en discussion avant la tranche 2.
- Si les noms courts ne peuvent pas être refusés précisément (tranche 2), la politique AutoCAD passe par des noms qualifiés et la porte 3 est amendée.
