# Architecture : création de familles et parité avec l'utilisateur

## Code existant lu

- `addin/src/Rift.Revit/Guard/WriteGuard.cs` — groupe `Agent: <titre>` sur le document cible, groupes de lecture sur les autres documents (toujours annulés), annulation de enregistrer / enregistrer sous / fermer / synchroniser / exporter sur **tous** les documents, `DocumentOpened` / `DocumentCreated` notés (F-R14), échecs annulés sans boîte (ADR-010), boîtes de dialogue forcées à Annuler (ADR-009).
- `addin/src/Rift.Scripting/Runs/RunQueryOp.cs` (`RunModify`) — document attendu, politique, essai à blanc, armement, exécution, décision ; **un run qui a ouvert ou créé un document n'est jamais gardé** (`ReasonDocumentOpened`), ni un run qui a écrit dans un autre document (`ReasonOtherDocumentWrite`).
- `addin/src/Rift.Scripting/Runs/IRunHost.cs` — `IWriteGuard`, `GuardReport.DocumentsOpened`, `RunTarget`.
- `addin/src/Rift.Revit/Ops/RevitRunHost.cs` — la cible est **toujours le document actif** (`uiapp.ActiveUIDocument`).
- `addin/src/Rift.Revit/Ops/DocumentOp.cs` — `document.open` (`OpenAndActivateDocument`, `.rft` ouvert tel quel), `document.save` (refuse un document jamais enregistré, pas d'enregistrer sous), `document.close` (pas le document actif), `document.sync`.
- `addin/src/Rift.Scripting/ScriptPolicy.cs` — `OpenDocumentFile`, `NewFamilyDocument`… refusés aux scripts de l'assistant en Heimdall ; `EditFamily` absent de la liste (trou).
- `addin/src/Rift.Scripting/Tools/_common.py`, `load_family.py`, `duplicate_family_type.py`, `create_shared_parameter.py` (motif `rift_dry_run` pour un effet hors maquette, ADR-032 §4).
- `server/src/rift_mcp/lint.py` — E011 (`Save/SaveAs/Close/Synchronize…`) et E014 (`IFailuresPreprocessor`) arrêtent `run_modify` dans les deux modes ; seules E012 et W005 tombent en Loki.
- `server/src/rift_mcp/mode.py` — Heimdall : empreinte (outil, arguments, document) d'un essai à blanc valable 30 min, un essai = une conservation ; accord dans le chat (`CONFIRM_IN_CHAT`) pour une liste **fixe** d'outils (`DELETES`, `DOCUMENT_AGREEMENT`).
- `server/src/rift_mcp/tools/typed.py` (`ARGS`), `registry.py` — un outil typé = un `ToolSpec` + un script embarqué.
- `docs/DECISIONS.md` — ADR-006/007/009/010 (gardes), ADR-027 §4 (création d'éléments hors catalogue), ADR-031 (écritures gardées), ADR-032 (outils typés en scripts), ADR-036 (politique des scripts), ADR-037 (Heimdall / Loki).

## Le verrou central

Tout ce que la porte 1 demande bute sur une seule règle : **pendant un run, aucun autre document que la cible ne peut vivre**. Un document créé ou ouvert par le script est signalé et condamne le run ; il ne peut être ni enregistré, ni fermé (le garde annule les deux) ; et la cible est forcément le document affiché. Les blocages 1 à 5 de `00-status.md` en découlent.

La pièce nouvelle est donc une notion de **document possédé par le run** : un document que le run a créé (`NewFamilyDocument`, `NewProjectDocument`) ou ouvert (`EditFamily`, `OpenDocumentFile`) pendant son exécution. Le garde le suit du début à la fin, laisse le script y écrire, l'enregistrer **seulement vers un chemin que la requête a déclaré**, et le **referme toujours sans enregistrer** au désarmement, quoi qu'il soit arrivé. Les documents que l'utilisateur avait déjà ouverts gardent les règles d'aujourd'hui.

## Ce que ça touche

### Add-in (C#)

| Composant | Changement |
|---|---|
| `WriteGuard` | Suit les documents possédés (`DocumentCreated` / `DocumentOpened` pendant le run). Laisse passer `SaveAs` sur un document possédé si le chemin figure dans la liste des écritures autorisées de la requête et que le run n'est pas un essai à blanc ; laisse passer `Close` d'un document possédé. Au désarmement : annule ce qui reste ouvert dans chaque document possédé, puis le ferme sans enregistrer (`Close(false)`), dans un `finally`, avant de décider pour la cible. Les documents de l'utilisateur : inchangés. |
| `RunQueryOp.RunModify` | Un document possédé et refermé ne condamne plus le run. Restent condamnants : une écriture dans un document de l'utilisateur, un document possédé qui n'a pas pu être refermé. Nouveaux champs du reçu : `documents` (possédés : titre, ouvert/créé, enregistré vers quel chemin, refermé oui/non), `files` (écrits ou, en essai à blanc, qui l'auraient été, avec `exists` pour signaler un écrasement). |
| `RevitRunHost` | La cible peut être **n'importe quel document ouvert non lié** nommé par `expected_document`, pas seulement le document affiché (`uidoc` vaut alors `null` dans le script). Par défaut : le document affiché, comme aujourd'hui. |
| `ScriptPolicy` / `PythonPolicy` / `CSharpPolicy` | En Heimdall, `NewFamilyDocument`, `EditFamily`, `OpenDocumentFile`, `NewProjectDocument` sortent des membres refusés **dans un run modify** (ils restent refusés dans `run_query`, où rien n'est gardé). `EditFamily` entre dans la liste pour `run_query` (trou actuel). `OpenAndActivateDocument`, `PostCommand`, événements : toujours refusés en Heimdall. |
| `DocumentOp` | `document.save` avec `save_as` (chemin absolu) : enregistrer sous, y compris un document jamais enregistré ; `document.open` avec `background: true` : `OpenDocumentFile` sans activer (le document devient une cible possible). `.rft` passé à `open` : refusé avec le conseil d'utiliser `create_family` (ne plus jamais ouvrir le gabarit lui-même). |
| `Rift.Scripting/Tools/_family.py` (nouveau, prélude des outils de famille) | Aides réutilisables, livrées et relues avec le code : trouver un gabarit (`FamilyTemplatePath` + sous-dossier de langue, liste plutôt que deviner), transaction de famille avec un préprocesseur d'échecs **livré par RIFT** (pas écrit par l'assistant, E014 reste), plans de référence, cotes étiquetées, paramètres et formules, types (`NewType` avant `Set`), extrusion / extrusion par chemin / révolution verrouillées, sous-catégories, matériaux, textes et étiquettes d'annotation, essai de flexion de tous les types, `IFamilyLoadOptions` paramétré. Les mêmes aides sont exposées aux scripts de l'assistant dans `run_modify` (module `rift_family`). |
| Outils typés (nouveaux scripts embarqués) | `list_family_templates` (lecture), `create_family`, `edit_family`, `set_type_layers` (écriture). Détail ci-dessous. |

### Serveur (Python)

| Composant | Changement |
|---|---|
| `registry.py` + `tools/typed.py` (`ARGS`) | Quatre outils typés, risque `never_auto` pour les écritures ; arguments `save_to`, `load`, `overwrite`, `body`, `layers`. Listes générées régénérées (README, `tools.json`, `schemas.json`, `permissions.claude.json`). |
| `run_modify` | Nouvel argument `writes` : chemins absolus que le run a le droit d'écrire (enregistrer sous un document possédé). Transmis à l'add-in, part de l'empreinte Heimdall. |
| `lint.py` | E011 se scinde : `Save` / `SynchronizeWithCentral` / `SaveCloudModel` restent des erreurs ; `SaveAs` et `Close` deviennent un avertissement (« autorisé seulement sur un document créé ou ouvert par le run, vers un chemin de `writes` ») — c'est l'add-in qui tranche. E014 reste une erreur : le préprocesseur passe par `rift_family`. |
| `mode.py` (Heimdall) | L'accord dans le chat n'est plus seulement une liste fixe d'outils : un reçu d'essai à blanc qui annonce un **écrasement** (`files[].exists`, ou une famille déjà chargée qui serait remplacée) rend l'accord obligatoire pour la conservation correspondante. Même jeton, même `confirm_change`. |
| `save_document` / `open_document` | Arguments `save_as` et `background`. `save_document` avec `save_as` vers un fichier existant : accord en Heimdall. |
| Instructions MCP, `agents/first-session.md` | Quand utiliser `create_family` / `edit_family` / `set_type_layers`, ce que Revit ne permet pas (in situ, nouvelle famille système, fermer le document affiché) et l'équivalent à proposer. |

### Journal de décisions

Un ADR (ADR-041) avant tout code : documents possédés par le run, cible non active, chemins d'écriture déclarés, accord sur écrasement. Il amende ADR-027 §4 (la création d'éléments entre au catalogue pour les familles et les types), ADR-031 §4 et F-R14 (un document possédé refermé ne condamne plus le run), ADR-036 §2 (membres de création de document permis dans un run modify en Heimdall).

## Les outils

- **`list_family_templates`** (lecture) : les `.rft` installés, par dossier de langue, avec la catégorie que chacun produit. L'assistant choisit dans la liste au lieu de deviner un chemin.
- **`create_family`** (écriture) : `template` (nom ou chemin `.rft`), `name`, `body` (code exécuté **dans le document de famille**, avec `doc` = la famille, `project` = la cible, et les aides `rift_family`), `save_to` (dossier ou chemin `.rfa`, facultatif), `load` (oui par défaut), `overwrite`, `place` (facultatif : type, niveau, point, pour l'essai réel). Un seul run : créer → `body` → essai de flexion → enregistrer sous (si `save_to`, pas en essai à blanc) → charger dans la cible → refermer.
- **`edit_family`** (écriture) : `family` (nom dans le projet) ou `path` (`.rfa` de la bibliothèque), `body`, `save_to` (par défaut : rien, ou réécrire le `.rfa` d'origine si `path` et `overwrite`), `reload` (oui par défaut), `overwrite_parameters`. Refus clair pour une famille in situ ou système (`Family.IsEditable`).
- **`set_type_layers`** (écriture) : `type` (mur, sol, toit, plafond), `new_name` (duplique d'abord si donné), `layers` (fonction, matériau, épaisseur en mm, noyau, enveloppement), `wrapping`. `Get/SetCompoundStructure`. Les types de texte, de cote, de ligne, de garde-corps : `duplicate_family_type` + `set_type_parameters` existants suffisent ; les gestes qu'ils ne couvrent pas passent par `run_modify`.

Le corps (`body`) plutôt qu'une description JSON complète : « n'importe quelle famille » ne tient dans aucun schéma, alors que des aides nommées donnent la même lisibilité pour les cas courants (une table paramétrique tient en quinze lignes d'appels `rift_family`). C'est la décision dont je suis le moins sûr à ce stade ; elle est reprise en porte 3.

## Flux de bout en bout

### Créer une famille (Heimdall)

1. L'utilisateur décrit la famille dans le chat. L'assistant appelle `list_family_templates`, choisit le gabarit.
2. `create_family(..., dry_run=true)`. Serveur : lint du `body`, empreinte. Add-in : arme le garde sur la cible (groupe `Agent: create_family <nom>`) ; `NewFamilyDocument` → document **possédé** ; transaction de famille avec le préprocesseur livré ; `body` ; essai de flexion ; enregistrer sous **sauté** (essai à blanc), le chemin est noté dans `files` avec `exists` ; `LoadFamily(cible)` dans le groupe ; si `place`, une instance posée ; désarmement : document de famille refermé sans enregistrer, groupe de la cible **annulé**.
3. Reçu : famille, catégorie, types et paramètres, résultat de la flexion, éléments ajoutés à la cible, fichier qui serait écrit (et s'il existe déjà), documents ouverts puis refermés. Rien ne reste : ni fichier, ni document, ni changement.
4. Si le reçu annonce un écrasement : le serveur demande l'accord (formulaire ou `CONFIRM_IN_CHAT`).
5. `create_family(..., dry_run=false)` avec les mêmes arguments : même chemin, mais enregistrer sous vers `save_to`, groupe **assimilé** (une entrée « Annuler » dans le projet), historique écrit.

En Loki : l'étape 5 directement, sans accord.

### Modifier puis recharger une famille

`edit_family` : `EditFamily(famille)` → document possédé → `body` → enregistrer sous si demandé → `LoadFamily(cible, options)` avec écrasement → refermé. Dans le projet, les 20 instances suivent ; une seule entrée « Annuler ». Après rechargement, la famille est retrouvée par son nom (l'objet d'origine n'est plus valide).

### Type système

`set_type_layers` : `Duplicate` → `GetCompoundStructure` → couches → `SetCompoundStructure`, dans le run modify classique. Rien de nouveau dans le garde.

### Travailler dans un autre document

`open_document(path, background=true)` ouvre sans activer. Tout outil d'écriture qui nomme ce document dans `expected_document` le prend pour cible. `save_document(document=…, save_as=…)` l'enregistre ; `close_document` le ferme (pas le document affiché).

## Données et paramètres Revit

- **Créés dans le projet** : familles chargées et leurs types, instances posées sur demande, types système dupliqués, structures composées.
- **Créés hors du projet** : fichiers `.rfa` (et `.rvt` par enregistrer sous) **uniquement** aux chemins déclarés par la requête (`save_to`, `writes`, `save_as`).
- **Lus** : `Application.FamilyTemplatePath`, liste des `.rft`, `Family.IsEditable`, `FamilyCategory`, `FamilyManager` (paramètres, formules, types), structures composées.
- **Aucun paramètre partagé ni binding** n'est créé par ces outils ; un paramètre partagé dans une famille passe par le fichier de paramètres partagés existant (`create_shared_parameter` et son motif `rift_dry_run`).
- **Historique** : une ligne par run comme aujourd'hui, plus `documents` et `files`. Journal de run : le `body` y est, comme tout script.

## Dépendances et runtime

- Revit 2026 (.NET 8, comme l'add-in actuel) ; aucune API propre à 2027 utilisée. La compilation conditionnelle `REVIT2024_OR_GREATER` existante suffit.
- IronPython 3.4 pour les scripts embarqués et les `body` ; C# (Roslyn) possible pour un `body` via `language: csharp` comme `run_modify`.
- Aucun nouveau paquet NuGet ni Python.
- Gabarits de famille : ceux installés avec Revit (`FamilyTemplatePath`). Revit 2026 n'installe qu'une partie de la bibliothèque : un gabarit absent est signalé avec la liste de ceux qui existent.
- Comportements de Revit à vérifier en premier dans Revit (porte 4, balle traçante) : `familyDoc.LoadFamily(projet)` pendant qu'un groupe de transactions est ouvert sur le projet ; `SaveAs` d'un document possédé pendant que le groupe de la cible est ouvert ; `DocumentCreated` levé par `NewFamilyDocument` ; `Close(false)` d'un document de famille pendant le run. Si l'un échoue, le flux passe à un enchaînement en deux temps (famille construite et enregistrée hors groupe, puis chargement sous groupe) — repli décrit en porte 3.

## Ce qui ne change pas

Le canal signé et le bail, `expected_document` obligatoire, une entrée « Annuler » par changement gardé, les reçus et l'historique, `run_query` toujours annulé, les délais, l'annulation d'un run en échec, l'interdiction d'écrire dans un document de l'utilisateur autre que la cible, le refus de fermer le document affiché, le bouton pause et la carte d'activité dans Revit. Aucune boîte de dialogue nouvelle dans Revit.

## Annexe — les 30 gestes du critère 5 (à valider)

Colonne « Voie » : l'outil prévu (existant ou nouveau), `run_modify` (script de l'assistant avec les aides) ou « impossible » avec l'équivalent proposé.

| # | Geste du modeleur | Voie |
|---|---|---|
| 1 | Créer une famille de mobilier paramétrique (L × P × H, matériau, 3 types) | `create_family` |
| 2 | Créer un modèle générique basé sur une face | `create_family` (gabarit basé face) |
| 3 | Créer une famille d'éclairage avec source lumineuse | `create_family` (préprocesseur livré) |
| 4 | Créer une étiquette de porte (numéro, largeur) | `create_family` (gabarit étiquette) |
| 5 | Créer un symbole d'annotation générique | `create_family` |
| 6 | Créer un cartouche A3 lié aux paramètres de feuille | `create_family` (gabarit cartouche) |
| 7 | Créer un composant de détail paramétrique | `create_family` |
| 8 | Créer un profil (plinthe, corniche) | `create_family` (gabarit profil) |
| 9 | Ajouter un paramètre et une formule à une famille chargée, recharger | `edit_family` |
| 10 | Ajouter un type à une famille chargée | `edit_family` |
| 11 | Imbriquer une famille dans une autre | `edit_family` / `create_family` (charger dans le document possédé) |
| 12 | Enregistrer une famille chargée dans la bibliothèque (`.rfa`) | `edit_family` avec `save_to`, sans modification |
| 13 | Charger une famille de la bibliothèque | `load_family` (existant) |
| 14 | Créer un type de mur de 5 couches | `set_type_layers` |
| 15 | Créer un type de sol, de toit, de plafond avec couches | `set_type_layers` |
| 16 | Créer un type de texte (police, taille, fond transparent) | `duplicate_family_type` + `set_type_parameters` |
| 17 | Créer un type de cote | `duplicate_family_type` + `set_type_parameters` |
| 18 | Créer un style de ligne (sous-catégorie, épaisseur, couleur, motif) | `run_modify` |
| 19 | Créer un type de mur-rideau (quadrillage, montants, panneau) | `duplicate_family_type` + `set_type_parameters` |
| 20 | Créer un type de garde-corps | `duplicate_family_type` + `set_type_parameters` ; la structure des lisses par `run_modify` dans la limite de l'API |
| 21 | Poser des murs, sols, portes, fenêtres | `run_modify` |
| 22 | Poser des cotes et des étiquettes | `run_modify` |
| 23 | Créer une vue en plan, une coupe, une élévation | `run_modify` |
| 24 | Créer une feuille et y placer des vues | `create_sheet` + `place_view_on_sheet` (existants) |
| 25 | Créer une vue de légende | `run_modify` (duplication d'une légende existante : l'API ne crée pas de légende vide) |
| 26 | Ouvrir un autre projet en arrière-plan et y créer un type | `open_document(background)` + outil d'écriture ciblé |
| 27 | Enregistrer sous un nouveau nom | `save_document(save_as)` |
| 28 | Créer une famille in situ | impossible par l'API → famille chargeable (`create_family`) |
| 29 | Créer une nouvelle famille système (ex. une famille de murs) | impossible → nouveau type dans la famille existante |
| 30 | Fermer le document affiché | impossible directement → l'assistant le dit ; fermer un autre document avec `close_document` |
