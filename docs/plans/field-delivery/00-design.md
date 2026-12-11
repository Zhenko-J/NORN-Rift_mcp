# Livraison terrain — conception

Écrit le 2026-12-11, révisé le même jour après la relecture et les réponses du mainteneur. Statut : en attente de
validation du mainteneur.

> Ce fichier vit dans le dépôt public RIFT : il ne nomme ni l'agence, ni l'équipe, ni les chemins de poste. Les
> parties propres aux autres dépôts NORN sont décrites ici parce que la livraison passe par RIFT ; leur détail
> d'exécution va dans le dépôt concerné.

## Intention

Livrer la **suite NORN complète** à une équipe distante (agence sœur, Revit 2026) pour un usage quotidien :
modélisation, modification de plans, audits de gabarit à l'occasion, et les plugins de la suite. Un seul exe
(`NORN-Setup.exe`, dépôt NORN_Forge, `05_Source/installer/`) installe tout sur chaque poste.

Deux attentes :

1. **RIFT est « au top »** avant de partir : code relu, outils utilisés par l'équipe joués au moins une fois dans
   Revit, ce qui casse corrigé.
2. **Zéro galère au démarrage** : sur un poste où Claude est déjà installé, l'utilisateur lance l'exe, ouvre Revit,
   et son Claude sait se brancher sur RIFT (et sur les plugins qui passent par Claude) sans explication.

## Constat de départ

- Le poste du mainteneur a l'add-in RIFT `1.0.3+e7d15dc` (tête de `main`) : tous les outils (344 au README) sont
  livrés et servis. Ce qui manque est la **recette dans Revit** de la vague M8 (`m8-everything/00-status.md`,
  tranche 11).
- RIFT : la branche `design/identite-i` porte l'identité visuelle de l'interface, non commitée. Elle part dans la
  livraison.
- La suite compte six add-ins Revit et une bibliothèque :

  | Dépôt | Nature | Dans l'exe aujourd'hui |
  |---|---|---|
  | NORN_Forge | add-in (bundle) + l'installeur lui-même | oui |
  | NORN_Press | add-in (bundle, qpdf) | oui |
  | RIFT | add-in + serveur MCP Python | oui |
  | NORN_Trace | add-in ; s'appuie sur Claude (skill `norn-trace`) pour lire la photo | **non** |
  | NORN_Edda | add-in (légendes) | **non** |
  | NORN_Texture | add-in + skill Claude `norn-texture` | **non** |
  | NORN_Core | bibliothèque de sources, compilée dans chaque plugin ; aucun fichier à installer | — |

- L'installeur pose `RIFT_SHARE_DIR` sur un dossier synchronisé fixé à la construction. Ce dossier sert à ADR-047 :
  chaque poste y pousse ses journaux (échecs Revit, erreurs de script, refus, délais) que `rift-mcp field-report`
  regroupe. Le serveur ne crée jamais ce dossier. L'équipe distante n'a pas un accès fiable au même dossier synchronisé.
- Claude est installé **avant** l'exe sur chaque poste. Licence Arial MT Pro couverte. Exe non signé : accepté.

## Buts, non-buts, anti-buts

**Buts**
- Audit du code et recette dans Revit de RIFT, centrés sur l'usage de l'équipe.
- Un exe qui installe les six add-ins, les polices, le serveur RIFT et ce dont Claude a besoin (fichier de démarrage
  RIFT, skills Trace et Texture).
- Un dossier de terrain local créé par l'installeur, sans dépendre du dossier synchronisé.
- Un guide de poste en anglais : prérequis, installation, premier démarrage.

**Non-buts**
- Recetter les domaines RIFT hors usage : MEP, structure, AutoCAD, worksharing, impression (livrés, notés « pas joué
  dans Revit »).
- Revit 2025 et 2027. Signer l'exe.

**Anti-buts**
- Un Claude distant qui choisit le mode Heimdall/Loki à la place de l'utilisateur, ou qui teste en modifiant une vraie
  affaire.
- Une livraison qui demande d'installer .NET, uv, PowerShell 7, Python, ou de taper une commande.
- Un nom d'agence, de client, de pays ou de chemin de poste dans un dépôt public.
- Une recette jouée dans le Revit du mainteneur pendant qu'il y travaille.

## Approches considérées (RIFT : audit et recette)

| | Approche | Coût | Ce qu'elle laisse passer |
|---|---|---|---|
| **A** | Audit du code ciblé + vérifications automatiques + `selftest --tools` et recette ciblée sur copie SANDBOX, puis corrections | moyen ; du temps de Revit du mainteneur | domaines hors usage |
| B | Audit du code seul, recette par les retours de terrain | faible | bugs trouvés par l'équipe |
| C | Recette complète de tous les outils | très élevé | rien, mais la moitié ne sert pas |

**Retenue : A**, choisie par le mainteneur le 2026-12-11.

## Ce qui sera fait

Trois lots, dans cet ordre (le lot 3 dépend des deux autres).

### Lot 1 — RIFT au top

1. **Branche de design** : vérifier `design/identite-i` telle quelle (build `Release R26` sans avertissement,
   `Rift.Tests`, termes privés), committer, pousser, ouvrir la PR vers `main`. Fusion après les étapes 2–4.
2. **Audit automatique** : builds `Release R26` et `R25` sans avertissement, `Rift.Tests`, `pytest`, `ruff check` et
   `format --check`, `rift-mcp tools|schemas|permissions --check`, `gen_pamphlet.py --check`, `revit_api_years
   --check`, `check_private_terms.ps1`.
3. **Relecture indépendante** (relecteurs en lecture seule, une zone chacun) : socle (canal nommé et secret, garde
   d'écriture, modes, politique de document, reçus) ; modélisation ; édition, annotation, vues et feuilles ;
   familles ; interface de la branche de design ; sécurité du serveur (garde de script Heimdall, chemins, données du
   modèle traitées comme données). Constats notés bloquant / à corriger / mineur avec preuve, dans `01-audit.md`.
4. **Recette dans Revit**, seulement quand le mainteneur libère son Revit et l'annonce dans le chat, sur une **copie
   SANDBOX** d'un projet qu'il désigne : `rift-mcp selftest --tools`, puis les points de `recette/core.md`,
   `reliability.md`, `see.md`, `know.md`, `modelling.md`, `editing_annotation_views.md`, un aller-retour famille,
   `audit_template` / `audit_template_write`, et les points nomenclatures et `save_document_as` de
   `settings_schedules_worksharing_documents.md`. Résultats cochés dans ces fichiers et dans `00-status.md` de M8.
5. **Corrections** : chaque constat bloquant ou « à corriger » → test qui le reproduit, correctif, ligne
   `CHANGELOG.md`. Mineurs listés et laissés au mainteneur.
6. **Fichier de démarrage pour Claude** : `agents/connect.md` (anglais, générique, source unique) :
   1. vérifier que le serveur `rift` est déclaré et connecté ; sinon dire quoi faire (redémarrer Claude, relancer
      l'exe) ;
   2. `get_context` ; sur `TARGET_LOST` : demander d'ouvrir Revit et de répondre *Always Load* ;
   3. demander le mode Heimdall ou Loki (une ligne chacun), `choose_mode` avec la réponse ;
   4. renvoyer à `agents/first-session.md` ;
   5. table des refus courants (`PAUSED`, `LEASE_HELD`, `REVIT_BUSY`, `AGENT_CONFLICT`, `MODE_REQUIRED`) ;
   6. répondre dans la langue de l'utilisateur.

### Lot 2 — Les autres plugins prêts à embarquer

Pour Trace, Edda et Texture (absents de l'exe) et pour Forge et Press (déjà dedans) :
- chaque dépôt construit son add-in Revit 2026 avec ses tests, depuis la tête de sa branche principale, sur le socle
  NORN Core qu'il embarque ;
- chaque dépôt fournit à l'installeur un paquet au format attendu (`<Nom>.bundle.zip` ou `<nom>.addin.zip`, avec
  `.meta.txt`), par un script de build appelable depuis `build-installer.ps1` ;
- Trace et Texture fournissent aussi leur skill Claude (`norn-trace`, `norn-texture`) sous une forme générique
  installable, sans chemin de poste ni nom d'agence.

Vérification de ces plugins : build et tests seulement.

### Lot 3 — L'installeur NORN-Setup (dépôt NORN_Forge)

- **Six add-ins** : Forge, Press, RIFT (existants), plus Trace, Edda, Texture. Chacun en ligne de la carte, avec son
  état. Les années de Revit installées seulement (2026 au minimum).
- **Polices** : inchangé (Space Mono, Arial MT Pro).
- **Serveur RIFT** : inchangé (Python autonome, déclaré dans Claude Code et Claude Desktop).
- **Dossier de terrain** : l'installeur crée `Documents\NORN\RIFT-Terrain` de l'utilisateur et y pose
  `RIFT_SHARE_DIR`, si la variable est absente ou pointe vers un dossier inexistant. Une valeur valide déjà posée est
  gardée. `/silent` accepte `/share-dir:"<chemin>"` pour viser un autre dossier (un dossier synchronisé commun, plus tard). Les
  journaux restent sur le poste ; le mainteneur les récupère quand il en a besoin (`field-report` sur ce dossier).
- **Pour Claude** :
  - Claude Code : les skills `rift-connect` (contenu de `agents/connect.md`), `norn-trace` et `norn-texture` posés
    dans `~/.claude/skills/` de l'utilisateur, sans écraser un skill de même nom d'une autre origine ;
  - Claude Desktop : le même texte de démarrage livré en fichier à côté de l'exe (à coller dans les instructions
    d'un « Project » de Claude Desktop), faute de dossier de skills que l'installeur pourrait remplir pour ce client.
- Désinstallation : retire les six add-ins et les skills posés par l'exe ; garde polices, données et dossier de
  terrain.
- Reconstruire l'exe une fois les lots 1 et 2 finis.

### Guide de poste (anglais)

Livré à côté de l'exe, `NORN-Setup-Guide.md` (et en PDF) :
- **Prérequis** : Windows 10 ou 11 ; Revit 2026 ; Claude Code ou Claude Desktop installé et connecté. Rien d'autre
  (ni .NET, ni uv, ni Python, ni PowerShell 7).
- **Installer** : fermer Revit, lancer l'exe, *install* ; pas de droits administrateur (sauf polices pour toute la
  machine, facultatif). L'antivirus peut demander une autorisation (exe non signé).
- **Premier démarrage** : ouvrir Revit, répondre *Always Load* pour chaque add-in non signé, redémarrer Claude, lui
  dire « connect to RIFT ».
- **Dépannage** : les cas les plus courants et quoi faire.

## Critère « au top »

- RIFT : aucun constat bloquant ouvert ; `selftest --tools` vert sur la copie SANDBOX ; chaque point de recette du
  lot 1 joué (réussi, corrigé, ou limite connue écrite) ; vérifications automatiques vertes.
- Chaque plugin : build 2026 et tests verts, paquet accepté par l'installeur.
- L'exe : installation et réinstallation sans erreur sur le poste du mainteneur ; idéalement sur un poste vierge :
  exe → Revit → Claude → `get_context` ok sans aide.

## Décisions du mainteneur (2026-12-11)
- Revit 2026 ; usage : modélisation, modification de plans, audits occasionnels.
- Approche A pour RIFT.
- La branche `design/identite-i` part dans la livraison.
- Claude installé avant l'exe. Arial MT Pro couverte. Exe non signé : accepté.
- L'exe embarque **toute** la suite : Forge, Press, RIFT, Trace, Edda, Texture (et NORN Core à travers eux).
- Dossier de terrain : créé localement dans les Documents de l'utilisateur, pas dans un dossier synchronisé.
- Guide en anglais.

## Choix de l'auteur (à relire)
- Fusion de la branche de design après l'audit.
- `agents/connect.md` en anglais, source unique ; posé en skill pour Claude Code, en fichier pour Claude Desktop.
- Skills `norn-trace` et `norn-texture` installés par l'exe (sans eux, Trace et Texture ne marchent pas côté Claude).
- Domaines RIFT hors usage livrés sans recette. Constats mineurs non corrigés.
- Dossier de terrain dans `Documents\NORN\RIFT-Terrain`, plus de fenêtre de choix.

## Question tranchée après la relecture
- Trace, Edda, Texture, Forge et Press : **build et tests seulement** (mainteneur, 2026-12-11), pas de relecture ni de
  recette dans Revit dans ce chantier.

## Laissé au constructeur
- Découpage exact des relectures.
- Forme des nouvelles lignes de la carte de l'installeur (`Ui.cs`, carte Z_D01).
- Format de paquet par plugin, dans la convention existante de `Program.cs`.
