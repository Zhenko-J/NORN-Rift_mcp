# Architecture : M5 — RIFT dans AutoCAD

Rédigée le 2026-10-29 après lecture du code au commit `34a6960`. Porte 1 approuvée : une seule installation, deux logiciels.

## Code existant lu

| Fichier | Ce qu'il fait aujourd'hui | Ce que M5 en fait |
|---|---|---|
| `addin/src/Rift.Core/**` (transport, sécurité, bail, tâches, journal, routeur, découverte, politique) | cœur sans référence à Revit, testé hors Revit | **réutilisé tel quel** par le côté AutoCAD ; quelques noms à rendre neutres (voir « Ce qui est propre à Revit dans le cœur ») |
| `Rift.Core/Protocol/RequestRouter.cs` | décode, authentifie, mène le bail, met la tâche en file sur le fil API via `IJobRunner`, renvoie `REVIT_BUSY` si la tâche ne démarre pas | réutilisé ; le code d'occupation devient un paramètre de l'hôte (`REVIT_BUSY` reste pour Revit) |
| `Rift.Core/Discovery/DiscoveryFile.cs`, `InstanceInfo.cs` | `instances\revit-<pid>.json` + `.key`, champ `revit_version` | préfixe paramétré (`acad-<pid>`) et champs additifs `host`, `host_version` |
| `Rift.Scripting/Runs/IRunHost.cs` | contrat d'hôte d'un script : cible, variables ajoutées, convertisseur, garde de lecture, garde d'écriture (une entrée d'annulation), dialogue | **le point d'entrée d'AutoCAD** : un `AcadRunHost` l'implémente comme `RevitRunHost` |
| `Rift.Scripting/Runs/RunQueryOp.cs` (747 l.) | tout le chemin d'un `run` : politique, compilation, garde, délai, reçu, essai à blanc, journal, Heimdall/Loki | réutilisé sans fourche ; les rares phrases « Revit » deviennent le nom de l'hôte |
| `Rift.Scripting/Python/*` (moteur IronPython 3.4, garde d'import, politique) | moteur générique ; `ImportGuard` n'autorise que les racines `System` et `Autodesk` | réutilisé ; la racine `Autodesk` couvre déjà `Autodesk.AutoCAD.*` |
| `Rift.Scripting/ScriptPolicy.cs`, `Runs/BlockedCalls.cs` | noms refusés : membres différés + **événements Revit** ; appels bloqués repérés par une expression sur `Autodesk.Revit.DB.Document.(Save|Close|…)` | extraits dans un **profil d'hôte** ; le profil Revit reprend les valeurs actuelles à l'identique, le profil AutoCAD a les siennes |
| `Rift.Scripting/CSharp/CSharpEngine.cs`, `CSharpPolicy.cs`, `CheckpointRewriter.cs` | Roslyn ; `CSharpHostShape.Revit(...)` fixe les `using`, les paramètres `doc, uidoc, uiapp, app` et les espaces de noms permis ; les types de transaction Revit sont repérés pour les points de contrôle | `CSharpHostShape` existe déjà comme abstraction : ajout de `CSharpHostShape.AutoCad(...)` ; espaces de noms et types de transaction passent dans le profil d'hôte |
| `Rift.Scripting/Tools/TypedToolCatalog.cs` + `Tools/*.py` (66 scripts) | outils typés = scripts Python embarqués sur l'API Revit | catalogue paramétré par hôte ; nouveaux scripts AutoCAD dans un dossier à part |
| `Rift.Scripting/Presets/*` | audits p1-p6 de gabarit Revit | non concernés (rien pour AutoCAD) |
| `Rift.Revit/Host.cs` (559 l.) | assemble config, secret, découverte, répartiteur, moteur, journal, routeur, écouteur, ruban, carte | **modèle** de `Rift.AutoCAD/AcadHost.cs` ; rien n'y change |
| `Rift.Revit/Dispatch/RevitDispatcher.cs`, `BusyProbe.cs` | un seul `ExternalEvent` qui exécute les tâches sur le fil API ; sonde « fenêtre modale » | équivalent AutoCAD à écrire (`AcadDispatcher`) |
| `Rift.Revit/Guard/ReadGuard.cs`, `WriteGuard.cs` | groupes de transactions annulés ou assimilés, événements de document, reçu | équivalents AutoCAD à écrire sur les transactions de la base de dessin |
| `Rift.Addin/App.cs`, `RiftLoadContext.cs` | amorce Revit : contexte de chargement isolé `rift`, charge `Rift.Revit` par réflexion | même schéma pour une amorce AutoCAD ; `RiftLoadContext` est copié à l'identique (code d'amorce, sans dépendance) |
| `Rift.Ui/*` | fenêtres WPF Revit (état, carte d'activité) | non utilisé dans AutoCAD (porte 1 : pas d'interface) |
| `server/src/rift_mcp/discovery.py` | lit `revit-*.json`, vérifie le pid, `choose_target` → `AMBIGUOUS_TARGET` dès deux instances | lit aussi `acad-*.json` ; `Instance.host` ; choix de cible par hôte |
| `server/src/rift_mcp/registry.py` (`ToolSpec`) | 1 138 lignes : chaque outil avec vague, jeu, risque, op distante | champ `hosts` ajouté ; outils AutoCAD déclarés à part |
| `server/src/rift_mcp/server.py`, `client.py`, `mode.py` | expose les outils, tient le bail, Heimdall/Loki, confirmation dans le chat | réutilisés ; aiguillage par hôte et refus `WRONG_HOST` |
| `setup.ps1`, `install.ps1` | dépose l'add-in dans `%APPDATA%\Autodesk\Revit\Addins\<année>\` | étape AutoCAD ajoutée, ignorée si AutoCAD 2026 est absent |
| `addin/Directory.Build.props` | configurations `Release R26` → `net8.0-windows`, `RevitVersion` | configuration AutoCAD ajoutée (`Release A26`) |

**Constats qui fondent la faisabilité.**
- AutoCAD 2026 (R25.1) tourne sur **.NET 8**, comme Revit 2026 (`acdbmgd.runtimeconfig.json` : `net8.0`, `Microsoft.WindowsDesktop.App 8.0`). Même cible de compilation, même moteur IronPython, même Roslyn.
- `Rift.Core` ne référence pas Revit. Dans `Rift.Scripting`, l'adhérence à Revit se limite à `ScriptPolicy.RevitEvents`, à l'expression de `BlockedCalls`, à `CSharpPolicy` (espaces de noms), à `CSharpHostShape.Revit` et aux types de transaction de `CheckpointRewriter`. Tout le reste passe déjà par `IRunHost`.

### Ce qui est propre à Revit dans le cœur

À rendre neutre **sans rien changer pour Revit** (critère 6) :

| Élément | Aujourd'hui | M5 |
|---|---|---|
| `ErrorCodes.RevitBusy` | seul code d'occupation | inchangé pour Revit ; AutoCAD renvoie `ACAD_BUSY` (ajout mineur du protocole) |
| `DiscoveryFile` | préfixe `revit-` en dur | préfixe passé au constructeur ; Revit garde `revit-` |
| `InstanceInfo.revit_version` | seul champ de version | gardé ; ajout de `host` (`revit` ou `autocad`) et `host_version` ; absent = `revit` |
| `PauseGate.Message`, phrases de `BakedStore`, `RunQueryOp` | « in Revit » | « in <hôte> » ; texte Revit identique |
| `Coexistence` | motifs d'add-ins MCP pour Revit, pyRevit | motifs par hôte ; liste AutoCAD vide au départ, complétée par `config.json` |

## Ce que ça touche

**Add-in (`addin/`)**

- **`Rift.Scripting`** : un `HostProfile` (noms refusés, appels bloqués, espaces de noms C#, types de transaction, nom affiché) remplace les constantes Revit ; `HostProfile.Revit` reprend leurs valeurs exactes. `CSharpHostShape.AutoCad`. `TypedToolCatalog` filtré par hôte. Nouveaux scripts `Tools/AutoCad/*.py`.
- **`Rift.AutoCAD`** (nouveau, références AutoCAD seulement) :
  - `AcadHost` : même assemblage que `Rift.Revit/Host.cs`, sans ruban ni carte ; commande `RIFTSTATUS` (texte en ligne de commande).
  - `AcadDispatcher` (`IJobRunner`) : file de tâches exécutée en **contexte de commande** (`DocumentCollection.ExecuteInCommandContextAsync`), pour qu'une modification gardée soit une commande, donc une entrée d'annulation ; sonde d'occupation (commande en cours, boîte modale).
  - `AcadRunHost` (`IRunHost`) : cible = document actif (chemin, titre, classe SANDBOX/référence par `DocumentClassifier`), variables ajoutées `DbS` (`DatabaseServices`), `Geo` (`Geometry`), `Acad` (`ApplicationServices`), `System`, `h` (handle → `ObjectId`), convertisseur `AcadJson`.
  - `AcadReadGuard` (`IRunGuard`) : transaction de haut niveau **toujours annulée** sur chaque base ouverte, écoute de `ObjectAppended / ObjectModified / ObjectErased` pour détecter une écriture, sauvegarde, fermeture, traçage et commandes interdits repérés et annulés.
  - `AcadWriteGuard` (`IWriteGuard`) : transaction de haut niveau nommée dans la commande RIFT ; reçu par calque et par classe d'objet ; validée (gardée) ou annulée (essai à blanc, refus, échec).
  - `AcadJson` : `ObjectId` → handle, `Point3d` → `[x, y, z]`, `Extents3d`, couleurs, unités.
- **`Rift.AutoCAD.Bootstrap`** (nouveau, l'amorce chargée par AutoCAD) : `IExtensionApplication` qui crée le contexte isolé et charge `Rift.AutoCAD` par réflexion, comme `Rift.Addin`.
- **Paquet AutoCAD** : `RIFT.bundle\PackageContents.xml` (chargement au démarrage, `SeriesMin="R25.1" SeriesMax="R25.1"`, plateforme `AutoCAD*` complète — LT n'a pas de .NET et ne le chargera pas).
- **`Rift.Tests`** : profils d'hôte (le profil Revit rend exactement les anciennes listes), découverte multi-hôte, catalogue filtré ; **`Rift.PipeHost`** gagne un faux hôte AutoCAD pour le test de bout en bout du serveur en CI.

**Serveur (`server/`)**

- `discovery.py` : lit `revit-*.json` et `acad-*.json` ; `Instance.host`.
- `registry.py` : `ToolSpec.hosts` (défaut `("revit",)`, donc rien ne bouge pour Revit) ; outils AutoCAD préfixés **`acad_`** (`acad_describe_drawing`, `acad_list_layers`, `acad_map_layers`, `acad_set_block_attributes`, `acad_export_pdf`, `acad_purge`, …) — un nom ne peut pas désigner deux logiciels.
- Choix de la cible : un outil `acad_*` va au seul AutoCAD ouvert, un outil Revit au seul Revit ; les outils communs (`get_context`, `run_query`, `run_modify`, `list_targets`, `switch_target`, `choose_mode`, `confirm_change`, `record_change`, tâches) vont à la cible épinglée, ou refusent `AMBIGUOUS_TARGET` s'il y en a plusieurs. Un outil envoyé au mauvais logiciel est refusé (`WRONG_HOST`) avant tout envoi.
- `mode.py` : Heimdall/Loki inchangés, valables pour les deux logiciels (un mode par session d'assistant).
- Règles de permission et table des outils générées (`rift-mcp tools --check`) étendues aux outils `acad_*`.

**Installation** : `setup.ps1` détecte AutoCAD 2026 (registre `HKLM\SOFTWARE\Autodesk\AutoCAD\R25.1`) et dépose le paquet dans `%APPDATA%\Autodesk\ApplicationPlugins\RIFT.bundle\` ; AutoCAD doit être fermé, comme Revit. `rift-mcp doctor` signale chaque logiciel séparément.

**Hors code** : `docs/DECISIONS.md` (ADR-038 multi-logiciel et profil d'hôte, ADR-039 garde et annulation dans AutoCAD), `docs/PROTOCOL.md` 2.1 (`host`, `host_version`, `ACAD_BUSY`, `WRONG_HOST` — tous additifs), README (feuille de route, table des outils générée), `agents/first-session.md` et `agents/install.md`, CHANGELOG.

## Flux de bout en bout

1. **Installation.** `pwsh -File setup.ps1` (Revit et AutoCAD fermés) dépose l'add-in Revit et, si AutoCAD 2026 est présent, le paquet AutoCAD. Le serveur est inchangé côté assistant.
2. **Démarrage d'AutoCAD.** AutoCAD lit `PackageContents.xml`, charge l'amorce ; `Initialize` crée le contexte isolé et appelle `AcadHost.Start` : config, moteur IronPython et auto-test de trace, secret, `instances\acad-<pid>.json` + `.key` (`host: "autocad"`), répartiteur, écouteur sur `\\.\pipe\rift-acad-<pid>`. Revit, s'il tourne, a son propre tube et son propre secret : les deux sont indépendants.
3. **Premier contact.** Le serveur lit toutes les instances, vérifie pid et date de création, envoie `health` puis `lease` au logiciel visé. `list_targets` montre par exemple `revit 2026 · pid 1234 · Projet.rvt` et `autocad 2026 · pid 5678 · Relevé.dwg`.
4. **Lecture (`acad_describe_drawing`, `run_query`).** `op: tool` ou `op: run mode: query` → tâche en file → exécution en contexte de commande sur le fil d'AutoCAD → `AcadReadGuard` ouvre une transaction sur chaque dessin ouvert et écoute les changements → script → **annulation inconditionnelle** → réponse signée avec `target.document` (chemin du DWG). Une écriture tentée est annulée et rendue `WRITE_IN_QUERY`, comme dans Revit.
5. **Modification en Heimdall (`acad_map_layers`).** Le serveur exige `expected_document` ; l'add-in compare au document actif (sinon refus `DOCUMENT_CHANGED`). Essai à blanc : `AcadWriteGuard` fait le travail dans la transaction, construit le reçu (objets ajoutés, modifiés, supprimés par calque et par classe), **annule**. L'assistant lit le reçu, rappelle avec `dry_run: false` : même travail, transaction **validée** dans la commande RIFT → une entrée « RIFT: <titre> » dans la pile d'annulation d'AutoCAD.
6. **Suppression, purge, fermeture en Heimdall.** Le serveur renvoie `CONFIRM_IN_CHAT` ; l'assistant demande dans le chat ; `confirm_change` avec le jeton seulement sur un oui. Rien n'est demandé dans AutoCAD (ADR-037).
7. **Export PDF (`acad_export_pdf`).** Hors transaction de garde (le traçage ne modifie pas le dessin) : moteur de traçage d'AutoCAD, un PDF par présentation, dossier choisi par l'utilisateur, chemins vérifiés par `ExportPaths` comme pour Revit.
8. **Occupation.** Si une commande est en cours ou une boîte modale ouverte, la tâche ne démarre pas : après le délai, `ACAD_BUSY` avec la raison (nom de la commande en cours). L'assistant ne force rien.
9. **Arrêt.** `Terminate` : fermeture de l'écouteur, suppression de `acad-<pid>.json` et `.key`.

**Fils** : *tube* (écoute, signature, attente de la tâche), *principal d'AutoCAD* (scripts, gardes, traçage), *serveur CPython* (inchangé). Une requête en vol par logiciel ; une tâche à la fois par logiciel.

## Données lues et écrites

**Lues dans le dessin** : table des calques (nom, état, couleur, type de ligne, épaisseur, gelé/verrouillé), table des blocs (définitions, attributs, références dynamiques), références externes (`XrefGraph` : chemin, état chargé/non trouvé, imbrication), présentations (`Layout`, cartouche = référence de bloc à attributs), objets de l'espace objet et des espaces papier (classe, calque, handle, emprise), unités (`INSUNITS`, `MEASUREMENT`), styles de texte et de cote, types de ligne. Le comptage d'objets par calque compte l'espace objet et les espaces papier, **pas** le contenu des définitions de blocs (convention à confirmer contre AutoCAD au critère 1).

**Écrites dans le dessin** (Heimdall : essai à blanc d'abord) : renommage et fusion de calques selon une table fournie, propriétés de calque, déplacement d'objets d'un calque à un autre, valeurs d'attributs de blocs, création de textes, lignes et insertions de blocs simples, purge (toujours confirmée dans le chat), effacement d'objets (toujours confirmé).

**Écrites hors du dessin** (sous `%LOCALAPPDATA%\rift\`) : `instances\acad-<pid>.json` et `.key`, `logs\addin-acad-<pid>.log`, `runs\<utc>-<run_id>\` (journal expurgé, même format que Revit). PDF uniquement dans le dossier donné à `acad_export_pdf`.

**Rien dans Revit, rien dans Notion, aucun gabarit, aucun fichier de paramètres partagés.**

## Dépendances et runtime

| Composant | Version | Remarque |
|---|---|---|
| AutoCAD | 2026 (R25.1), .NET 8 | seule version visée ; AutoCAD LT exclu (pas d'API .NET) ; les variantes verticales chargent le paquet et ne voient que les objets AutoCAD |
| API AutoCAD | paquet NuGet officiel `AutoCAD.NET` 25.1.x, référence seule (`acdbmgd`, `acmgd`, `accoremgd`), `Private=false` | jamais copiée dans le dépôt ni dans la livraison |
| .NET SDK | 8.0.400 (`global.json`), C# 12 | inchangé ; `BannedApiAnalyzers` s'applique à `Rift.AutoCAD` |
| IronPython | 3.4.2 | inchangé ; options de trace obligatoires (ADR-016) ; auto-test de trace refait au démarrage d'AutoCAD |
| Roslyn | version actuelle de `Rift.Scripting` | compile contre les assemblages AutoCAD chargés par AutoCAD |
| Revit | 2026.3 | **inchangé** ; recette Revit rejouée en fin de M5 (critère 6) |
| CPython, `mcp`, `pydantic`, `psutil`, `anyio` | inchangés | — |

## Points à trancher à la porte 2 (proposés, à confirmer)

1. **Profil d'hôte dans `Rift.Scripting` plutôt qu'une fourche** du chemin d'exécution : `RunQueryOp`, les moteurs et le journal restent uniques ; Revit garde ses valeurs actuelles à l'identique, vérifiées par test. → ADR-038.
2. **Exécution en contexte de commande** (`ExecuteInCommandContextAsync`) plutôt que sur l'événement `Idle` : c'est ce qui doit donner **une seule** entrée d'annulation par modification gardée (critère 3). À prouver en tranche 1 ; repli si ça ne tient pas : `Idle` + verrou de document + marques `UNDO Début/Fin`. → ADR-039.
3. **Garde de lecture par transaction annulée + événements de base**. AutoCAD ne permet pas de refuser une sauvegarde par événement comme Revit : la sauvegarde, la fermeture, le traçage et l'envoi de commandes sont **refusés dans la politique des scripts** (noms interdits, comme `BlockedCalls` pour Revit), et les événements ne servent qu'à détecter et signaler. Moins fort que dans Revit, à écrire dans `SECURITY.md`. → ADR-039.
4. **Outils AutoCAD préfixés `acad_`**, outils communs sans préfixe, aiguillage automatique quand il n'y a qu'un logiciel de chaque sorte, `WRONG_HOST` sinon (critère 4).
5. **Un tube et un secret par logiciel** (`rift-acad-<pid>`, `acad-<pid>.key`) : aucun changement de trame ni de signature ; le protocole passe en 2.1 par ajouts seulement.
6. **Document visé = document actif seulement** à ce jalon : une demande sur un autre dessin ouvert est refusée (`DOCUMENT_CHANGED`) plutôt que d'agir en arrière-plan. Cibler un dessin non actif est reporté.
7. **Pas d'interface dans AutoCAD** : ni ruban, ni carte d'activité, seulement `RIFTSTATUS` en ligne de commande. `Rift.Ui` n'est pas chargé par AutoCAD.
8. **Pas de mise en pause** à ce jalon (la pause de Revit est un bouton du ruban) ; `RIFTSTATUS PAUSE` est une option si tu la veux.

## Incertitudes à lever en tranche 1 (balle traçante)

- Une transaction validée en contexte de commande depuis un add-in donne-t-elle bien **une** entrée d'annulation nommée ?
- Une transaction de haut niveau peut-elle rester ouverte sur un dessin non actif pendant la garde de lecture, ou faut-il ne garder que le dessin actif ?
- IronPython et le contexte de chargement isolé se comportent-ils dans AutoCAD comme dans Revit (résolution de `acdbmgd` dans le contexte par défaut, une seule identité de type) ?
